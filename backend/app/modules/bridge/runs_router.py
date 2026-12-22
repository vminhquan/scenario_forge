"""Simulator Runner: chạy các test case đã phê duyệt trên Bridge của project (CARLA trên máy của user)."""
from __future__ import annotations

import gzip
import json

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.bridge.hub import hub
from app.modules.bridge.schemas import (
    ADS_OPTIONS,
    SHARED_DEFAULT_ADS,
    AdsOption,
    CaseRunEntry,
    SimulatorRunBridge,
    SimulatorRunCreate,
    SimulatorRunDetail,
    SimulatorRunJob,
    SimulatorRunSummary,
)
from app.modules.bridge.runs import dispatch_shared
from app.modules.bridge.service import bridge_online
from app.modules.runtime.scope import case_in_mode, project_mode, run_in_mode
from app.modules.runtime.service import SHARED_NAME, publish_shared_status, runs_requested_last_hour, shared_bridge, shared_queue_ids
from app.modules.bridge.verdict import collision_count, collision_verdict
from app.modules.identity.dependencies import Principal, require
from app.modules.testcase.service import lock_for_run, user_names
from app.shared.config import get_settings
from app.shared.domain.errors import Conflict, NotFound, TooManyRequests, ValidationFailed
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import (
    Artifact,
    Bridge,
    BridgeConnection,
    ResultArtifactRole,
    RunResultArtifact,
    RunJob,
    RunJobStatus,
    RunResult,
    RunVerdict,
    RuntimeMode,
    SuiteRunStatus,
    TestCase,
    TestSuiteRun,
)

router = APIRouter(prefix="/simulator-runs", tags=["simulator-runs"])

ACTIVE = (RunJobStatus.QUEUED, RunJobStatus.CLAIMED, RunJobStatus.RUNNING)
# Run chạy qua Bridge (OWN qua một connection, SHARED trên máy dùng chung); hàng đợi worker cũ không có cả hai.
BRIDGE_RUN = or_(TestSuiteRun.bridge_connection_id.is_not(None), TestSuiteRun.target == RuntimeMode.SHARED)


class CaseNotInMode(ValidationFailed):
    code = "CASE_NOT_IN_RUNTIME_MODE"


class RateLimited(TooManyRequests):
    code = "RATE_LIMITED"


async def traced_results(session: AsyncSession, result_ids: list[int]) -> set[int]:
    if not result_ids:
        return set()
    return set((await session.scalars(
        select(RunResultArtifact.run_result_id).where(
            RunResultArtifact.run_result_id.in_(result_ids), RunResultArtifact.role == ResultArtifactRole.TRACE
        )
    )).all())


FACTORS = ("behaviour", "weather_preset", "lighting", "speed_band")


def case_factors(case: TestCase) -> dict[str, str]:
    spec = (case.scenario_input or {}).get("test_spec") if isinstance(case.scenario_input, dict) else None
    scenario = (spec or {}).get("test_scenario") if isinstance(spec, dict) else None
    if not isinstance(scenario, dict):
        return {}
    return {name: str(scenario[name]) for name in FACTORS if scenario.get(name)}


def job_view(job: RunJob, case: TestCase, result: RunResult | None, has_trace: bool = False) -> SimulatorRunJob:
    metrics = (result.metrics if result else None) or {}
    ttc = metrics.get("min_ttc_seconds")
    collisions = collision_count(metrics)
    collision = (collisions > 0 if collisions is not None else metrics.get("collision")
                 if isinstance(metrics.get("collision"), bool) else None)
    return SimulatorRunJob(
        test_case_id=case.id, case_key=case.case_key, title=case.title, map_code=case.map_code,
        adversary_type=case.adversary_type, environment_code=case.environment_code, danger_level=case.danger_level,
        revision=result.revision if result else case.revision, status=job.status,
        verdict=collision_verdict(result.verdict, metrics) if result else None,
        collision=collision if result else None,
        min_ttc_seconds=float(ttc) if isinstance(ttc, int | float) else None,
        duration_ms=result.duration_ms if result else None, exit_code=result.scenario_runner_exit_code if result else None,
        metrics=metrics, error_code=job.error_code, error_message=job.error_message,
        started_at=job.started_at, finished_at=job.finished_at, has_trace=has_trace, factors=case_factors(case),
    )


