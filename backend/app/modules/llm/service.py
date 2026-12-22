"""OpenAI key và model riêng của người dùng (Cài đặt AI, docs/03-backend.md).

Key được mã hóa khi lưu (Fernet), được kiểm tra với OpenAI lúc lưu, chỉ được giải mã để gửi cho agent kèm một
yêu cầu sinh kịch bản, và không bao giờ được trả về client, ghi log hay ghi audit.
"""
from __future__ import annotations

import base64
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.config import get_settings
from app.shared.domain.errors import Conflict, DomainError, TooManyRequests, ValidationFailed
from app.shared.infrastructure.models import AccountStatus, AgentCall, User, UserLlmCredential

OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
# Được gợi ý trong ô model; có thể gõ id khác bất kỳ. agent cần tool calling có gọi song song.
SUGGESTED_MODELS = ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "gpt-4.1-nano"]
# Các model do /v1/models liệt kê nhưng không chat kèm tool được (audio, ảnh, embedding...).
NOT_CHAT = ("audio", "realtime", "transcribe", "tts", "image", "embedding", "moderation", "search", "instruct", "dall-e", "whisper", "davinci", "babbage")


class LlmKeyRequired(Conflict):
    code = "LLM_KEY_REQUIRED"


class LlmKeyInvalid(ValidationFailed):
    code = "LLM_KEY_INVALID"


class LlmModelUnavailable(ValidationFailed):
    code = "LLM_MODEL_UNAVAILABLE"


class LlmUnavailable(DomainError):
    code, status_code = "LLM_UNAVAILABLE", 503


class RateLimited(TooManyRequests):
    code = "RATE_LIMITED"


# ---------------------------------------------------------------- mã hóa


