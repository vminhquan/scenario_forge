"""Cài đặt AI: OpenAI key và model riêng của người dùng đang đăng nhập (theo tài khoản, không theo project)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import AuthenticatedUser, current_user
from app.modules.llm.service import (
    LlmKeyRequired,
    chat_models,
    credential,
    decrypt,
    guest_quota_left,
    limiter,
    list_models,
    save,
    view,
)
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import get_session

router = APIRouter(prefix="/me/llm", tags=["llm-settings"])


class LlmSettingsUpdate(BaseModel):
    # Để trống: giữ key đã lưu và chỉ đổi model.
    api_key: str | None = Field(default=None, max_length=512)
    model: str = Field(min_length=1, max_length=100)


@router.get("")
async def read_settings(user: AuthenticatedUser = Depends(current_user), session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    left = await guest_quota_left(session, user.id) if user.is_guest else None
    return view(await credential(session, user.id), left)


@router.put("")
async def update_settings(
    body: LlmSettingsUpdate, user: AuthenticatedUser = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> dict[str, Any]:
    new_key = bool(body.api_key and body.api_key.strip())
    row, available = await save(session, user.id, body.api_key, body.model)
    # Audit ghi lại những gì đã đổi, không bao giờ ghi chính key.
    await record_audit(session, project_id=None, actor_user_id=user.id, action="USER_LLM_SETTINGS_SAVED", entity_type="USER",
                       entity_id=user.id, after_data={"model": row.model, "key_hint": row.key_hint, "new_key": new_key})
    await session.commit()
    return {**view(row), "available_models": available}


@router.delete("")
async def delete_settings(user: AuthenticatedUser = Depends(current_user), session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    row = await credential(session, user.id)
    if row is not None:
        await session.delete(row)
        await record_audit(session, project_id=None, actor_user_id=user.id, action="USER_LLM_SETTINGS_DELETED", entity_type="USER",
                           entity_id=user.id, before_data={"model": row.model, "key_hint": row.key_hint})
        await session.commit()
    return view(None, await guest_quota_left(session, user.id) if user.is_guest else None)


@router.get("/models")
async def available_models(user: AuthenticatedUser = Depends(current_user), session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    row = await credential(session, user.id)
    key = decrypt(row.api_key_encrypted) if row else None
    if not key:
        raise LlmKeyRequired("Chưa lưu API key")
    limiter.hit(user.id)
    return {"models": chat_models(await list_models(key))}
