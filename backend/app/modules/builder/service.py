"""Test Case Builder sessions: one description + picked maps -> the pairwise test cases, each saved as PENDING.

agent runs the whole session (POST /v1/builder/run): its planner LLM checks the description (it must name the actor
and the situation), code makes the pairwise cases over what the description leaves open (target_count is set from
its plan event), and every family of cases is composed once and tuned for the others. The Backend only stores what the event stream reports: each case_done becomes a test case through the same
save_generation_as_case as a single generation, so provenance, XOSC upload and audit stay identical. Nothing here
picks a map, a weather or an actor for a case: the planner decides from the description and the ticked values.
The run happens in the background; the session row tracks progress and errors.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

try:
    from datetime import UTC
except ImportError:  # Python 3.10
    UTC = timezone.utc
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.bridge.service import project_bridge_uid
from app.modules.builder.schemas import BuilderMapOptions, BuilderSessionCreate
from app.modules.generation.agent_client import AgentPort, selected_snapshot
from app.modules.generation.mapping import suggested_metadata
from app.modules.generation.router import get_generation, log_call, require_car_ego, save_generation_as_case, snapshot_for_map
from app.modules.generation.schemas import GenerationAccept
from app.modules.identity.dependencies import Principal
from app.modules.llm.service import resolve as resolve_llm
from app.shared.domain.errors import DomainError, NotFound
from app.shared.domain.text import normalize
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import SessionFactory
from app.shared.infrastructure.models import AgentCall, BuilderSession, BuilderSessionStatus, TestCase

log = logging.getLogger("scenario_forge.builder")

TITLE_MAX_WORDS = 12  # Vietnamese words are syllables
# Difficulty levels in order (DangerLevel values); a session without any asks agent for its default.
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
# When agent gave no difficulty level (older agent): every kept case collides with the no-brain ego.
BUILDER_DANGER_LEVEL = "CRITICAL"  # shown as "Vượt người lái"

# Background runs kept referenced so they are not garbage-collected mid-flight.
_running: set[asyncio.Task[None]] = set()


def fallback_title(description: str) -> str:
    """First clause of the description, a few words long: the title until run_session sets the AUTO title."""
    clause = re.split(r"[.\n;:,!?]", description.strip(), maxsplit=1)[0].strip() or description.strip()
    title = " ".join(clause.split()[:TITLE_MAX_WORDS])
    return (title[:1].upper() + title[1:])[:80] or "Kịch bản mới"


def session_search_text(builder_id: int, title: str, prompt: str, maps: list[dict[str, Any]], tag_names: list[str]) -> str:
    """What the session list search matches: code, title, description, generated maps and tags, without diacritics."""
    map_codes = [str(item.get("map_code", "")) for item in maps]
    return normalize(" ".join([f"#{builder_id}", title, prompt, *map_codes, *tag_names]))


def index_session(builder: BuilderSession) -> None:
    builder.search_text = session_search_text(
        builder.id, builder.title, builder.prompt, builder.generated_maps, builder.tag_names
    )


async def freeze_generated_maps(session: AsyncSession, builder: BuilderSession) -> None:
    """Record which maps the saved cases ended up on; the list shows and filters on this once generation ends."""
    count = func.count()
    rows = await session.execute(
        select(TestCase.map_code, count)
        .where(TestCase.builder_session_id == builder.id)
        .group_by(TestCase.map_code)
        .order_by(count.desc(), TestCase.map_code)
    )
    builder.generated_maps = [{"map_code": code, "count": int(total)} for code, total in rows]
    index_session(builder)


def case_title(builder: BuilderSession, no: int, map_code: str, planned: str | None = None) -> str:
    """The session title, or the planner's title of this case, numbered (and the map when several were picked)."""
    suffix = f" (#{no})" + (f" · {map_code}" if len(builder.maps) > 1 else "")
    base = (planned or "").strip() or builder.title
    return f"{base[: 300 - len(suffix)]}{suffix}"


