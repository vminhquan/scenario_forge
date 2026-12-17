"""Which rows belong to a project's runtime mode (docs/07-bridge-va-chay-kich-ban.md).

SHARED data is what the shared CARLA machine synced (DEFAULT snapshots uploaded by a Bridge with is_shared) and the
test cases generated against it; everything else belongs to OWN. A project that has not chosen yet filters like OWN.
"""
from __future__ import annotations

from sqlalchemy import and_, exists, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infrastructure.models import Bridge, BridgeConnection, CarlaCatalogSnapshot, CatalogSource, Project, RuntimeMode, TestCase, TestSuiteRun


def effective(mode: RuntimeMode | None) -> RuntimeMode:
    return mode or RuntimeMode.OWN


async def project_mode(session: AsyncSession, project_id: int) -> RuntimeMode:
    return effective(await session.scalar(select(Project.runtime_mode).where(Project.id == project_id)))


def shared_bridge_ids():
    return select(Bridge.id).where(Bridge.is_shared.is_(True))


def shared_snapshot():
    """Filter on CarlaCatalogSnapshot: synced by the shared machine."""
    return and_(
        CarlaCatalogSnapshot.source == CatalogSource.DEFAULT,
        CarlaCatalogSnapshot.worker_installation_id.in_(shared_bridge_ids()),
    )


def shared_snapshot_ids():
    return select(CarlaCatalogSnapshot.id).where(shared_snapshot())


def own_snapshot(project_id: int):
    """The project's own data: IMPORT, and WORKER synced by its current Bridge (or by any Bridge while none is paired)."""
    active = (BridgeConnection.project_id == project_id, BridgeConnection.revoked_at.is_(None))
    return and_(
        CarlaCatalogSnapshot.project_id == project_id,
        CarlaCatalogSnapshot.source.in_([CatalogSource.WORKER, CatalogSource.IMPORT]),
        or_(
            CarlaCatalogSnapshot.source != CatalogSource.WORKER,
            ~exists().where(*active),
            CarlaCatalogSnapshot.worker_installation_id.in_(select(BridgeConnection.bridge_id).where(*active)),
        ),
    )


def snapshot_in_mode(project_id: int, mode: RuntimeMode | None):
    return shared_snapshot() if effective(mode) is RuntimeMode.SHARED else own_snapshot(project_id)


def case_in_mode(mode: RuntimeMode | None):
    """Filter on TestCase."""
    shared = TestCase.catalog_snapshot_id.in_(shared_snapshot_ids())
    if effective(mode) is RuntimeMode.SHARED:
        return shared
    return or_(TestCase.catalog_snapshot_id.is_(None), not_(shared))


def run_in_mode(mode: RuntimeMode | None):
    """Filter on TestSuiteRun (Bridge runs only)."""
    if effective(mode) is RuntimeMode.SHARED:
        return TestSuiteRun.target == RuntimeMode.SHARED
    return or_(TestSuiteRun.target == RuntimeMode.OWN, and_(TestSuiteRun.target.is_(None), TestSuiteRun.bridge_connection_id.is_not(None)))


async def case_mode(session: AsyncSession, catalog_snapshot_id: int | None) -> RuntimeMode:
    if catalog_snapshot_id is None:
        return RuntimeMode.OWN
    shared = await session.scalar(select(exists().where(CarlaCatalogSnapshot.id == catalog_snapshot_id, shared_snapshot())))
    return RuntimeMode.SHARED if shared else RuntimeMode.OWN
