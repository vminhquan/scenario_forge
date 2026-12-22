"""Tìm kiếm bằng ngôn ngữ tự nhiên trên thư viện kịch bản: độ tương đồng vector (pgvector) kết hợp độ trùng từ khóa.

Bộ lọc vẫn là điều kiện SQL thuần do bên gọi chọn; module này chỉ xếp hạng các dòng còn lại.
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
# Một case được hiển thị khi phần lớn từ trong prompt có trong case HOẶC nghĩa rất gần; sau đó vector sắp thứ tự kết quả.
# Đo trên thư viện ở VPS (text-embedding-3-small, 768 chiều): prompt ngắn có điểm chồng lấn (không liên quan "người đi bộ
# ban đêm" 0.42, liên quan "xe máy" 0.38), nên chỉ dùng độ tương đồng thì chỉ nhận các câu diễn đạt lại rất sát.
# Cần chỉnh lại khi thư viện đa dạng hơn.
MIN_SIMILARITY = 0.46
# Không phải chỉ một từ bất kỳ: bỏ dấu thì "to" (lớn) trùng "tô" trong "ô tô", và "tc" có trong mọi case key.
MIN_KEYWORD = 0.6


@dataclass
class LibraryMatch:
    case_id: int
    score: float
    semantic: float | None
    keyword: float


def keyword_score(prompt_words: set[str], text: str) -> float:
    """Tỉ lệ từ của prompt có trong case, không phân biệt hoa thường và dấu tiếng Việt."""
    if not prompt_words:
        return 0.0
    return len(prompt_words & set(normalize(text).split())) / len(prompt_words)


async def rank_library(session: AsyncSession, conditions: list[Any], prompt: str) -> tuple[list[LibraryMatch], str]:
    """Các kết quả khớp `prompt` trong số case mà `conditions` chọn, tốt nhất trước, kèm chế độ truy xuất đã dùng."""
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
        # Case chưa được embed (vừa duyệt) vẫn được xếp hạng theo từ khóa.
        score = SEMANTIC_WEIGHT * similarity + (1 - SEMANTIC_WEIGHT) * keyword if similarity is not None else keyword
        matches.append(LibraryMatch(row.id, round(score, 4), similarity, round(keyword, 4)))
    matches.sort(key=lambda item: item.score, reverse=True)
    return matches, "hybrid" if vector is not None else "keyword"