async def check_ego_vehicles(session: AsyncSession, project_id: int, maps: list[BuilderMapOptions]) -> None:
    """Check every picked ego up front, against the CARLA data each case will use: otherwise a bad pick would
    fail every case in the background instead of here."""
    for item in maps:
        snapshot = await snapshot_for_map(session, project_id, item.catalog_snapshot_id, item.map_code)
        for code in item.ego_vehicle_codes:
            require_car_ego(snapshot, code)


async def create_session(session: AsyncSession, actor: Principal, body: BuilderSessionCreate) -> BuilderSession:
    await check_ego_vehicles(session, actor.project_id, body.maps)
    typed = (body.title or "").strip()
    builder = BuilderSession(
        project_id=actor.project_id,
        created_by=actor.id,
        title=typed or fallback_title(body.description),
        title_source="USER" if typed else "AUTO",
        prompt=body.description.strip(),
        catalog_source=body.catalog_source,
        maps=[item.model_dump(mode="json") for item in body.maps],
        tag_names=[tag.strip() for tag in body.tag_names if tag.strip()],
        target_count=0,  # agent's plan event says how many
        status=BuilderSessionStatus.GENERATING,
        generated_maps=[],
    )
    session.add(builder)
    await session.flush()
    index_session(builder)
    await record_audit(
        session,
        project_id=actor.project_id,
        actor_user_id=actor.id,
        action="BUILDER_SESSION_CREATED",
        entity_type="BUILDER_SESSION",
        entity_id=builder.id,
        after_data={"maps": [item.map_code for item in body.maps], "difficulty_levels": body.difficulty_levels},
    )
    await session.commit()
    return builder


def start_run(builder_id: int, actor: Principal, agent: AgentPort) -> None:
    task = asyncio.create_task(run_session(builder_id, actor, agent))
    _running.add(task)
    task.add_done_callback(_running.discard)


async def run_session(builder_id: int, actor: Principal, agent: AgentPort) -> None:
    try:
        async with SessionFactory() as session:
            builder = await session.get(BuilderSession, builder_id)
            if builder is None:
                return
            if builder.title_source == "AUTO":
                # AUTO title: AgentPort.title (HttpAgentClient: the description's first line, no LLM call);
                # the fallback title stays when it fails.
                try:
                    reply = await agent.title(description=builder.prompt)
                    if str(reply.get("title") or "").strip():
                        builder.title = str(reply["title"]).strip()[:300]
                        index_session(builder)
                        await session.commit()
                except DomainError as exc:
                    log.warning("Session title fell back to the description: %s", exc.message)
            maps = [BuilderMapOptions(**item) for item in builder.maps]
            snapshots = [await snapshot_for_map(session, actor.project_id, item.catalog_snapshot_id, item.map_code) for item in maps]
            llm, llm_source = await resolve_llm(session, actor.id)
            payload = run_payload(builder, maps, snapshots, actor, await project_bridge_uid(session, actor.project_id), llm)
            await session.refresh(builder)
            # Release the read transaction while the Agent works (minutes for a whole session).
            await session.commit()
        snapshot_ids = {item.map_name: item.id for item in snapshots}
        async for event in agent.builder_run(payload):
            await on_event(builder_id, builder, actor, event, snapshot_ids, llm_source)
    except DomainError as exc:
        await record_error(builder_id, {"variant_no": 0, "map_code": "", "code": str(exc.code or "GENERATION_FAILED"),
                                        "message": exc.message[:2000]})
    except Exception:  # noqa: BLE001 - the session must never stay GENERATING forever
        log.exception("Builder session %s crashed", builder_id)
    finally:
        await finish_session(builder_id)


