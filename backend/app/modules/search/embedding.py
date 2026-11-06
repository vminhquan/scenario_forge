"""Text embeddings for semantic search, and the background worker that fills test_case_search_documents.embedding.

Only APPROVED cases are embedded: they are the scenario library shown on the Test Suite screen. Cases waiting for
review are read per Builder session and never searched semantically.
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
    """The provider refused the input; retrying the same text will not help."""


class TransientEmbeddingError(EmbeddingError):
    """Network, rate limit or provider outage; the documents stay PENDING and are retried later."""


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
                    # text-embedding-3-* shorten to `dimensions`; the column is vector(768).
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
    """None when embeddings are switched off, have no key or the system key is off (OPENAI_ENABLED=false; users' own
    keys never embed): search then ranks by keywords only."""
    settings = get_settings()
    if settings.embedding_provider.lower() != "openai" or not settings.system_llm_on:
        return None
    return OpenAIEmbeddings(
        settings.openai_api_key, settings.embedding_model, settings.embedding_dim,
        settings.embedding_request_timeout_seconds,
    )


async def embed_query(text: str) -> list[float] | None:
    """Vector of a search prompt, or None (no provider, or the provider failed: the caller falls back to keywords)."""
    provider = get_provider()
    if provider is None:
        return None
    try:
        return (await provider.embed([text]))[0]
    except EmbeddingError as exc:
        log.warning("Query embedding failed, searching by keywords only: %s", exc)
        return None


async def embed_pending(session: AsyncSession, provider: OpenAIEmbeddings, batch: int = BATCH_SIZE) -> int:
    """Embed one batch of APPROVED documents that are new, edited, or embedded with another model."""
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
        # Another backend process never takes the same rows.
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
    """Rebuild search_text of every library case whose text format changed (unchanged texts keep their vector)."""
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
    """Runs in the API process while embeddings are on; edits and approvals reach search within a few seconds."""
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
        except Exception:  # noqa: BLE001 - the worker must outlive one bad batch (DB hiccup, ...)
            log.exception("Embedding batch failed")
            await asyncio.sleep(BACKOFF_SECONDS)