async def run_views(session: AsyncSession, runs: list[TestSuiteRun], *, with_jobs: bool) -> list[SimulatorRunDetail]:
    if not runs:
        return []
    run_ids = [run.id for run in runs]
    rows = (
        await session.execute(
            select(RunJob, TestCase, RunResult)
            .join(TestCase, TestCase.id == RunJob.test_case_id)
            .outerjoin(RunResult, RunResult.run_job_id == RunJob.id)
            .where(RunJob.suite_run_id.in_(run_ids))
            .order_by(TestCase.map_code, RunJob.id)
        )
    ).all()
    connection_ids = {run.bridge_connection_id for run in runs if run.bridge_connection_id}
    connections = {
        item.id: item
        for item in (await session.scalars(select(BridgeConnection).where(BridgeConnection.id.in_(connection_ids)))).all()
    } if connection_ids else {}
    names = await user_names(session, [run.requested_by for run in runs])
    traced = await traced_results(session, [result.id for _, _, result in rows if result is not None])
    queue: list[int] = []
    shared: Bridge | None = None
    if any(run.target is RuntimeMode.SHARED for run in runs):
        queue = await shared_queue_ids(session)
        shared = await shared_bridge(session)
    views = []
    for run in runs:
        jobs = [(job, case, result) for job, case, result in rows if job.suite_run_id == run.id]
        connection = connections.get(run.bridge_connection_id or 0)
        verdicts = [collision_verdict(result.verdict, result.metrics or {}) for _, _, result in jobs if result is not None]
        if run.target is RuntimeMode.SHARED:
            bridge_view = SimulatorRunBridge(connection_uid=None, name=SHARED_NAME, online=bridge_online(shared) if shared else False)
        elif connection:
            bridge_view = SimulatorRunBridge(connection_uid=connection.uid, name=connection.bridge.name, online=bridge_online(connection.bridge))
        else:
            bridge_view = None
        views.append(
            SimulatorRunDetail(
                id=run.id, status=run.status, created_at=run.created_at, started_at=run.started_at, finished_at=run.finished_at,
                dispatched_at=run.dispatched_at, accepted_at=run.accepted_at,
                requested_by=run.requested_by, requested_by_name=names.get(run.requested_by), ads=run.ads,
                bridge=bridge_view,
                target=run.target or RuntimeMode.OWN,
                queue_position=queue.index(run.id) + 1 if run.id in queue else None,
                total=len(jobs),
                done=sum(job.status not in ACTIVE for job, _, _ in jobs),
                passed=verdicts.count(RunVerdict.PASS),
                failed=verdicts.count(RunVerdict.FAIL),
                invalid=verdicts.count(RunVerdict.INVALID),
                errors=verdicts.count(RunVerdict.ERROR) + sum(job.status is RunJobStatus.FAILED for job, _, _ in jobs),
                test_case_ids=[case.id for _, case, _ in jobs],
                jobs=[job_view(job, case, result, result is not None and result.id in traced) for job, case, result in jobs]
                if with_jobs else [],
            )
        )
    return views


async def get_run(session: AsyncSession, project_id: int, run_id: int, *, locked: bool = False) -> TestSuiteRun:
    run = await session.get(TestSuiteRun, run_id, with_for_update=locked)
    if run is None or run.project_id != project_id or (run.bridge_connection_id is None and run.target is not RuntimeMode.SHARED):
        raise NotFound("Simulator run not found")
    return run


@router.get("/ads", response_model=list[AdsOption])
async def list_ads(actor: Principal = Depends(require("suite:read"))) -> list[AdsOption]:
    """Các ADS mà màn hình Test Suite cho chọn để lái ego của một run."""
    return [AdsOption(id=key, **value) for key, value in ADS_OPTIONS.items()]


