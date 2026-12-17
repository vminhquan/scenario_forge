"""Project runtime mode and the shared CARLA machine (docs/07-bridge-va-chay-kich-ban.md)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.bridge.hub import hub
from app.modules.bridge.service import bridge_online, now
from app.modules.runtime.scope import effective, shared_snapshot
from app.shared.config import get_settings
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.models import (
    Bridge,
    BridgeConnection,
    CarlaCatalogSnapshot,
    Project,
    RunJob,
    RunJobStatus,
    RuntimeMode,
    SuiteRunStatus,
    TestSuiteRun,
)

ACTIVE = (RunJobStatus.QUEUED, RunJobStatus.CLAIMED, RunJobStatus.RUNNING)
SHARED_NAME = "Máy CARLA mặc định"


async def shared_bridge(session: AsyncSession) -> Bridge | None:
    return await session.scalar(
        select(Bridge).where(Bridge.is_shared.is_(True), Bridge.revoked_at.is_(None)).order_by(Bridge.id).limit(1)
    )


def unfinished_shared_runs():
    """SHARED runs with test cases left, oldest first: the global queue of the shared machine."""
    return (
        select(TestSuiteRun)
        .where(
            TestSuiteRun.target == RuntimeMode.SHARED,
            exists().where(RunJob.suite_run_id == TestSuiteRun.id, RunJob.status.in_(ACTIVE)),
        )
        .order_by(TestSuiteRun.id)
    )


async def shared_queue_ids(session: AsyncSession) -> list[int]:
    return list((await session.scalars(unfinished_shared_runs().with_only_columns(TestSuiteRun.id))).all())


async def shared_maps(session: AsyncSession) -> list[dict[str, Any]]:
    """Newest snapshot per map synced by the shared machine."""
    rows = (
        await session.scalars(
            select(CarlaCatalogSnapshot)
            .where(shared_snapshot())
            .order_by(CarlaCatalogSnapshot.map_name, CarlaCatalogSnapshot.created_at.desc(), CarlaCatalogSnapshot.id.desc())
            .distinct(CarlaCatalogSnapshot.map_name)
        )
    ).all()
    return [
        {"snapshot_id": row.id, "map_name": row.map_name, "carla_version": row.carla_version, "synced_at": row.created_at}
        for row in rows
    ]


async def shared_status(session: AsyncSession, *, with_maps: bool = True) -> dict[str, Any]:
    settings = get_settings()
    bridge = await shared_bridge(session)
    status: dict[str, Any] = {
        "available": bridge is not None,
        "online": bridge_online(bridge) if bridge else False,
        "carla_reachable": bridge.carla_reachable if bridge else None,
        "name": SHARED_NAME,
        "queue_length": len(await shared_queue_ids(session)),
        "max_cases_per_run": settings.shared_run_max_cases,
        "runs_per_user_per_hour": settings.shared_runs_per_user_per_hour,
    }
    if with_maps:
        status["maps"] = await shared_maps(session)
    return status


async def publish_shared_status(session: AsyncSession) -> None:
    """Every page of a SHARED project hears when the shared machine goes on/offline or its queue moves."""
    status = await shared_status(session, with_maps=False)
    message = {"type": "shared.status", **{key: status[key] for key in ("online", "carla_reachable", "queue_length")}}
    project_ids = (await session.scalars(select(Project.id).where(Project.runtime_mode == RuntimeMode.SHARED, Project.deleted_at.is_(None)))).all()
    for project_id in project_ids:
        await hub.publish_project(project_id, message)


async def runs_requested_last_hour(session: AsyncSession, user_id: int) -> int:
    return await session.scalar(
        select(func.count(TestSuiteRun.id)).where(
            TestSuiteRun.target == RuntimeMode.SHARED,
            TestSuiteRun.requested_by == user_id,
            TestSuiteRun.created_at > now() - timedelta(hours=1),
        )
    ) or 0


# ---------------------------------------------------------------- switching


@dataclass
class SwitchResult:
    mode: RuntimeMode
    previous: RuntimeMode | None
    # (run id, Bridge running it) for every run cancelled: the Bridge gets run.cancel.
    cancelled: list[tuple[int, int | None]] = field(default_factory=list)
    cancelled_jobs: int = 0
    revoked: BridgeConnection | None = None


def _unfinished_runs(project_id: int, mode: RuntimeMode):
    target = TestSuiteRun.target == mode
    if mode is RuntimeMode.OWN:  # runs made before target existed
        target = target | (TestSuiteRun.target.is_(None) & TestSuiteRun.bridge_connection_id.is_not(None))
    return select(TestSuiteRun).where(
        TestSuiteRun.project_id == project_id, target,
        exists().where(RunJob.suite_run_id == TestSuiteRun.id, RunJob.status.in_(ACTIVE)),
    )


async def switch_preview(session: AsyncSession, project: Project, mode: RuntimeMode) -> dict[str, Any]:
    current = effective(project.runtime_mode)
    runs, jobs, revoke = 0, 0, False
    if project.runtime_mode is not mode:
        run_ids = (await session.scalars(_unfinished_runs(project.id, current).with_only_columns(TestSuiteRun.id))).all()
        runs = len(run_ids)
        if run_ids:
            jobs = await session.scalar(select(func.count(RunJob.id)).where(RunJob.suite_run_id.in_(run_ids), RunJob.status.in_(ACTIVE))) or 0
        revoke = mode is RuntimeMode.SHARED and await session.scalar(
            select(exists().where(BridgeConnection.project_id == project.id, BridgeConnection.revoked_at.is_(None)))
        )
    return {"mode": mode, "cancel_runs": runs, "cancel_jobs": jobs, "revoke_connection": bool(revoke)}


async def switch_mode(session: AsyncSession, project: Project, mode: RuntimeMode, actor_user_id: int | None) -> SwitchResult:
    """Turns `mode` on and the other one off: every unfinished run of the old mode is cancelled, and leaving OWN
    revokes the project's Bridge connection. The caller commits, then calls `announce_switch`."""
    result = SwitchResult(mode=mode, previous=project.runtime_mode)
    if project.runtime_mode is mode:
        return result
    current = effective(project.runtime_mode)
    runs = (await session.scalars(_unfinished_runs(project.id, current).with_for_update(of=TestSuiteRun))).all()
    for run in runs:
        bridge_id = run.bridge_id
        if bridge_id is None and run.bridge_connection_id is not None:
            bridge_id = await session.scalar(select(BridgeConnection.bridge_id).where(BridgeConnection.id == run.bridge_connection_id))
        jobs = (await session.scalars(select(RunJob).where(RunJob.suite_run_id == run.id, RunJob.status.in_(ACTIVE)).with_for_update())).all()
        for job in jobs:
            job.status, job.finished_at = RunJobStatus.CANCELLED, now()
            job.error_code, job.error_message = "MODE_SWITCHED", "Project đã đổi chế độ chạy nên phiên này bị huỷ"
        result.cancelled_jobs += len(jobs)
        run.completed_jobs = run.total_jobs
        run.status, run.finished_at = SuiteRunStatus.CANCELLED, now()
        result.cancelled.append((run.id, bridge_id))
    if mode is RuntimeMode.SHARED:
        result.revoked = await session.scalar(
            select(BridgeConnection).where(BridgeConnection.project_id == project.id, BridgeConnection.revoked_at.is_(None)).with_for_update(of=BridgeConnection)
        )
        if result.revoked is not None:
            result.revoked.revoked_at = now()
    project.runtime_mode = mode
    await record_audit(
        session, project_id=project.id, actor_user_id=actor_user_id, action="PROJECT_RUNTIME_MODE_CHANGED",
        entity_type="PROJECT", entity_id=project.id,
        before_data={"mode": result.previous.value if result.previous else None},
        after_data={"mode": mode.value, "cancelled_runs": [run_id for run_id, _ in result.cancelled],
                    "revoked_connection": result.revoked.uid if result.revoked else None},
    )
    return result