def run_payload(builder: BuilderSession, maps: list[BuilderMapOptions], snapshots: list, actor: Principal,
                bridge_uid: str | None, llm: dict[str, str] | None) -> dict[str, Any]:
    """agent's BuilderRunRequest: the description, every picked map's CARLA data and what the user ticked on it."""
    return {
        "session_id": f"builder-{builder.id}", "prompt": builder.prompt, "seed": builder.id, "max_proposal_attempts": 5,
        "difficulty_levels": [level for level in LEVELS if any(level in item.danger_levels for item in maps)],
        "selected_snapshots": [selected_snapshot(item.id, item.map_name, item.content_hash, item.catalog) for item in snapshots],
        "ego_blueprint_id": next((code for item in maps for code in item.ego_vehicle_codes), None),
        "form": {item.map_code: {"actor_types": item.adversary_types, "environment_codes": item.environment_codes}
                 for item in maps if item.adversary_types or item.environment_codes},
        # agent's save node stores each XOSC through /internal/agent/scenario-generations for this user.
        "save_to": {"project_id": actor.project_id, "user_id": actor.id, "prompt": builder.prompt, "request_hash": None},
        "validator_bridge_uid": bridge_uid, "llm": llm,
    }


async def on_event(builder_id: int, builder: BuilderSession, actor: Principal, event: dict[str, Any],
                   snapshot_ids: dict[str, int], llm_source: str) -> None:
    kind = event.get("event")
    if kind in ("plan", "rejected", "failed"):
        async with SessionFactory() as session:
            status = {"plan": "COMPLETED", "rejected": "REJECTED", "failed": "FAILED"}[kind]
            await log_call(session, actor, kind="PLAN", status=status, error_code=event.get("code"), usage=event.get("usage"),
                           generation_mode="agent_planner", llm_source=llm_source)
            if kind == "plan":
                count = len(event.get("cases") or [])
                await session.execute(update(BuilderSession).where(BuilderSession.id == builder_id).values(target_count=count))
                await session.commit()
        if kind == "plan":
            log.info("Builder session %s planned %d cases", builder_id, count)
            return
        questions = " ".join(event.get("questions") or [])
        await record_error(builder_id, {"variant_no": 0, "map_code": "", "code": str(event.get("code") or "PLAN_FAILED"),
                                        "message": f"{event.get('message', '')} {questions}".strip()[:2000]})
    elif kind == "case_done":
        await save_case(builder_id, builder, actor, event, snapshot_ids, llm_source)
    elif kind == "case_failed":
        async with SessionFactory() as session:
            await log_call(session, actor, kind="GENERATE", status="REJECTED", error_code=event.get("code"), usage=event.get("usage"),
                           catalog_snapshot_id=snapshot_ids.get(event.get("map_name")), from_form=True, llm_source=llm_source)
        await record_error(builder_id, {"variant_no": int(event.get("case_no") or 0), "map_code": str(event.get("map_name") or ""),
                                        "code": str(event.get("code") or "GENERATION_FAILED"),
                                        "message": str(event.get("message") or "")[:2000]})


