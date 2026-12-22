"""Các điểm vào phía HTTP: planner trước, rồi graph soạn scenario chạy một lần cho mỗi family case.

- generate: một case. Nếu request không có case_plan, planner tạo nó trước (và có thể từ chối prompt).
- run_builder: một phiên Test Case Builder. Planner tạo các case pairwise một lần. Mỗi family (map, behaviour,
  loại actor) được LLM soạn tại anchor case của nó; các case còn lại được tinh chỉnh từ cấu trúc đó bằng
  mô phỏng, không cần LLM. Mỗi case được báo thành một event ngay khi kết thúc.
"""

from __future__ import annotations

import logging
import queue
import secrets
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from typing import Any

from app.bridges import CarlaCheck
from app.contracts import BuilderRunRequest, GenerationRequest, GenerationResponse, GraphState, MapFailure
from app.graph import ChatLLM, run_graph, run_variant, save_scenario
from app.llm.client import SERVICE_CODES
from app.llm.planner import PlanResult, plan_cases
from app.llm.tools import CatalogApi
from app.logs import log
from app.scenario.coverage import speed_range
from app.scenario.lanes import lane_graph
from app.scenario.plan import CasePlan

# Số case xử lý cùng lúc trong một phiên Builder (mỗi case gồm các lượt LLM, các lần mô phỏng và một lần chạy CARLA).
MAX_PARALLEL_CASES = 3
# Số case của một family mà LLM được soạn khi anchor thất bại (case kế tiếp trở thành anchor).
MAX_ANCHORS = 2
# Các lỗi anchor mà anchor khác cũng sẽ gặp: các case còn lại của family thất bại theo.
STOP_CODES = {"CARLA_VALIDATION_UNAVAILABLE", *SERVICE_CODES}
# Trong lúc soạn case, stream của Builder báo còn sống ít nhất với chu kỳ này (s).
HEARTBEAT_S = 15.0


def _graphs(snapshots) -> dict[str, Any]:
    return {item.ref.map_name: lane_graph(item.ref.content_hash, item.catalog) for item in snapshots}


def _rejection_message(plan: PlanResult) -> tuple[str, str]:
    rejection = plan.rejection
    missing = {"actor": "tác nhân", "situation": "tình huống"}
    if rejection.missing:
        return "PROMPT_INCOMPLETE", f"Mô tả thiếu {' và '.join(missing[item] for item in rejection.missing)}: {rejection.reason}"
    return "UNSUPPORTED_REQUIREMENT", f'"{(rejection.unsupported or "").strip()}": {rejection.reason}'


def _single_form(request: GenerationRequest) -> dict[str, dict]:
    """Các trường đã chốt của một lần sinh đơn lẻ, theo từ vựng của form Builder."""
    codes = [request.weather_preset] if request.weather_preset else []
    conditions = {"rain": "rain", "sunny": "clear", "fog": "fog"}
    codes += [conditions[item] for item in request.weather_conditions if item in conditions]
    codes += [{"night": "night", "sunset": "dusk"}[request.lighting]] if request.lighting in ("night", "sunset") else []
    form = {"actor_types": [request.actor_type] if request.actor_type else [], "environment_codes": codes}
    return {item.ref.map_name: form for item in request.selected_snapshots}


def generate(request: GenerationRequest, llm: ChatLLM, catalog_api: CatalogApi,
             carla: CarlaCheck | None = None) -> GenerationResponse:
    seed = request.seed if request.seed is not None else secrets.randbits(32)
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    if request.case_plan is None:
        plan = plan_cases(llm, session=request.session_id, prompt=request.prompt, snapshots=request.selected_snapshots,
                          graphs=_graphs(request.selected_snapshots), form=_single_form(request),
                          levels=[request.difficulty] if request.difficulty else None, seed=seed)
        usage = dict(plan.usage)
        refs = [item.ref for item in request.selected_snapshots]
        if plan.rejection is not None:
            code, message = _rejection_message(plan)
            return GenerationResponse(session_id=request.session_id, status="needs_clarification", target_count=1, seed=seed,
                                      model_name=llm.model_name, usage=usage,
                                      map_failures=[MapFailure(snapshot=ref, code=code, message=message) for ref in refs],
                                      clarification_questions=plan.rejection.questions or [message])
        if plan.failure is not None:
            return GenerationResponse(session_id=request.session_id, status="failed", target_count=1, seed=seed,
                                      model_name=llm.model_name, usage=usage,
                                      map_failures=[MapFailure(snapshot=ref, code=plan.failure[0], message=plan.failure[1])
                                                    for ref in refs])
        case = plan.cases[0]
        request = request.model_copy(update={"case_plan": case, "difficulty": case.difficulty})
    state = run_graph(_on_its_map(request), llm, seed, catalog_api, carla)
    return _response(request, state, seed, llm.model_name, usage)