@router.post("", response_model=SimulatorRunDetail, status_code=status.HTTP_202_ACCEPTED)
async def create_simulator_run(
    body: SimulatorRunCreate,
    actor: Principal = Depends(require("suite:run")),
    session: AsyncSession = Depends(get_session),
) -> SimulatorRunDetail:
    """Khoá các test case đã phê duyệt, xếp mỗi case một job và gửi cả run tới Bridge (run.assign).

    Project OWN chạy trên Bridge đã pair; project SHARED vào hàng đợi của máy dùng chung (ADS dùng chung, có giới hạn)."""
    settings = get_settings()
    mode = await project_mode(session, actor.project_id)
    connection = None
    if mode is RuntimeMode.SHARED:
        if await shared_bridge(session) is None:
            raise Conflict("Hệ thống chưa có máy CARLA mặc định")
        if len(set(body.test_case_ids)) > settings.shared_run_max_cases:
            raise ValidationFailed(f"Máy mặc định chạy tối đa {settings.shared_run_max_cases} test case mỗi phiên")
        if await runs_requested_last_hour(session, actor.id) >= settings.shared_runs_per_user_per_hour:
            raise RateLimited(f"Mỗi người được chạy tối đa {settings.shared_runs_per_user_per_hour} phiên mỗi giờ trên máy mặc định")
        ads = body.ads or SHARED_DEFAULT_ADS
        if not ADS_OPTIONS[ads].get("shared"):
            raise ValidationFailed(f"Máy mặc định không chạy {ADS_OPTIONS[ads]['name']}")
    else:
        if not body.connection_uid:
            raise ValidationFailed("Chọn Bridge để chạy")
        if body.ads is None:
            raise ValidationFailed("Chọn ADS điều khiển xe ego")
        connection = await session.scalar(
            select(BridgeConnection).where(
                BridgeConnection.uid == body.connection_uid, BridgeConnection.project_id == actor.project_id, BridgeConnection.revoked_at.is_(None)
            )
        )
        if connection is None:
            raise NotFound("Bridge connection not found")
        ads = body.ads
    wanted = list(dict.fromkeys(body.test_case_ids))
    foreign = (await session.scalars(
        select(TestCase.id).where(TestCase.project_id == actor.project_id, TestCase.id.in_(wanted), ~case_in_mode(mode))
    )).all()
    if foreign:
        raise CaseNotInMode("Có test case không thuộc chế độ chạy hiện tại của project", {"test_case_ids": list(foreign)})
    # Case không có file .xosc thì không chạy được; để nguyên không khoá.
    no_xosc = set(
        (await session.scalars(
            select(TestCase.id).where(TestCase.project_id == actor.project_id, TestCase.id.in_(wanted), TestCase.xosc_artifact_id.is_(None))
        )).all()
    )
    runnable, skipped = await lock_for_run(session, actor.project_id, [case_id for case_id in wanted if case_id not in no_xosc], actor.id)
    skipped = [*skipped, *((case_id, "NO_XOSC") for case_id in wanted if case_id in no_xosc)]
    if not runnable:
        raise Conflict("Không có test case nào chạy được (cần Đã phê duyệt và có tệp .xosc)", {"skipped": [{"id": i, "reason": r} for i, r in skipped]})
    run = TestSuiteRun(
        project_id=actor.project_id, suite_id=None, requested_by=actor.id, status=SuiteRunStatus.QUEUED,
        total_jobs=len(runnable), bridge_connection_id=connection.id if connection else None, ads=ads, target=mode,
        bridge_id=connection.bridge_id if connection else (await shared_bridge(session)).id,
    )
    session.add(run)
    await session.flush()
    for case in sorted(runnable, key=lambda item: item.map_code):  # thứ tự job = thứ tự chạy: nhóm theo map
        session.add(RunJob(project_id=actor.project_id, suite_run_id=run.id, test_case_id=case.id, idempotency_key=f"sim:{run.id}:case:{case.id}"))
    await record_audit(
        session, project_id=actor.project_id, actor_user_id=actor.id, action="SIMULATOR_RUN_REQUESTED", entity_type="TEST_SUITE_RUN",
        entity_id=run.id, after_data={"target": mode.value, "connection_uid": connection.uid if connection else None, "ads": ads,
                                      "total": len(runnable), "skipped": [i for i, _ in skipped]},
    )
    await session.commit()
    if connection is not None:
        await hub.request_dispatch(connection.bridge_id, run.id)
    else:
        await dispatch_shared()
        await publish_shared_status(session)
    await session.refresh(run)
    view = (await run_views(session, [run], with_jobs=True))[0]
    view.skipped = [{"id": case_id, "reason": reason} for case_id, reason in skipped]
    return view