async def announce_switch(session: AsyncSession, project_id: int, result: SwitchResult) -> None:
    """After commit: stop the cancelled runs on their Bridge and tell the project's pages."""
    if result.previous is result.mode:
        return
    for run_id, bridge_id in result.cancelled:
        if bridge_id is not None:
            await hub.send_bridge(bridge_id, {"type": "run.cancel", "run_id": run_id, "reason": "MODE_SWITCHED"})
        await hub.publish_project(project_id, {"type": "run.updated", "run_id": run_id})
    if result.revoked is not None:
        hub.syncs.pop(result.revoked.uid, None)
        await hub.send_bridge(result.revoked.bridge_id, {"type": "connection.revoked", "connection_uid": result.revoked.uid, "project_id": project_id})
        await hub.publish_project(project_id, {"type": "bridge.unpaired", "connection_uid": result.revoked.uid})
    await hub.publish_project(
        project_id, {"type": "runtime.changed", "mode": result.mode.value, "cancelled_runs": [run_id for run_id, _ in result.cancelled]}
    )
    if any(bridge_id is not None for _, bridge_id in result.cancelled) and result.previous is RuntimeMode.SHARED:
        # The shared machine's queue moved: the next run goes out and every SHARED page sees the new length.
        from app.modules.bridge.runs import dispatch_shared

        await dispatch_shared()
        await publish_shared_status(session)
