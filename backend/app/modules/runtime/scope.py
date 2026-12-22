"""Những dòng dữ liệu nào thuộc runtime mode của một project (docs/07-bridge-va-chay-kich-ban.md).

Dữ liệu SHARED là những gì máy CARLA dùng chung đã đồng bộ (snapshot DEFAULT do Bridge có is_shared upload) và các
test case sinh dựa trên đó; mọi thứ khác thuộc OWN. Project chưa chọn chế độ thì được lọc như OWN.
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
    """Bộ lọc trên CarlaCatalogSnapshot: do máy dùng chung đồng bộ."""
    return and_(
        CarlaCatalogSnapshot.source == CatalogSource.DEFAULT,
        CarlaCatalogSnapshot.worker_installation_id.in_(shared_bridge_ids()),
    )


def shared_snapshot_ids():
    return select(CarlaCatalogSnapshot.id).where(shared_snapshot())


def own_snapshot(project_id: int):
    """Dữ liệu riêng của project: IMPORT, và WORKER do Bridge hiện tại đồng bộ (hoặc do bất kỳ Bridge nào khi chưa pair Bridge nào)."""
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
    """Bộ lọc trên TestCase."""
    shared = TestCase.catalog_snapshot_id.in_(shared_snapshot_ids())
    if effective(mode) is RuntimeMode.SHARED:
        return shared
    return or_(TestCase.catalog_snapshot_id.is_(None), not_(shared))


def run_in_mode(mode: RuntimeMode | None):
    """Bộ lọc trên TestSuiteRun (chỉ run chạy qua Bridge)."""
    if effective(mode) is RuntimeMode.SHARED:
        return TestSuiteRun.target == RuntimeMode.SHARED
    return or_(TestSuiteRun.target == RuntimeMode.OWN, and_(TestSuiteRun.target.is_(None), TestSuiteRun.bridge_connection_id.is_not(None)))


async def case_mode(session: AsyncSession, catalog_snapshot_id: int | None) -> RuntimeMode:
    if catalog_snapshot_id is None:
        return RuntimeMode.OWN
    shared = await session.scalar(select(exists().where(CarlaCatalogSnapshot.id == catalog_snapshot_id, shared_snapshot())))
    return RuntimeMode.SHARED if shared else RuntimeMode.OWN