@router.get("", response_model=list[SimulatorRunSummary])
async def list_simulator_runs(
    limit: int = Query(default=100, ge=1, le=500),
    actor: Principal = Depends(require("suite:read")),
    session: AsyncSession = Depends(get_session),
) -> list[SimulatorRunSummary]:
    runs = (
        await session.scalars(
            select(TestSuiteRun)
            .where(TestSuiteRun.project_id == actor.project_id, run_in_mode(await project_mode(session, actor.project_id)))
            .order_by(TestSuiteRun.id.desc())
            .limit(limit)
        )
    ).all()
    return [SimulatorRunSummary(**view.model_dump(exclude={"jobs", "skipped"})) for view in await run_views(session, list(runs), with_jobs=False)]


@router.get("/by-case/{case_id}", response_model=list[CaseRunEntry])
async def case_runs(
    case_id: int,
    actor: Principal = Depends(require("suite:read")),
    session: AsyncSession = Depends(get_session),
) -> list[CaseRunEntry]:
    rows = (
        await session.execute(
            select(TestSuiteRun, RunJob, TestCase, RunResult)
            .join(RunJob, RunJob.suite_run_id == TestSuiteRun.id)
            .join(TestCase, TestCase.id == RunJob.test_case_id)
            .outerjoin(RunResult, RunResult.run_job_id == RunJob.id)
            .where(TestSuiteRun.project_id == actor.project_id, BRIDGE_RUN, RunJob.test_case_id == case_id)
            .order_by(TestSuiteRun.id.desc())
        )
    ).all()
    names = await user_names(session, [run.requested_by for run, *_ in rows])
    traced = await traced_results(session, [result.id for *_, result in rows if result is not None])
    return [
        CaseRunEntry(run_id=run.id, created_at=run.created_at, requested_by_name=names.get(run.requested_by),
                     job=job_view(job, case, result, result is not None and result.id in traced))
        for run, job, case, result in rows
    ]


@router.get("/{run_id}", response_model=SimulatorRunDetail)
async def read_simulator_run(
    run_id: int,
    actor: Principal = Depends(require("suite:read")),
    session: AsyncSession = Depends(get_session),
) -> SimulatorRunDetail:
    run = await get_run(session, actor.project_id, run_id)
    return (await run_views(session, [run], with_jobs=True))[0]


@router.get("/{run_id}/cases/{test_case_id}/trace")
async def read_trace(
    run_id: int,
    test_case_id: int,
    actor: Principal = Depends(require("suite:read")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """trace.v1 mà Bridge ghi lại trong lúc test case chạy (Run Replay)."""
    run = await get_run(session, actor.project_id, run_id)
    content = await session.scalar(
        select(Artifact.content)
        .join(RunResultArtifact, RunResultArtifact.artifact_id == Artifact.id)
        .join(RunResult, RunResult.id == RunResultArtifact.run_result_id)
        .join(RunJob, RunJob.id == RunResult.run_job_id)
        .where(RunJob.suite_run_id == run.id, RunJob.test_case_id == test_case_id, RunResultArtifact.role == ResultArtifactRole.TRACE)
    )
    if content is None:
        raise NotFound("Trace not found")
    return json.loads(gzip.decompress(content))
