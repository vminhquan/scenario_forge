"""Start up page: which runtime the project uses — the shared CARLA machine or the user's own (docs/07-bridge-va-chay-kich-ban.md)."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.dependencies import Principal, ensure_not_guest, require
from app.modules.runtime.service import announce_switch, shared_status, switch_mode, switch_preview
from app.shared.domain.errors import NotFound
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import Project, RuntimeMode

router = APIRouter(prefix="/runtime", tags=["runtime"])


class RuntimeSwitch(BaseModel):
    mode: Literal["SHARED", "OWN"]


async def _project(session: AsyncSession, project_id: int, *, locked: bool = False) -> Project:
    project = await session.get(Project, project_id, with_for_update=locked)
    if project is None or project.deleted_at is not None:
        raise NotFound("Project not found")
    return project


@router.get("")
async def read_runtime(actor: Principal = Depends(require("testcase:read")), session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    project = await _project(session, actor.project_id)
    return {"mode": project.runtime_mode, "shared": await shared_status(session)}


@router.get("/switch-preview")
async def preview_switch(
    mode: Literal["SHARED", "OWN"],
    actor: Principal = Depends(require("testcase:read")),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """What switching would stop: unfinished runs of the current mode, and the paired Bridge when leaving OWN."""
    return await switch_preview(session, await _project(session, actor.project_id), RuntimeMode(mode))


@router.put("")
async def put_runtime(
    body: RuntimeSwitch,
    actor: Principal = Depends(require("suite:run")),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    if body.mode == "OWN":
        # Guests run on the shared CARLA machine only.
        ensure_not_guest(actor)
    project = await _project(session, actor.project_id, locked=True)
    result = await switch_mode(session, project, RuntimeMode(body.mode), actor.id)
    await session.commit()
    await announce_switch(session, project.id, result)
    return {
        "mode": result.mode,
        "shared": await shared_status(session),
        "cancelled_runs": [run_id for run_id, _ in result.cancelled],
    }