def _response(request: GenerationRequest, state: GraphState, seed: int, model_name: str,
              usage: dict[str, int] | None = None) -> GenerationResponse:
    usage = usage or {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    total = {key: usage.get(key, 0) + state["usage"].get(key, 0) for key in usage}
    scenario = state.get("scenario")
    return GenerationResponse(
        session_id=request.session_id, status=state["status"], target_count=request.target_count, seed=seed,
        model_name=model_name, usage=total, scenarios=[scenario] if scenario is not None else [],
        map_failures=state["map_failures"],
    )


def _on_its_map(request: GenerationRequest) -> GenerationRequest:
    """Request được thu hẹp về map mà plan của nó được viết cho."""
    chosen = [item for item in request.selected_snapshots if item.ref.map_name == request.case_plan.map_name]
    return request.model_copy(update={"selected_snapshots": chosen or request.selected_snapshots})


def _case_request(body: BuilderRunRequest, case: CasePlan, seed: int, *, save: bool = True) -> GenerationRequest:
    return GenerationRequest(
        session_id=f"{body.session_id}-{case.case_no}", prompt=body.prompt,
        selected_snapshots=[item for item in body.selected_snapshots if item.ref.map_name == case.map_name],
        seed=seed + case.case_no, max_proposal_attempts=body.max_proposal_attempts, ego_blueprint_id=body.ego_blueprint_id,
        save_to=body.save_to if save else None, validator_bridge_uid=body.validator_bridge_uid, llm=body.llm,
        case_plan=case, difficulty=case.difficulty,
    )


def at_start(case: CasePlan, request: GenerationRequest, road_id: int, s: float) -> CasePlan:
    """Case với speed band được đọc tại điểm xuất phát của ego (giới hạn tốc độ OpenDRIVE ở đó)."""
    if case.speed_band in (None, "stated"):
        return case
    catalog = request.selected_snapshots[0].catalog
    low, high = speed_range(case.speed_band, catalog.speed_limit_kmh(road_id, s))
    return case.model_copy(update={"ego_speed_range_kmh": (low, high), "ego_speed_kmh": round((low + high) / 2, 1)})


def run_builder(body: BuilderRunRequest, new_llm: Callable[[], ChatLLM], catalog_api: CatalogApi,
                carla: CarlaCheck | None = None) -> Iterator[dict[str, Any]]:
    """Các event của một phiên Builder: plan | rejected | failed, rồi case_done / case_failed cho từng case, rồi done."""
    seed = body.seed if body.seed is not None else secrets.randbits(32)
    planner_llm = new_llm()
    plan = plan_cases(planner_llm, session=body.session_id, prompt=body.prompt, snapshots=body.selected_snapshots,
                      graphs=_graphs(body.selected_snapshots),
                      form={name: choices.model_dump() for name, choices in body.form.items()},
                      levels=list(body.difficulty_levels) or None, seed=seed)
    if plan.rejection is not None:
        code, message = _rejection_message(plan)
        yield {"event": "rejected", "code": code, "message": message, "missing": plan.rejection.missing,
               "questions": plan.rejection.questions, "usage": plan.usage, "model_name": planner_llm.model_name}
        return
    if plan.failure is not None:
        yield {"event": "failed", "code": plan.failure[0], "message": plan.failure[1], "usage": plan.usage,
               "model_name": planner_llm.model_name}
        return
    yield {"event": "plan", "cases": [case.model_dump(mode="json") for case in plan.cases],
           "from_prompt": plan.from_prompt, "usage": plan.usage, "model_name": planner_llm.model_name}

    events: queue.Queue[dict[str, Any]] = queue.Queue()
    pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL_CASES)
    pending, lock = [1], threading.Lock()  # 1: các family vẫn đang được submit

    def finished() -> None:
        with lock:
            pending[0] -= 1
            if pending[0] == 0:
                events.put({"event": "done"})

    def submit(work: Callable[..., None], *args: Any) -> None:
        with lock:
            pending[0] += 1

        def run() -> None:
            try:
                work(*args)
            finally:
                finished()
        pool.submit(run)

    def report(case: CasePlan, state: GraphState | None, usage: dict[str, int], model_name: str | None,
               error: tuple[str, str] = ("GENERATION_FAILED", "Không tạo được kịch bản hợp lệ.")) -> None:
        scenario = state.get("scenario") if state else None
        if scenario is not None and state.get("status") == "completed":
            events.put({"event": "case_done", "case_no": case.case_no, "map_name": case.map_name, "title": case.title,
                        "generation_id": scenario.generation_id, "snapshot_id": scenario.snapshot.snapshot_id,
                        "usage": usage, "model_name": model_name,
                        "scenario": scenario.model_dump(mode="json") if scenario.generation_id is None else None})
            return
        failure = state["map_failures"][0] if state and state["map_failures"] else None
        code, message = (failure.code, failure.message) if failure else error
        events.put({"event": "case_failed", "case_no": case.case_no, "map_name": case.map_name, "code": code,
                    "message": message, "usage": usage})

    def variant(case: CasePlan, prototype) -> None:
        request = _case_request(body, case, seed)
        start = prototype.ego.start
        request = request.model_copy(update={"case_plan": at_start(case, request, start.road_id, start.s)})
        try:
            state = run_variant(request, prototype, planner_llm.model_name, catalog_api, carla)
        except Exception as exc:  # noqa: BLE001 - một case lỗi không được làm dừng các case khác
            log(body.session_id, "case %d lỗi: %s", case.case_no, exc, level=logging.ERROR)
            report(case, None, {}, None)
            return
        report(case, state, state["usage"], planner_llm.model_name)

    def family(cases: list[CasePlan]) -> None:
        """LLM soạn anchor; các case còn lại của family được tinh chỉnh từ cấu trúc của anchor."""
        why = ("FAMILY_UNBUILDABLE", "LLM không dựng được họ case này ở các ô neo đã thử.")
        for index, anchor in enumerate(cases[:MAX_ANCHORS]):
            llm = new_llm()
            request = _case_request(body, anchor, seed, save=False)
            try:
                state = run_graph(request, llm, request.seed, catalog_api, carla)
            except Exception as exc:  # noqa: BLE001 - một case lỗi không được làm dừng các case khác
                log(body.session_id, "case %d lỗi: %s", anchor.case_no, exc, level=logging.ERROR)
                report(anchor, None, {}, None)
                continue
            scenario = state.get("scenario")
            if scenario is None or scenario.plan.spec is None:
                report(anchor, state, state["usage"], llm.model_name)
                failure = state["map_failures"][0] if state["map_failures"] else None
                if failure is not None and failure.code in STOP_CODES:
                    why = (failure.code, failure.message)  # anchor khác cũng sẽ thất bại như vậy
                    break
                continue
            # Anchor được giữ nguyên như đã soạn khi tốc độ của nó nằm trong band tại điểm xuất phát
            # nó nhận được; nếu không, nó cũng được tinh chỉnh.
            plan, prototype = scenario.plan, scenario.plan.spec
            fitted = at_start(anchor, request, plan.ego.road_id, plan.ego.s)
            low, high = fitted.speed_bounds()
            if low - 1e-6 <= plan.ego.speed_kmh <= high + 1e-6:
                saved = save_scenario(_case_request(body, anchor, seed), scenario, llm.model_name, catalog_api)
                report(anchor, saved, state["usage"], llm.model_name)
            else:
                submit(variant, anchor, prototype)
            for case in cases[index + 1:]:
                submit(variant, case, prototype)
            return
        for case in cases[index + 1:]:
            report(case, None, {}, None, why)

    for _, members in groupby(plan.cases, key=lambda case: (case.map_name, case.behaviour, case.critical_actor_kind)):
        submit(family, list(members))
    finished()
    while True:
        try:
            event = events.get(timeout=HEARTBEAT_S)
        except queue.Empty:
            yield {"event": "heartbeat"}
            continue
        yield event
        if event["event"] == "done":
            pool.shutdown(wait=False)
            return
