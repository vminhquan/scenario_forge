"""HTTP-facing entry points: the planner, then the composing graph once per planned case.

- generate: one case. Without a case_plan in the request, the planner writes it first (and may reject the prompt).
- run_builder: a Test Case Builder session. The planner writes target_count cases once, then the cases are composed
  (a few at a time), each reported as an event as soon as it ends.
"""

from __future__ import annotations

import logging
import queue
import secrets
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.bridges import CarlaCheck
from app.contracts import BuilderRunRequest, GenerationRequest, GenerationResponse, MapFailure
from app.graph import ChatLLM, run_graph
from app.llm.planner import PlanResult, make_plan
from app.llm.tools import CatalogApi
from app.logs import log
from app.scenario.lanes import lane_graph
from app.scenario.plan import CasePlan

# Cases composed at once in a Builder session (each one is several LLM turns and simulations, and a CARLA run).
MAX_PARALLEL_CASES = 3
# A Builder stream says it is alive at least this often while cases are being composed (s).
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
    """The locked fields of a single generation, in the Builder form's vocabulary."""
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
        plan = make_plan(llm, session=request.session_id, prompt=request.prompt, count=1,
                         snapshots=request.selected_snapshots, graphs=_graphs(request.selected_snapshots),
                         form=_single_form(request), seed=seed, ego_blueprint_id=request.ego_blueprint_id)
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
        request = request.model_copy(update={"case_plan": plan.cases[0]})
    state = run_graph(_on_its_map(request), llm, seed, catalog_api, carla)
    usage = {key: usage.get(key, 0) + state["usage"].get(key, 0) for key in usage}
    scenario = state.get("scenario")
    return GenerationResponse(
        session_id=request.session_id, status=state["status"], target_count=request.target_count, seed=seed,
        model_name=llm.model_name, usage=usage, scenarios=[scenario] if scenario is not None else [],
        map_failures=state["map_failures"],
    )


def _on_its_map(request: GenerationRequest) -> GenerationRequest:
    """The request narrowed to the map its plan was written for."""
    chosen = [item for item in request.selected_snapshots if item.ref.map_name == request.case_plan.map_name]
    return request.model_copy(update={"selected_snapshots": chosen or request.selected_snapshots})


def _case_request(body: BuilderRunRequest, case: CasePlan, seed: int) -> GenerationRequest:
    return GenerationRequest(
        session_id=f"{body.session_id}-{case.case_no}", prompt=body.prompt,
        selected_snapshots=[item for item in body.selected_snapshots if item.ref.map_name == case.map_name],
        seed=seed + case.case_no, max_proposal_attempts=body.max_proposal_attempts, ego_blueprint_id=body.ego_blueprint_id,
        save_to=body.save_to, validator_bridge_uid=body.validator_bridge_uid, llm=body.llm, case_plan=case,
    )


def run_builder(body: BuilderRunRequest, new_llm: Callable[[], ChatLLM], catalog_api: CatalogApi,
                carla: CarlaCheck | None = None) -> Iterator[dict[str, Any]]:
    """Events of one Builder session: plan | rejected | failed, then case_done / case_failed per case, then done."""
    seed = body.seed if body.seed is not None else secrets.randbits(32)
    planner_llm = new_llm()
    plan = make_plan(planner_llm, session=body.session_id, prompt=body.prompt, count=body.target_count,
                     snapshots=body.selected_snapshots, graphs=_graphs(body.selected_snapshots),
                     form={name: choices.model_dump() for name, choices in body.form.items()}, seed=seed,
                     ego_blueprint_id=body.ego_blueprint_id)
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

    def compose(case: CasePlan) -> None:
        llm = new_llm()
        try:
            response = generate(_case_request(body, case, seed), llm, catalog_api, carla)
        except Exception as exc:  # noqa: BLE001 - one case must not stop the others
            log(body.session_id, "case %d lỗi: %s", case.case_no, exc, level=logging.ERROR)
            events.put({"event": "case_failed", "case_no": case.case_no, "map_name": case.map_name,
                        "code": "GENERATION_FAILED", "message": type(exc).__name__, "usage": {}})
            return
        if response.scenarios:
            scenario = response.scenarios[0]
            events.put({"event": "case_done", "case_no": case.case_no, "map_name": case.map_name, "title": case.title,
                        "generation_id": scenario.generation_id, "snapshot_id": scenario.snapshot.snapshot_id,
                        "usage": response.usage, "model_name": response.model_name,
                        "scenario": scenario.model_dump(mode="json") if scenario.generation_id is None else None})
        else:
            failure = response.map_failures[0] if response.map_failures else None
            events.put({"event": "case_failed", "case_no": case.case_no, "map_name": case.map_name,
                        "code": failure.code if failure else "NO_VALID_PLAN",
                        "message": failure.message if failure else "Không tạo được kịch bản hợp lệ.", "usage": response.usage})

    pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL_CASES)
    for case in plan.cases:
        pool.submit(compose, case)
    finisher = threading.Thread(target=lambda: (pool.shutdown(wait=True), events.put({"event": "done"})), daemon=True)
    finisher.start()
    while True:
        try:
            event = events.get(timeout=HEARTBEAT_S)
        except queue.Empty:
            yield {"event": "heartbeat"}
            continue
        yield event
        if event["event"] == "done":
            return
