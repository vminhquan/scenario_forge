"""Embedding văn bản cho tìm kiếm ngữ nghĩa, và worker nền điền test_case_search_documents.embedding.

Chỉ case APPROVED được embed: đó là thư viện kịch bản hiển thị trên màn hình Test Suite. Case đang chờ duyệt
được đọc theo từng Builder session và không bao giờ được tìm kiếm ngữ nghĩa.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.testcase.service import index_keyword_document
from app.shared.config import get_settings
from app.shared.infrastructure.db import SessionFactory
from app.shared.infrastructure.models import EmbeddingStatus, TestCase, TestCaseSearchDocument, TestCaseStatus

log = logging.getLogger(__name__)

BATCH_SIZE = 32
IDLE_SECONDS = 5
BACKOFF_SECONDS = 60


class EmbeddingError(Exception):
    """Provider từ chối đầu vào; thử lại cùng văn bản cũng vô ích."""


class TransientEmbeddingError(EmbeddingError):
    """Lỗi mạng, rate limit hoặc provider gián đoạn; document giữ PENDING và được thử lại sau."""


class OpenAIEmbeddings:
    url = "https://api.openai.com/v1/embeddings"

    def __init__(self, api_key: str, model: str, dimensions: int, timeout: float) -> None:
        self.api_key, self.model, self.dimensions, self.timeout = api_key, model, dimensions, timeout

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    self.url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    # text-embedding-3-* rút gọn còn `dimensions`; cột là vector(768).
                    json={"model": self.model, "input": texts, "dimensions": self.dimensions},
                )
        except httpx.HTTPError as exc:
            raise TransientEmbeddingError(f"{type(exc).__name__}: {exc}") from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise TransientEmbeddingError(f"OpenAI {response.status_code}: {response.text[:300]}")
        if response.status_code >= 400:
            raise EmbeddingError(f"OpenAI {response.status_code}: {response.text[:300]}")
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in data]


def get_provider() -> OpenAIEmbeddings | None:
    """None khi embedding bị tắt, không có key hoặc key hệ thống bị tắt (OPENAI_ENABLED=false; key riêng của người
    dùng không bao giờ dùng để embed): khi đó tìm kiếm chỉ xếp hạng theo từ khóa."""
    settings = get_settings()
    if settings.embedding_provider.lower() != "openai" or not settings.system_llm_on:
        return None
    return OpenAIEmbeddings(
        settings.openai_api_key, settings.embedding_model, settings.embedding_dim,
        settings.embedding_request_timeout_seconds,
    )


async def embed_query(text: str) -> list[float] | None:
    """Vector của một prompt tìm kiếm, hoặc None (không có provider, hoặc provider lỗi: bên gọi quay về từ khóa)."""
    provider = get_provider()
    if provider is None:
        return None
    try:
        return (await provider.embed([text]))[0]
    except EmbeddingError as exc:
        log.warning("Query embedding failed, searching by keywords only: %s", exc)
        return None


async def embed_pending(session: AsyncSession, provider: OpenAIEmbeddings, batch: int = BATCH_SIZE) -> int:
    """Embed một lô document APPROVED mới, vừa sửa, hoặc đã embed bằng model khác."""
    model = get_settings().embedding_model
    documents = (await session.scalars(
        select(TestCaseSearchDocument)
        .join(TestCase, TestCase.id == TestCaseSearchDocument.test_case_id)
        .where(
            TestCase.status == TestCaseStatus.APPROVED,
            TestCase.archived_at.is_(None),
            or_(
                TestCaseSearchDocument.embedding_status == EmbeddingStatus.PENDING,
                (TestCaseSearchDocument.embedding_status == EmbeddingStatus.READY)
                & (TestCaseSearchDocument.embedding_model.is_distinct_from(model)),
            ),
        )
        .order_by(TestCaseSearchDocument.id)
        .limit(batch)
        # Process backend khác không bao giờ lấy trùng các dòng này.
        .with_for_update(of=TestCaseSearchDocument, skip_locked=True)
    )).all()
    if not documents:
        return 0
    try:
        vectors = await provider.embed([document.search_text for document in documents])
    except TransientEmbeddingError:
        await session.rollback()
        raise
    except EmbeddingError as exc:
        for document in documents:
            document.embedding_status = EmbeddingStatus.FAILED
            document.last_error = str(exc)[:2000]
        await session.commit()
        return len(documents)
    now = datetime.now(timezone.utc)
    for document, vector in zip(documents, vectors, strict=True):
        document.embedding = vector
        document.embedding_model = model
        document.embedding_status = EmbeddingStatus.READY
        document.indexed_at = now
        document.last_error = None
    await session.commit()
    return len(documents)


async def refresh_search_documents() -> int:
    """Dựng lại search_text của mọi case trong thư viện có định dạng văn bản đổi (văn bản không đổi giữ vector)."""
    async with SessionFactory() as session:
        cases = (await session.scalars(
            select(TestCase).where(TestCase.status == TestCaseStatus.APPROVED, TestCase.archived_at.is_(None))
        )).all()
        before = {
            case_id: content_hash
            for case_id, content_hash in await session.execute(
                select(TestCaseSearchDocument.test_case_id, TestCaseSearchDocument.content_hash)
            )
        }
        for case in cases:
            await index_keyword_document(session, case)
        await session.flush()
        after = dict((await session.execute(
            select(TestCaseSearchDocument.test_case_id, TestCaseSearchDocument.content_hash)
        )).tuples().all())
        await session.commit()
    return sum(1 for case in cases if before.get(case.id) != after.get(case.id))


async def embedding_loop() -> None:
    """Chạy trong process API khi embedding bật; chỉnh sửa và phê duyệt có mặt trong tìm kiếm sau vài giây."""
    provider = get_provider()
    if provider is None:
        log.info("Embeddings disabled (EMBEDDING_PROVIDER / OPENAI_API_KEY): semantic search falls back to keywords")
        return
    while True:
        try:
            async with SessionFactory() as session:
                done = await embed_pending(session, provider)
            if done:
                log.info("Embedded %s test case documents", done)
                continue
            await asyncio.sleep(IDLE_SECONDS)
        except asyncio.CancelledError:
            raise
        except TransientEmbeddingError as exc:
            log.warning("Embedding provider unavailable, retrying in %ss: %s", BACKOFF_SECONDS, exc)
            await asyncio.sleep(BACKOFF_SECONDS)
        except Exception:  # noqa: BLE001 - worker phải sống sót qua một lô lỗi (DB trục trặc, ...)
            log.exception("Embedding batch failed")
            await asyncio.sleep(BACKOFF_SECONDS)
