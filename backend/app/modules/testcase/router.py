from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.runtime.scope import case_in_mode, project_mode
from app.modules.identity.dependencies import Principal, current_principal, require
from app.modules.search.embedding import get_provider
from app.modules.search.library import rank_library
from app.modules.testcase.schemas import (
    BatchDecisionRequest,
    BatchDiscardRequest,
    BatchItemResult,
    BatchResponse,
    CaseMatch,
    DecisionRequest,
    DecisionResponse,
    LockRequest,
    LibraryFacets,
    LockResponse,
    PageResponse,
    SearchHit,
    SearchRequest,
    SearchResponse,
    TestCaseContent,
    TestCaseResponse,
    TestCaseUpdate,
    UploadResponse,
)
from app.modules.testcase.service import (
    case_response,
    case_responses,
    create_test_case,
    decide_test_case,
    discard_test_case,
    edit_test_case,
    get_case,
    lock_for_run,
    replace_xosc,
    restore_test_case,
    undo_decision,
    user_names,
)
from app.modules.generation.validation_trace import read_case_trace, trace_artifact_id
from app.shared.config import get_settings
from app.shared.domain.errors import DomainError, NotFound, ValidationFailed
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.http import content_disposition
from app.shared.infrastructure.models import (
    Artifact,
    DangerLevel,
    RuntimeMode,
    Tag,
    TestCase,
    TestCaseDecision,
    TestCaseDecisionValue,
    TestCaseStatus,
    test_case_tags,
)

router = APIRouter(prefix="/test-cases", tags=["test-cases"])
decisions_router = APIRouter(prefix="/test-case-decisions", tags=["test-cases"])


async def respond(session: AsyncSession, case: TestCase, actor: Principal) -> TestCaseResponse:
    await session.refresh(case)
    return (await case_responses(session, [case], actor))[0]


