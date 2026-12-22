from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.llm.service import resolve as resolve_llm
from app.modules.builder.schemas import (
    BuilderError,
    BuilderMapOptions,
    BuilderSessionCreate,
    BuilderSessionDetail,
    BuilderSessionFacets,
    BuilderSessionSummary,
    GeneratedMap,
    SessionCreator,
)
from app.modules.builder.service import create_session, get_session_row, session_cases, start_run
from app.modules.generation.agent_client import AgentPort, get_agent
from app.modules.identity.dependencies import Principal, require
from app.modules.testcase.service import case_responses
from app.shared.domain.text import normalize
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import BuilderSession, BuilderSessionStatus, TestCase, TestCaseStatus, User

router = APIRouter(prefix="/builder-sessions", tags=["builder-sessions"])


async def creator_names(session: AsyncSession, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    users = await session.scalars(select(User).where(User.id.in_(ids)))
    return {user.id: user.display_name or user.email for user in users.all()}


async def pending_counts(session: AsyncSession, project_id: int, builder_ids: list[int]) -> dict[int, int]:
    """Số case PENDING theo session (những gì reviewer còn phải xem)."""
    if not builder_ids:
        return {}
    rows = await session.execute(
        select(TestCase.builder_session_id, func.count())
        .where(
            TestCase.project_id == project_id,
            TestCase.builder_session_id.in_(builder_ids),
            TestCase.status == TestCaseStatus.PENDING,
        )
        .group_by(TestCase.builder_session_id)
    )
    return {builder_id: int(count) for builder_id, count in rows}


def summary(builder: BuilderSession, names: dict[int, str] | None = None, pending: int = 0) -> BuilderSessionSummary:
    return BuilderSessionSummary(
        id=builder.id,
        title=builder.title,
        title_source=builder.title_source,
        prompt=builder.prompt,
        catalog_source=builder.catalog_source,
        maps=[BuilderMapOptions(**item) for item in builder.maps],
        generated_maps=[GeneratedMap(**item) for item in builder.generated_maps],
        tag_names=builder.tag_names,
        target_count=builder.target_count,
        status=builder.status,
        succeeded_count=builder.succeeded_count,
        failed_count=builder.failed_count,
        pending_count=pending,
        created_by=builder.created_by,
        created_by_name=(names or {}).get(builder.created_by),
        created_at=builder.created_at,
        updated_at=builder.updated_at,
        finished_at=builder.finished_at,
    )


@router.post("", response_model=BuilderSessionSummary, status_code=status.HTTP_202_ACCEPTED)
async def create_builder_session(
    body: BuilderSessionCreate,
    actor: Principal = Depends(require("testcase:create")),
    session: AsyncSession = Depends(get_session),
    agent: AgentPort = Depends(get_agent),
) -> BuilderSessionSummary:
    """Lưu session và bắt đầu sinh ở nền; poll GET /builder-sessions/{id} để xem tiến độ."""
    # Không có OpenAI key dùng được (hệ thống tắt, chưa lưu key): từ chối ngay thay vì để mọi variant lỗi (409 LLM_KEY_REQUIRED).
    await resolve_llm(session, actor.id)
    builder = await create_session(session, actor, body)
    start_run(builder.id, actor, agent)
    return summary(builder, await creator_names(session, {builder.created_by}))


@router.get("", response_model=list[BuilderSessionSummary])
async def list_builder_sessions(
    q: str | None = Query(default=None, max_length=200),
    session_status: list[BuilderSessionStatus] = Query(default_factory=list, alias="status"),
    created_by: list[int] = Query(default_factory=list),
    map_code: list[str] = Query(default_factory=list),
    created_from: datetime | None = None,
    created_to: datetime | None = Query(default=None, description="Exclusive upper bound"),
    limit: int = Query(default=50, ge=1, le=200),
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> list[BuilderSessionSummary]:
    """Các session của project, mới nhất trước. Mọi bộ lọc đều tùy chọn; các giá trị trong một bộ lọc nối bằng OR, các bộ lọc nối bằng AND."""
    stmt = select(BuilderSession).where(BuilderSession.project_id == actor.project_id)
    # Mỗi từ phải xuất hiện đâu đó trong session; so khớp không phân biệt hoa thường và dấu ("mua" tìm ra "mưa").
    # normalize() chỉ giữ [a-z0-9 ], nên các từ không bao giờ chứa ký tự đại diện của LIKE.
    for word in normalize(q or "").split():
        stmt = stmt.where(BuilderSession.search_text.contains(word))
    if session_status:
        stmt = stmt.where(BuilderSession.status.in_(session_status))
    if created_by:
        stmt = stmt.where(BuilderSession.created_by.in_(created_by))
    if map_code:
        # Map mà các case đã được sinh trên đó (chốt lúc kết thúc), không phải map đã chọn: session còn GENERATING không bao giờ khớp.
        stmt = stmt.where(or_(*(BuilderSession.generated_maps.contains([{"map_code": code}]) for code in map_code)))
    if created_from:
        stmt = stmt.where(BuilderSession.created_at >= created_from)
    if created_to:
        stmt = stmt.where(BuilderSession.created_at < created_to)
    rows = await session.scalars(
        stmt.order_by(BuilderSession.created_at.desc(), BuilderSession.id.desc()).limit(limit)
    )
    items = rows.all()
    names = await creator_names(session, {item.created_by for item in items})
    pending = await pending_counts(session, actor.project_id, [item.id for item in items])
    return [summary(item, names, pending.get(item.id, 0)) for item in items]


@router.get("/facets", response_model=BuilderSessionFacets)
async def builder_session_facets(
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> BuilderSessionFacets:
    """Lựa chọn cho bộ lọc danh sách: mọi người đã tạo session và mọi map đã sinh case."""
    creator_ids = set(
        (await session.scalars(
            select(BuilderSession.created_by).where(BuilderSession.project_id == actor.project_id).distinct()
        )).all()
    )
    names = await creator_names(session, creator_ids)
    map_codes = (await session.scalars(
        select(func.jsonb_array_elements(BuilderSession.generated_maps).op("->>")("map_code"))
        .where(BuilderSession.project_id == actor.project_id)
        .distinct()
    )).all()
    return BuilderSessionFacets(
        creators=sorted((SessionCreator(id=user_id, name=names.get(user_id, f"#{user_id}")) for user_id in creator_ids),
                        key=lambda item: item.name.lower()),
        map_codes=sorted(code for code in map_codes if code),
    )


@router.get("/{builder_id}", response_model=BuilderSessionDetail)
async def read_builder_session(
    builder_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> BuilderSessionDetail:
    builder = await get_session_row(session, actor.project_id, builder_id)
    cases = await session_cases(session, actor.project_id, builder_id)
    return BuilderSessionDetail(
        **summary(
            builder,
            await creator_names(session, {builder.created_by}),
            sum(1 for case in cases if case.status is TestCaseStatus.PENDING),
        ).model_dump(),
        errors=[BuilderError(**item) for item in builder.errors],
        test_cases=await case_responses(session, cases, actor),
    )
