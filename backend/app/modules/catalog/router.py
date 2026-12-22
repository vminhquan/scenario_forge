from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.importers import from_upload
from app.modules.catalog.options import build_options
from app.modules.catalog.schemas import CatalogImportRequest, CatalogImportResponse, CatalogSnapshotResponse, MetadataOptionsResponse
from app.modules.catalog.service import get_snapshot, in_project_mode, ingest_snapshot, parse_catalog, with_waypoints
from app.modules.identity.dependencies import Principal, require
from app.shared.config import get_settings
from app.shared.domain.errors import ValidationFailed
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import CarlaCatalogSnapshot, CatalogSource

router = APIRouter(prefix="/carla-catalog", tags=["carla-catalog"])


@router.get("/snapshots", response_model=list[CatalogSnapshotResponse])
async def list_snapshots(
    source: Literal["DEFAULT", "PROJECT"] | None = None,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> list[CatalogSnapshotResponse]:
    # Chỉ dữ liệu thuộc runtime mode của project; `source` lọc hẹp thêm (DEFAULT = dùng chung, PROJECT = của project).
    statement = select(CarlaCatalogSnapshot).where(await in_project_mode(session, actor.project_id))
    if source == "DEFAULT":
        statement = statement.where(CarlaCatalogSnapshot.project_id.is_(None))
    elif source == "PROJECT":
        statement = statement.where(CarlaCatalogSnapshot.project_id == actor.project_id)
    rows = (await session.scalars(statement.order_by(CarlaCatalogSnapshot.created_at.desc(), CarlaCatalogSnapshot.id.desc()))).all()
    return [CatalogSnapshotResponse.from_model(row) for row in rows]


@router.get("/metadata-options", response_model=MetadataOptionsResponse)
async def metadata_options(
    snapshot_id: int | None = None,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> MetadataOptionsResponse:
    """Các lựa chọn cho 5 field metadata của version, tính từ các CARLA catalog mà project này nhìn thấy
    (hoặc từ một snapshot). Chỉ đọc các key nhẹ của catalog, không bao giờ đọc waypoints."""
    catalog = CarlaCatalogSnapshot.catalog
    statement = (
        select(
            CarlaCatalogSnapshot,
            catalog["vehicles"],
            catalog["walkers"],
            catalog["available_maps"],
            catalog["weather_presets"],
        )
        .where(await in_project_mode(session, actor.project_id))
        .order_by(CarlaCatalogSnapshot.created_at.desc(), CarlaCatalogSnapshot.id.desc())
    )
    if snapshot_id is not None:
        statement = statement.where(CarlaCatalogSnapshot.id == snapshot_id)
    rows = (await session.execute(statement)).all()
    options = build_options([
        {
            "id": snapshot.id,
            "source": snapshot.source.value,
            "is_default": snapshot.project_id is None,
            "map_name": snapshot.map_name,
            "carla_version": snapshot.carla_version,
            "vehicles": vehicles,
            "walkers": walkers,
            "available_maps": available_maps,
            "weather_presets": weather_presets,
        }
        for snapshot, vehicles, walkers, available_maps, weather_presets in rows
    ])
    return MetadataOptionsResponse(snapshots=[CatalogSnapshotResponse.from_model(row[0]) for row in rows], **options)


@router.get("/snapshots/{snapshot_id}", response_model=CatalogSnapshotResponse)
async def read_snapshot(
    snapshot_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> CatalogSnapshotResponse:
    return CatalogSnapshotResponse.from_model(await get_snapshot(session, actor.project_id, snapshot_id))


@router.get("/snapshots/{snapshot_id}/lanes")
async def snapshot_lanes(
    snapshot_id: int,
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Đường tâm lane của map trong snapshot để vẽ (Run Replay): các waypoint loại driving được nối theo
    (road, section, lane) theo thứ tự `s`. Dùng tọa độ CARLA; chỉ gửi x, y."""
    snapshot = await get_snapshot(session, actor.project_id, snapshot_id)
    document = await with_waypoints(session, {}, snapshot.map_data_id) if snapshot.map_data_id is not None else (
        await get_snapshot(session, actor.project_id, snapshot_id, with_catalog=True)
    ).catalog
    lanes: dict[tuple, dict] = {}
    for point in document.get("waypoints") or []:
        if point.get("lane_type", "Driving") not in DRAWN_LANE_TYPES:
            continue
        key = (point.get("road_id"), point.get("section_id", 0), point.get("lane_id"))
        lane = lanes.setdefault(key, {"road_id": key[0], "lane_id": key[2], "junction": bool(point.get("is_junction")),
                                      "width": point.get("lane_width", 3.5), "type": point.get("lane_type", "Driving"), "points": []})
        lane["points"].append((point.get("s", 0.0), round(point["x"], 2), round(point["y"], 2)))
    xs = [x for lane in lanes.values() for _, x, _ in lane["points"]]
    ys = [y for lane in lanes.values() for _, _, y in lane["points"]]
    for lane in lanes.values():
        lane["points"] = [[x, y] for _, x, y in sorted(lane["points"])]
    return {
        "snapshot_id": snapshot.id,
        "map_name": snapshot.map_name,
        "bounds": {"min_x": min(xs), "min_y": min(ys), "max_x": max(xs), "max_y": max(ys)} if xs else None,
        "lanes": list(lanes.values()),
    }


DRAWN_LANE_TYPES = {"Driving", "Bidirectional", "Parking", "Shoulder", "Sidewalk", "Biking"}


@router.post("/snapshots/import", response_model=CatalogImportResponse, status_code=status.HTTP_201_CREATED)
async def import_snapshot(
    body: CatalogImportRequest,
    actor: Principal = Depends(require("catalog:import")),
    session: AsyncSession = Depends(get_session),
) -> CatalogImportResponse:
    """Upload dữ liệu CARLA của người dùng dạng JSON catalog.v1, thay thế thủ công cho catalog.sync của Worker."""
    snapshot, created = await ingest_snapshot(
        session,
        parse_catalog(body.catalog),
        source=CatalogSource.IMPORT,
        project_id=actor.project_id,
        actor_user_id=actor.id,
        label=body.label,
    )
    await session.commit()
    return CatalogImportResponse(snapshot=CatalogSnapshotResponse.from_model(snapshot), created=created)


@router.post("/snapshots/upload", response_model=CatalogImportResponse, status_code=status.HTTP_201_CREATED)
async def upload_snapshot(
    file: UploadFile = File(...),
    label: str | None = Form(default=None, max_length=200),
    actor: Principal = Depends(require("catalog:import")),
    session: AsyncSession = Depends(get_session),
) -> CatalogImportResponse:
    """Import thân thiện với người dùng: thư mục export CARLA đã nén zip, file catalog.v1 .json hoặc worker context .json."""
    limit = get_settings().max_catalog_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ValidationFailed(f"File exceeds {limit // (1024 * 1024)} MB")
    snapshot, created = await ingest_snapshot(
        session,
        from_upload(file.filename or "upload", content),
        source=CatalogSource.IMPORT,
        project_id=actor.project_id,
        actor_user_id=actor.id,
        label=label or None,
    )
    await session.commit()
    return CatalogImportResponse(snapshot=CatalogSnapshotResponse.from_model(snapshot), created=created)