@router.post("", response_model=TestCaseResponse, status_code=status.HTTP_201_CREATED)
async def create_case(
    body: TestCaseContent,
    actor: Principal = Depends(require("testcase:create")),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    """Case viết tay (case sinh tự động đến từ Test Case Builder); vào thẳng PENDING."""
    case = await create_test_case(session, actor, body)
    await session.commit()
    return await respond(session, case, actor)


def library_conditions(
    actor: Principal,
    *,
    map_code: list[str],
    adversary_type: list[str],
    environment_code: list[str],
    danger_level: list[DangerLevel],
    statuses: list[TestCaseStatus],
    include_discarded: bool,
    builder_session_id: int | None,
    creator_id: int | None,
    tag: list[str],
    decided_from: datetime | None = None,
    decided_to: datetime | None = None,
    mode: RuntimeMode | None = None,
) -> list:
    """Các bộ lọc SQL của danh sách case. Các giá trị trong một bộ lọc ghép bằng OR, các bộ lọc ghép bằng AND.

    Chỉ liệt kê case thuộc runtime mode của project (docs/07-bridge-va-chay-kich-ban.md)."""
    conditions = [TestCase.project_id == actor.project_id, TestCase.archived_at.is_(None), case_in_mode(mode)]
    if statuses:
        conditions.append(TestCase.status.in_(statuses))
    elif not include_discarded:
        # Case đã discard là việc dọn dẹp của chính người tạo; chỉ hiện khi được yêu cầu.
        conditions.append(TestCase.status != TestCaseStatus.DISCARDED)
    for column, values in (
        (TestCase.map_code, map_code),
        (TestCase.adversary_type, adversary_type),
        (TestCase.environment_code, environment_code),
        (TestCase.danger_level, danger_level),
    ):
        values = [value for value in values if value]
        if values:
            conditions.append(column.in_(values))
    if builder_session_id is not None:
        conditions.append(TestCase.builder_session_id == builder_session_id)
    if creator_id is not None:
        conditions.append(TestCase.created_by == creator_id)
    if decided_from is not None:
        conditions.append(TestCase.decided_at >= decided_from)
    if decided_to is not None:
        conditions.append(TestCase.decided_at < decided_to)
    names = sorted({name.strip().lower() for name in tag if name.strip()})
    if names:
        conditions.append(
            TestCase.id.in_(
                select(test_case_tags.c.test_case_id)
                .join(Tag, Tag.id == test_case_tags.c.tag_id)
                .where(func.lower(Tag.name).in_(names))
            )
        )
    return conditions


@router.get("", response_model=PageResponse)
async def list_cases(
    map_code: list[str] = Query(default_factory=list),
    adversary_type: list[str] = Query(default_factory=list),
    environment_code: list[str] = Query(default_factory=list),
    danger_level: list[DangerLevel] = Query(default_factory=list),
    status_value: list[TestCaseStatus] | None = Query(default=None, alias="status"),
    # Giữ lại cho màn hình Test Suite: giống status=APPROVED.
    approved_only: bool = False,
    include_discarded: bool = False,
    builder_session_id: int | None = None,
    creator_id: int | None = None,
    tag: list[str] = Query(default_factory=list),
    # Khoảng ngày duyệt (cột "Ngày duyệt" của Test Suite); decided_to không tính biên.
    decided_from: datetime | None = None,
    decided_to: datetime | None = None,
    q: str | None = Query(default=None, max_length=500),
    # Khi có q: xếp hạng theo ý nghĩa (pgvector + từ khóa) thay vì lọc chuỗi con trong title/description.
    semantic: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> PageResponse:
    conditions = library_conditions(
        actor,
        map_code=map_code, adversary_type=adversary_type, environment_code=environment_code, danger_level=danger_level,
        statuses=[TestCaseStatus.APPROVED] if approved_only else (status_value or []),
        include_discarded=include_discarded, builder_session_id=builder_session_id, creator_id=creator_id, tag=tag,
        decided_from=decided_from, decided_to=decided_to, mode=await project_mode(session, actor.project_id),
    )
    prompt = (q or "").strip()
    if prompt and semantic:
        matches, mode = await rank_library(session, conditions, prompt)
        window = matches[(page - 1) * page_size: page * page_size]
        by_id = {case.id: case for case in (await session.scalars(
            select(TestCase).where(TestCase.id.in_([match.case_id for match in window]))
        )).all()}
        cases = [by_id[match.case_id] for match in window if match.case_id in by_id]
        return PageResponse(
            items=await case_responses(session, cases, actor), page=page, page_size=page_size, total=len(matches),
            retrieval_mode=mode,
            matches=[CaseMatch(case_id=m.case_id, score=m.score, semantic=m.semantic, keyword=m.keyword) for m in window],
        )
    if prompt:
        pattern = f"%{prompt}%"
        conditions.append(or_(TestCase.title.ilike(pattern), TestCase.description.ilike(pattern), TestCase.case_key.ilike(pattern)))
    total = int(await session.scalar(select(func.count()).select_from(TestCase).where(*conditions)) or 0)
    order = (TestCase.builder_variant_no, TestCase.id) if builder_session_id else (TestCase.updated_at.desc(), TestCase.id.desc())
    cases = list((await session.scalars(
        select(TestCase).where(*conditions).order_by(*order).offset((page - 1) * page_size).limit(page_size)
    )).all())
    return PageResponse(items=await case_responses(session, cases, actor), page=page, page_size=page_size, total=total)


@router.get("/facets", response_model=LibraryFacets)
async def library_facets(
    approved_only: bool = False,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> LibraryFacets:
    """Các giá trị menu lọc đưa ra: chỉ những giá trị mà có case trong phạm vi thực sự mang."""
    scope = [TestCase.project_id == actor.project_id, TestCase.archived_at.is_(None), case_in_mode(await project_mode(session, actor.project_id))]
    scope.append(TestCase.status == TestCaseStatus.APPROVED if approved_only else TestCase.status != TestCaseStatus.DISCARDED)

    async def distinct(column) -> list[str]:
        values = (await session.scalars(select(column).where(*scope).distinct())).all()
        return sorted(str(value) for value in values if value)

    tags = (await session.scalars(
        select(Tag.name).join(test_case_tags, test_case_tags.c.tag_id == Tag.id)
        .join(TestCase, TestCase.id == test_case_tags.c.test_case_id).where(*scope).distinct()
    )).all()
    return LibraryFacets(
        map_codes=await distinct(TestCase.map_code),
        adversary_types=await distinct(TestCase.adversary_type),
        environment_codes=await distinct(TestCase.environment_code),
        tags=sorted(tags, key=str.lower),
    )


@router.post("/search", response_model=SearchResponse)
async def search_cases(
    body: SearchRequest,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> SearchResponse:
    cases = (await session.scalars(
        select(TestCase).where(
            TestCase.project_id == actor.project_id,
            TestCase.archived_at.is_(None),
            TestCase.status != TestCaseStatus.DISCARDED,
            case_in_mode(await project_mode(session, actor.project_id)),
        )
    )).all()
    filters = body.filters
    words = {word for word in body.query.lower().split() if word}
    hits: list[SearchHit] = []
    for case in cases:
        tags = {tag_item.name.lower() for tag_item in case.tags}
        if (
            (filters.map_code and case.map_code not in filters.map_code)
            or (filters.adversary_type and case.adversary_type not in filters.adversary_type)
            or (filters.environment_code and case.environment_code not in filters.environment_code)
            or (filters.danger_level and case.danger_level not in filters.danger_level)
            or (filters.status and case.status not in filters.status)
            or (filters.creator_id and case.created_by not in filters.creator_id)
            or (filters.tag and not {value.lower() for value in filters.tag}.issubset(tags))
        ):
            continue
        haystack = f"{case.title} {case.description or ''} {case.adversary_type} {case.environment_code} {' '.join(tags)}".lower()
        score = sum(word in haystack for word in words) / len(words) if words else None
        if words and score == 0 and body.mode in {"keyword", "hybrid"}:
            continue
        hits.append(SearchHit(
            case_id=case.id, case_key=case.case_key, revision=case.revision, title=case.title, status=case.status,
            map_code=case.map_code, adversary_type=case.adversary_type, environment_code=case.environment_code,
            danger_level=case.danger_level, tags=sorted(tags), score=score,
            matched_by=["filter"] + (["keyword"] if words else []),
        ))
    hits.sort(key=lambda hit: (hit.score is not None, hit.score or 0, hit.case_id), reverse=True)
    start = (body.page - 1) * body.page_size
    fallback = body.mode in {"semantic", "hybrid"} and get_provider() is None
    return SearchResponse(items=hits[start : start + body.page_size], page=body.page, page_size=body.page_size,
                          total=len(hits), semantic_fallback=fallback)


# Route batch và lock khai báo trước /{case_id} để "batch"/"lock" không bị parse thành id.
@router.post("/batch/decision", response_model=BatchResponse)
async def batch_decide(
    body: BatchDecisionRequest,
    actor: Principal = Depends(require("review:decide")),
    session: AsyncSession = Depends(get_session),
) -> BatchResponse:
    """Mỗi case được quyết định trong transaction riêng; một case bị từ chối không chặn các case khác."""
    results = []
    for case_id in dict.fromkeys(body.ids):
        try:
            case = await get_case(session, actor.project_id, case_id, locked=True)
            await decide_test_case(session, case, actor, body.decision)
            await session.commit()
            results.append(BatchItemResult(id=case_id, status=case.status))
        except DomainError as exc:
            await session.rollback()
            results.append(BatchItemResult(id=case_id, error=exc.details.get("code") or exc.code, message=exc.message))
    return BatchResponse(results=results)


@router.post("/batch/discard", response_model=BatchResponse)
async def batch_discard(
    body: BatchDiscardRequest,
    actor: Principal = Depends(require("testcase:discard")),
    session: AsyncSession = Depends(get_session),
) -> BatchResponse:
    results = []
    for case_id in dict.fromkeys(body.ids):
        try:
            case = await get_case(session, actor.project_id, case_id, locked=True)
            await discard_test_case(session, case, actor)
            await session.commit()
            results.append(BatchItemResult(id=case_id, status=case.status))
        except DomainError as exc:
            await session.rollback()
            results.append(BatchItemResult(id=case_id, error=exc.details.get("code") or exc.code, message=exc.message))
    return BatchResponse(results=results)


@router.post("/lock", response_model=LockResponse)
async def lock_cases(
    body: LockRequest,
    actor: Principal = Depends(require("suite:run")),
    session: AsyncSession = Depends(get_session),
) -> LockResponse:
    """Gọi khi đưa case vào simulator run: từ đó case chỉ đọc vĩnh viễn."""
    runnable, skipped = await lock_for_run(session, actor.project_id, body.ids, actor.id)
    await session.commit()
    return LockResponse(
        locked=[case.id for case in runnable],
        skipped=[BatchItemResult(id=case_id, error=reason) for case_id, reason in skipped],
    )


@router.get("/{case_id}", response_model=TestCaseResponse)
async def read_case(
    case_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id)
    return (await case_responses(session, [case], actor))[0]


@router.patch("/{case_id}", response_model=TestCaseResponse)
async def patch_case(
    case_id: int,
    body: TestCaseUpdate,
    actor: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id, locked=True)
    await edit_test_case(session, case, body, actor)
    await session.commit()
    return await respond(session, case, actor)


@router.post("/{case_id}/xosc", response_model=UploadResponse)
async def post_xosc(
    case_id: int,
    file: UploadFile = File(...),
    expected_revision: int | None = Form(default=None),
    actor: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
) -> UploadResponse:
    content = await file.read(get_settings().max_xosc_size_bytes + 1)
    if len(content) > get_settings().max_xosc_size_bytes:
        raise ValidationFailed("XOSC file exceeds configured size limit")
    case = await get_case(session, actor.project_id, case_id, locked=True)
    artifact = await replace_xosc(session, case, actor, content, file.filename or "scenario.xosc",
                                  file.content_type or "application/xml", expected_revision)
    await session.commit()
    return UploadResponse(artifact_id=artifact.id, sha256=artifact.sha256, size_bytes=artifact.size_bytes)


@router.get("/{case_id}/xosc")
async def get_xosc(
    case_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> Response:
    case = await get_case(session, actor.project_id, case_id)
    artifact = await session.get(Artifact, case.xosc_artifact_id) if case.xosc_artifact_id else None
    if artifact is None:
        raise ValidationFailed("Test case has no XOSC file")
    return Response(
        artifact.content,
        media_type=artifact.content_type or "application/xml",
        headers={"Content-Disposition": content_disposition(f"{case.case_key}.xosc")},
    )


@router.get("/{case_id}/validation-trace")
async def get_validation_trace(
    case_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """trace.v1 của lần chạy CARLA với ego không tự lái, tạo khi sinh case (bản xem trước); 404 nếu không có."""
    case = await get_case(session, actor.project_id, case_id)
    artifact_id = trace_artifact_id(case)
    trace = read_case_trace(await session.get(Artifact, artifact_id) if artifact_id else None, case)
    if trace is None:
        raise NotFound("Test case has no validation trace")
    return trace


@router.post("/{case_id}/decision", response_model=TestCaseResponse)
async def decide(
    case_id: int,
    body: DecisionRequest,
    actor: Principal = Depends(require("review:decide")),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id, locked=True)
    await decide_test_case(session, case, actor, body.decision, body.expected_revision)
    await session.commit()
    return await respond(session, case, actor)


@router.post("/{case_id}/decision/undo", response_model=TestCaseResponse)
async def undo(
    case_id: int,
    actor: Principal = Depends(require("review:decide")),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id, locked=True)
    await undo_decision(session, case, actor)
    await session.commit()
    return await respond(session, case, actor)


@router.post("/{case_id}/discard", response_model=TestCaseResponse)
async def discard(
    case_id: int,
    actor: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id, locked=True)
    await discard_test_case(session, case, actor)
    await session.commit()
    return await respond(session, case, actor)


@router.post("/{case_id}/restore", response_model=TestCaseResponse)
async def restore(
    case_id: int,
    actor: Principal = Depends(current_principal),
    session: AsyncSession = Depends(get_session),
) -> TestCaseResponse:
    case = await get_case(session, actor.project_id, case_id, locked=True)
    await restore_test_case(session, case, actor)
    await session.commit()
    return await respond(session, case, actor)


async def decision_responses(session: AsyncSession, rows: list[TestCaseDecision]) -> list[DecisionResponse]:
    names = await user_names(session, [row.decided_by for row in rows])
    cases = {
        case.id: case
        for case in (await session.scalars(select(TestCase).where(TestCase.id.in_({row.test_case_id for row in rows})))).all()
    } if rows else {}
    return [
        DecisionResponse(
            id=row.id, test_case_id=row.test_case_id,
            case_key=cases[row.test_case_id].case_key if row.test_case_id in cases else None,
            title=cases[row.test_case_id].title if row.test_case_id in cases else None,
            decision=row.decision, revision=row.revision, config_sha256=row.config_sha256,
            decided_by=row.decided_by, decided_by_name=names.get(row.decided_by),
            created_at=row.created_at, undone_at=row.undone_at,
        )
        for row in rows
    ]


@router.get("/{case_id}/decisions", response_model=list[DecisionResponse])
async def case_decisions(
    case_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> list[DecisionResponse]:
    await get_case(session, actor.project_id, case_id)
    rows = list((await session.scalars(
        select(TestCaseDecision)
        .where(TestCaseDecision.project_id == actor.project_id, TestCaseDecision.test_case_id == case_id)
        .order_by(TestCaseDecision.created_at.desc(), TestCaseDecision.id.desc())
    )).all())
    return await decision_responses(session, rows)


@decisions_router.get("", response_model=list[DecisionResponse])
async def list_decisions(
    decision: TestCaseDecisionValue | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> list[DecisionResponse]:
    """Lịch sử quyết định của project, mới nhất trước (quyết định đã hoàn tác được liệt kê kèm undone_at)."""
    statement = (
        select(TestCaseDecision)
        .where(TestCaseDecision.project_id == actor.project_id)
        .order_by(TestCaseDecision.created_at.desc(), TestCaseDecision.id.desc())
        .limit(limit)
    )
    if decision is not None:
        statement = statement.where(TestCaseDecision.decision == decision)
    return await decision_responses(session, list((await session.scalars(statement)).all()))


__all__ = ["router", "decisions_router", "case_response"]
