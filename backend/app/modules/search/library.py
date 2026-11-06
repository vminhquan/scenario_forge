"""Natural-language search over the scenario library: vector similarity (pgvector) blended with keyword overlap.

Filters stay plain SQL conditions chosen by the caller; this module only ranks the rows they leave.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.search.embedding import embed_query
from app.shared.domain.text import normalize
from app.shared.infrastructure.models import EmbeddingStatus, TestCase, TestCaseSearchDocument

SEMANTIC_WEIGHT = 0.75
# A case shows when most prompt words appear in it OR its meaning is very close; the vector then orders the hits.
# Measured on the VPS library (text-embedding-3-small, 768 dims): short prompts overlap (unrelated "người đi bộ
# ban đêm" 0.42, related "xe máy" 0.38), so similarity alone only admits close paraphrases. Retune as the library
# grows more varied.
MIN_SIMILARITY = 0.46
# Not any single word: without diacritics "to" (big) equals "tô" in "ô tô", and "tc" is in every case key.
MIN_KEYWORD = 0.6


@dataclass
class LibraryMatch:
    case_id: int
    score: float
    semantic: float | None
    keyword: float


def keyword_score(prompt_words: set[str], text: str) -> float:
    """Share of the prompt's words found in the case, ignoring case and Vietnamese diacritics."""
    if not prompt_words:
        return 0.0
    return len(prompt_words & set(normalize(text).split())) / len(prompt_words)


async def rank_library(session: AsyncSession, conditions: list[Any], prompt: str) -> tuple[list[LibraryMatch], str]:
    """Matches for `prompt` among the cases `conditions` select, best first, and the retrieval mode used."""
    vector = await embed_query(prompt)
    document = TestCaseSearchDocument
    columns = [TestCase.id, TestCase.title, TestCase.case_key, document.search_text, document.embedding_status]
    if vector is not None:
        columns.append((1 - document.embedding.cosine_distance(vector)).label("similarity"))
    rows = (await session.execute(
        select(*columns).outerjoin(document, document.test_case_id == TestCase.id).where(*conditions)
    )).all()

    words = {word for word in normalize(prompt).split() if len(word) > 1}
    matches: list[LibraryMatch] = []
    for row in rows:
        keyword = keyword_score(words, " ".join([row.title, row.case_key, row.search_text or ""]))
        similarity = (
            float(row.similarity)
            if vector is not None and row.embedding_status == EmbeddingStatus.READY and row.similarity is not None
            else None
        )
        if keyword < MIN_KEYWORD and (similarity is None or similarity < MIN_SIMILARITY):
            continue
        # A case not embedded yet (just approved) still ranks by its keywords.
        score = SEMANTIC_WEIGHT * similarity + (1 - SEMANTIC_WEIGHT) * keyword if similarity is not None else keyword
        matches.append(LibraryMatch(row.id, round(score, 4), similarity, round(keyword, 4)))
    matches.sort(key=lambda item: item.score, reverse=True)
    return matches, "hybrid" if vector is not None else "keyword"
