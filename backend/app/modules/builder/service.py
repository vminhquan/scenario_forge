"""Session của Test Case Builder: một mô tả + các map đã chọn -> các test case pairwise, mỗi case lưu ở PENDING.

agent chạy cả session (POST /v1/builder/run): planner LLM của nó kiểm tra mô tả (phải nêu actor và tình huống),
code tạo các case pairwise trên những gì mô tả để ngỏ (target_count lấy từ sự kiện plan), và mỗi họ case được
soạn một lần rồi tinh chỉnh cho các case còn lại. Backend chỉ lưu những gì luồng sự kiện báo về: mỗi case_done
thành một test case qua cùng save_generation_as_case như một lần sinh đơn lẻ, nên provenance, upload XOSC và audit
giống hệt. Ở đây không chọn map, thời tiết hay actor cho case nào: planner quyết định từ mô tả và các giá trị đã tick.
Việc chạy diễn ra ở nền; dòng session theo dõi tiến độ và lỗi.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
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

TITLE_MAX_WORDS = 12  # từ tiếng Việt tính theo âm tiết
# Các mức độ khó theo thứ tự (giá trị DangerLevel); session không có mức nào thì nhờ agent dùng mặc định.
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
# Khi agent không trả mức độ khó (agent cũ): mọi case được giữ đều va chạm với ego không phản ứng.
BUILDER_DANGER_LEVEL = "CRITICAL"  # hiển thị là "Vượt người lái"

# Giữ tham chiếu tới các lần chạy nền để chúng không bị garbage-collect giữa chừng.
_running: set[asyncio.Task[None]] = set()


def fallback_title(description: str) -> str:
    """Vế đầu của mô tả, dài vài từ: dùng làm title cho đến khi run_session đặt title AUTO."""
    clause = re.split(r"[.\n;:,!?]", description.strip(), maxsplit=1)[0].strip() or description.strip()
    title = " ".join(clause.split()[:TITLE_MAX_WORDS])
    return (title[:1].upper() + title[1:])[:80] or "Kịch bản mới"


def session_search_text(builder_id: int, title: str, prompt: str, maps: list[dict[str, Any]], tag_names: list[str]) -> str:
    """Nội dung mà tìm kiếm danh sách session so khớp: mã, title, mô tả, map đã sinh và tag, không dấu."""
    map_codes = [str(item.get("map_code", "")) for item in maps]
    return normalize(" ".join([f"#{builder_id}", title, prompt, *map_codes, *tag_names]))


def index_session(builder: BuilderSession) -> None:
    builder.search_text = session_search_text(
        builder.id, builder.title, builder.prompt, builder.generated_maps, builder.tag_names
    )


async def freeze_generated_maps(session: AsyncSession, builder: BuilderSession) -> None:
    """Ghi lại các map mà case đã lưu rơi vào; danh sách hiển thị và lọc theo dữ liệu này khi sinh xong."""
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
    """Title của session, hoặc title planner đặt cho case này, kèm số thứ tự (và map khi chọn nhiều map)."""
    suffix = f" (#{no})" + (f" · {map_code}" if len(builder.maps) > 1 else "")
    base = (planned or "").strip() or builder.title
    return f"{base[: 300 - len(suffix)]}{suffix}"


async def check_ego_vehicles(session: AsyncSession, project_id: int, maps: list[BuilderMapOptions]) -> None:
    """Kiểm tra trước mọi ego đã chọn với dữ liệu CARLA mà từng case sẽ dùng: nếu không, một lựa chọn sai sẽ
    làm hỏng mọi case ở nền thay vì báo lỗi tại đây."""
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
        target_count=0,  # sự kiện plan của agent cho biết số lượng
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
                # Title AUTO: AgentPort.title (HttpAgentClient: dòng đầu của mô tả, không gọi LLM);
                # nếu lỗi thì giữ title dự phòng.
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
            # Nhả transaction đọc trong lúc Agent làm việc (vài phút cho cả session).
            await session.commit()
        snapshot_ids = {item.map_name: item.id for item in snapshots}
        async for event in agent.builder_run(payload):
            await on_event(builder_id, builder, actor, event, snapshot_ids, llm_source)
    except DomainError as exc:
        await record_error(builder_id, {"variant_no": 0, "map_code": "", "code": str(exc.code or "GENERATION_FAILED"),
                                        "message": exc.message[:2000]})
    except Exception:  # noqa: BLE001 - session không bao giờ được kẹt ở GENERATING mãi
        log.exception("Builder session %s crashed", builder_id)
    finally:
        await finish_session(builder_id)


def run_payload(builder: BuilderSession, maps: list[BuilderMapOptions], snapshots: list, actor: Principal,
                bridge_uid: str | None, llm: dict[str, str] | None) -> dict[str, Any]:
    """BuilderRunRequest của agent: mô tả, dữ liệu CARLA của mọi map đã chọn và những gì người dùng tick trên đó."""
    return {
        "session_id": f"builder-{builder.id}", "prompt": builder.prompt, "seed": builder.id, "max_proposal_attempts": 5,
        "difficulty_levels": [level for level in LEVELS if any(level in item.danger_levels for item in maps)],
        "selected_snapshots": [selected_snapshot(item.id, item.map_name, item.content_hash, item.catalog) for item in snapshots],
        "ego_blueprint_id": next((code for item in maps for code in item.ego_vehicle_codes), None),
        "form": {item.map_code: {"actor_types": item.adversary_types, "environment_codes": item.environment_codes}
                 for item in maps if item.adversary_types or item.environment_codes},
        # Node save của agent lưu từng XOSC qua /internal/agent/scenario-generations cho người dùng này.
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
    """Một case agent đã soạn và lưu: lưu thẳng vào PENDING (reviewer duyệt hoặc từ chối, không có bước nháp)."""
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
                    # Mức khó tránh của từng case được giữ: mức agent đo từ t_avail.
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
        except Exception as exc:  # noqa: BLE001 - một case không lưu được không được chặn các case khác
            await session.rollback()
            if not isinstance(exc, DomainError):
                log.exception("Builder session %s case %s could not be saved", builder_id, no)
            await record_error(builder_id, {
                "variant_no": no, "map_code": map_code, "code": str(getattr(exc, "code", None) or "SAVE_FAILED"),
                "message": exc.message if isinstance(exc, DomainError) else type(exc).__name__,
            })


async def record_error(builder_id: int, error: dict[str, Any]) -> None:
    async with SessionFactory() as session:
        # Khóa dòng: các variant chạy song song cùng nối vào một danh sách JSON.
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
    """Các lần chạy nằm trong process API; sau khi khởi động lại, session còn GENERATING không bao giờ xong được."""
    async with SessionFactory() as session:
        interrupted = (await session.scalars(
            select(BuilderSession).where(BuilderSession.status == BuilderSessionStatus.GENERATING).with_for_update()
        )).all()
        for builder in interrupted:
            builder.status = BuilderSessionStatus.FAILED
            builder.finished_at = datetime.now(UTC)
            # Các variant đã lưu trước khi khởi động lại vẫn được tính là đã sinh.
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