def _fernet() -> Fernet:
    settings = get_settings()
    secret = settings.llm_key_encryption_secret or settings.jwt_secret
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"scenario-forge", info=b"user-llm-key").derive(secret.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(api_key: str) -> str:
    return _fernet().encrypt(api_key.encode()).decode()


def decrypt(token: str) -> str | None:
    """None khi secret đã đổi kể từ lúc lưu key: người dùng phải nhập lại key."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def hint(api_key: str) -> str:
    return f"{api_key[:3]}…{api_key[-4:]}" if len(api_key) > 8 else "…"


# ---------------------------------------------------------------- OpenAI


class _Limiter:
    """Giới hạn số lần kiểm tra mỗi người dùng mỗi phút (trong bộ nhớ): lưu key sẽ gọi OpenAI."""

    def __init__(self, limit: int = 5, window_s: float = 60) -> None:
        self.limit, self.window = limit, window_s
        self._calls: dict[int, deque[float]] = defaultdict(deque)

    def hit(self, user_id: int) -> None:
        now = time.monotonic()
        calls = self._calls[user_id]
        while calls and now - calls[0] > self.window:
            calls.popleft()
        if len(calls) >= self.limit:
            raise RateLimited("Kiểm tra API key quá nhiều lần, thử lại sau một phút")
        calls.append(now)


limiter = _Limiter()


def chat_models(ids: list[str]) -> list[str]:
    usable = [item for item in ids if item.startswith(("gpt-", "o1", "o3", "o4", "chatgpt-")) and not any(word in item for word in NOT_CHAT)]
    return sorted(set(usable), key=lambda item: (item not in SUGGESTED_MODELS, SUGGESTED_MODELS.index(item) if item in SUGGESTED_MODELS else 0, item))


async def list_models(api_key: str) -> list[str]:
    """Các model id mà key được dùng; ném LlmKeyInvalid / LlmUnavailable."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(OPENAI_MODELS_URL, headers={"Authorization": f"Bearer {api_key}"})
    except httpx.HTTPError as exc:
        raise LlmUnavailable("Không kết nối được OpenAI để kiểm tra API key, thử lại sau") from exc
    if response.status_code in (401, 403):
        raise LlmKeyInvalid("API key không hợp lệ hoặc đã bị thu hồi")
    if response.status_code != 200:
        raise LlmUnavailable(f"OpenAI trả lỗi {response.status_code} khi kiểm tra API key")
    return [item.get("id") for item in (response.json().get("data") or []) if isinstance(item, dict) and isinstance(item.get("id"), str)]


# ---------------------------------------------------------------- cài đặt đã lưu


async def credential(session: AsyncSession, user_id: int) -> UserLlmCredential | None:
    return await session.scalar(select(UserLlmCredential).where(UserLlmCredential.user_id == user_id))


def view(row: UserLlmCredential | None, guest_left: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    system = settings.system_llm_on
    source = "user" if row is not None else "system" if system else None
    return {
        "system_key": system,
        "required": not system,
        "configured": row is not None,
        "key_hint": row.key_hint if row else None,
        "model": row.model if row else None,
        "validated_at": row.validated_at if row else None,
        "source": source,
        "effective_model": row.model if row else settings.agent_model_name if system else None,
        "suggested_models": SUGGESTED_MODELS,
        # Chỉ cho khách: số lượt sinh còn lại trên key hệ thống (None với thành viên).
        "guest_quota_left": guest_left,
    }


async def save(session: AsyncSession, user_id: int, api_key: str | None, model: str) -> tuple[UserLlmCredential, list[str]]:
    """Kiểm tra key (key mới, hoặc key đã lưu khi chỉ đổi model) rồi lưu key cùng model."""
    row = await credential(session, user_id)
    key = (api_key or "").strip() or (decrypt(row.api_key_encrypted) if row else None)
    if not key:
        raise LlmKeyRequired("Nhập API key OpenAI")
    limiter.hit(user_id)
    available = await list_models(key)
    model = model.strip()
    if available and model not in available:
        raise LlmModelUnavailable(f"API key này không dùng được model {model}", {"available_models": chat_models(available)})
    if row is None:
        row = UserLlmCredential(user_id=user_id, api_key_encrypted="", key_hint="", model=model)
        session.add(row)
    if api_key and api_key.strip():
        row.api_key_encrypted, row.key_hint = encrypt(key), hint(key)
    row.model, row.validated_at = model, datetime.now(timezone.utc)
    await session.flush()
    return row, chat_models(available)


async def guest_quota_left(session: AsyncSession, user_id: int) -> int | None:
    """Số lượt sinh khách còn được chạy trên key hệ thống (None: không phải khách, không có quota)."""
    status = await session.scalar(select(User.account_status).where(User.id == user_id))
    if status is not AccountStatus.GUEST:
        return None
    used = await session.scalar(
        select(func.count()).select_from(AgentCall).where(AgentCall.user_id == user_id, AgentCall.llm_source == "system")
    )
    return max(get_settings().guest_llm_quota - int(used or 0), 0)


async def resolve(session: AsyncSession, user_id: int) -> tuple[dict[str, str] | None, str]:
    """Nguồn sinh cho người dùng: ({api_key, model}, "user") với key riêng, (None, "system") với key hệ thống.
    Ném LlmKeyRequired khi hệ thống không cấp key và người dùng chưa lưu key nào."""
    row = await credential(session, user_id)
    if row is not None:
        key = decrypt(row.api_key_encrypted)
        if key:
            return {"api_key": key, "model": row.model}, "user"
        if not get_settings().system_llm_on:
            raise LlmKeyRequired("API key đã lưu không còn đọc được: nhập lại trong Cài đặt AI")
    if get_settings().system_llm_on:
        left = await guest_quota_left(session, user_id)
        if left is not None and left <= 0:
            raise LlmKeyRequired(
                "Tài khoản khách đã dùng hết lượt sinh kịch bản miễn phí: đăng ký hoặc nhập API key OpenAI trong Cài đặt AI",
                {"reason": "GUEST_QUOTA"},
            )
        return None, "system"
    raise LlmKeyRequired("Hệ thống không cấp API key: nhập API key OpenAI của bạn trong Cài đặt AI để sinh kịch bản")