async def save_case(builder_id: int, builder: BuilderSession, actor: Principal, event: dict[str, Any],
                    snapshot_ids: dict[str, int], llm_source: str) -> None:
    """A case agent composed and stored: saved straight into PENDING (reviewers approve or reject, no draft step)."""
    no, map_code = int(event["case_no"]), str(event["map_name"])
    async with SessionFactory() as session:
        try:
            generation_id = event.get("generation_id")
            if generation_id is None:
                raise DomainError("agent did not store the scenario")
            generation = await get_generation(session, actor.project_id, int(generation_id))
            if generation.created_by != actor.id or generation.catalog_snapshot_id != snapshot_ids.get(map_code):
                raise DomainError("agent stored the scenario for another user or CARLA snapshot")
            suggested = suggested_metadata(generation.result)
            await save_generation_as_case(
                generation.id,
                GenerationAccept(
                    title=case_title(builder, no, map_code, event.get("title")),
                    description=builder.prompt,
                    map_code=map_code,
                    ego_vehicle_code=suggested["ego_vehicle_code"],
                    adversary_type=suggested["adversary_type"],
                    environment_code=suggested["environment_code"],
                    # agent's LLM rates how hard each kept case is to avoid (from its measurements).
                    danger_level=(generation.result.get("danger") or {}).get("level") or BUILDER_DANGER_LEVEL,
                    tag_names=builder.tag_names or suggested["tag_names"],
                ),
                actor, session,
                builder_session_id=builder_id,
                builder_variant_no=no,
            )
            usage = event.get("usage") or {}
            session.add(AgentCall(
                project_id=actor.project_id, user_id=actor.id, kind="GENERATE", status="COMPLETED", generation_id=generation.id,
                generation_mode=generation.generation_mode, catalog_snapshot_id=generation.catalog_snapshot_id, from_form=True,
                llm_source=llm_source, input_tokens=int(usage.get("input_tokens", 0)),
                output_tokens=int(usage.get("output_tokens", 0)),
            ))
            await record_audit(
                session, project_id=actor.project_id, actor_user_id=actor.id, action="SCENARIO_GENERATED",
                entity_type="SCENARIO_GENERATION", entity_id=generation.id,
                after_data={"catalog_snapshot_id": generation.catalog_snapshot_id, "map_name": map_code,
                            "generation_mode": generation.generation_mode, "xosc_sha256": generation.xosc_sha256},
            )
            await session.execute(
                update(BuilderSession)
                .where(BuilderSession.id == builder_id)
                .values(succeeded_count=BuilderSession.succeeded_count + 1)
            )
            await session.commit()
        except Exception as exc:  # noqa: BLE001 - one case that cannot be saved must not stop the others
            await session.rollback()
            if not isinstance(exc, DomainError):
                log.exception("Builder session %s case %s could not be saved", builder_id, no)
            await record_error(builder_id, {
                "variant_no": no, "map_code": map_code, "code": str(getattr(exc, "code", None) or "SAVE_FAILED"),
                "message": exc.message if isinstance(exc, DomainError) else type(exc).__name__,
            })


async def record_error(builder_id: int, error: dict[str, Any]) -> None:
    async with SessionFactory() as session:
        # Row lock: parallel variants append to the same JSON list.
        builder = await session.scalar(select(BuilderSession).where(BuilderSession.id == builder_id).with_for_update())
        if builder is None:
            return
        builder.errors = [*builder.errors, error]
        builder.failed_count += 1
        await session.commit()


async def finish_session(builder_id: int) -> None:
    async with SessionFactory() as session:
        builder = await session.scalar(select(BuilderSession).where(BuilderSession.id == builder_id).with_for_update())
        if builder is None:
            return
        if builder.succeeded_count == 0:
            builder.status = BuilderSessionStatus.FAILED
        elif builder.succeeded_count < builder.target_count:
            builder.status = BuilderSessionStatus.PARTIAL
        else:
            builder.status = BuilderSessionStatus.COMPLETED
        builder.finished_at = datetime.now(UTC)
        await freeze_generated_maps(session, builder)
        await session.commit()


async def fail_interrupted_sessions() -> None:
    """Runs live in the API process; after a restart, sessions still GENERATING can never finish."""
    async with SessionFactory() as session:
        interrupted = (await session.scalars(
            select(BuilderSession).where(BuilderSession.status == BuilderSessionStatus.GENERATING).with_for_update()
        )).all()
        for builder in interrupted:
            builder.status = BuilderSessionStatus.FAILED
            builder.finished_at = datetime.now(UTC)
            # Variants saved before the restart still count as generated.
            await freeze_generated_maps(session, builder)
        await session.commit()


async def get_session_row(session: AsyncSession, project_id: int, builder_id: int) -> BuilderSession:
    builder = await session.scalar(
        select(BuilderSession).where(BuilderSession.id == builder_id, BuilderSession.project_id == project_id)
    )
    if builder is None:
        raise NotFound("Builder session not found")
    return builder


async def session_cases(session: AsyncSession, project_id: int, builder_id: int) -> list[TestCase]:
    return list((await session.scalars(
        select(TestCase)
        .where(TestCase.project_id == project_id, TestCase.builder_session_id == builder_id)
        .order_by(TestCase.builder_variant_no, TestCase.id)
    )).all())
