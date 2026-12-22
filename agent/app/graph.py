"""LangGraph workflow that composes ONE planned test case on the map.

    START → llm ⇄ tools          the LLM finds a place and reads the road around it, several tools per turn if it wants
              ↓ submit_scenario
           build_xosc → llm      simulation checks fail: the issues and numbers go back to the LLM; then the
              ↓ valid             project's Bridge runs the XOSC on CARLA with a no-brain ego, which must collide
            save → END           the XOSC is stored through the Backend

What to build (actor, behaviour, road, weather...) is the request's case_plan, written by the planner
(app.llm.planner) before this graph runs. Only the `llm` node calls the model; `tools` answers from the lane graph;
`build_xosc` and `save` are deterministic. Catalogs and clients live in runtime context, outside state.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Protocol, cast

from app.bridges import CarlaCheck
from app.contracts import GeneratedScenario, GenerationRequest, GraphContext, GraphState, MapFailure
from app.llm.client import LLMCallError
from app.logs import log, short
from app.llm.prompts import initial_messages
from app.llm.tools import SUBMIT_TOOL, CatalogApi, CatalogTools, ToolError, tool_result
from app.scenario.check import check, tune
from app.scenario.compose import compose
from app.scenario.lanes import lane_graph
from app.scenario import run_check
from app.scenario.render import render_xosc
from app.scenario.spec import ScenarioPlan, ScenarioSpec, ValidationResult
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import ValidationError

# CARLA runs of one submission when ScenarioRunner fails (not when the Bridge is away: that is not retried).
CARLA_RUN_TRIES = 2
BRIDGE_AWAY_CODES = {"BRIDGE_NOT_CONNECTED", "VALIDATION_TIMEOUT", "BRIDGE_DISCONNECTED"}
# Default-structure scenarios (at different places) run on CARLA once the LLM's attempts are spent.
FALLBACK_CARLA_RUNS = 3
# Tries of a family's other case (another seed for the solver each time) before it is reported unreachable.
VARIANT_TRIES = 2
# LLM turns per run (reads + submissions); the last one must submit. In the measured 10-variant run one
# variant spent 17 turns repeating invalid site reads. The observed valid variant needed seven turns.
MAX_LLM_TURNS = 10


class ChatLLM(Protocol):
    model_name: str

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], tool_choice: Any = "required") -> dict[str, Any]: ...


def initial_state(request: GenerationRequest, seed: int) -> GraphState:
    return {
        "session_id": request.session_id, "seed": seed, "messages": initial_messages(request, seed),
        "llm_turns": 0, "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        "submit_attempts": 0, "pending_submit": None, "scenario": None, "map_failures": [],
    }


def _failed(runtime: Runtime[GraphContext], code: str, message: str) -> dict[str, Any]:
    log(runtime.context["request"].session_id, "✗ FAILED %s: %s", code, message, level=logging.WARNING)
    return {"status": "failed", "map_failures": [
        MapFailure(snapshot=item.ref, code=code, message=message) for item in runtime.context["selected_snapshots"]
    ]}


def _calls(state: GraphState) -> list[dict[str, Any]]:
    return state["messages"][-1].get("tool_calls") or []


def llm(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    turn = state["llm_turns"] + 1
    last = turn >= MAX_LLM_TURNS
    choice = {"type": "function", "function": {"name": SUBMIT_TOOL}} if last else "required"
    session = state["session_id"]
    chat_llm = cast(ChatLLM, runtime.context["llm"])
    log(session, "── [node llm] lượt %d/%d · gửi %d message (%d ký tự)%s", turn, MAX_LLM_TURNS, len(state["messages"]),
        sum(len(str(item.get("content") or "")) for item in state["messages"]), " · BẮT BUỘC submit" if last else "")
    started = time.perf_counter()
    try:
        message = chat_llm.chat(state["messages"], CatalogTools.specs(), choice)
    except LLMCallError as exc:
        return {"llm_turns": turn, **_failed(runtime, exc.code, str(exc))}
    calls = message["tool_calls"]
    last_usage = getattr(chat_llm, "last_usage", None) or {}
    usage = {"input_tokens": state["usage"]["input_tokens"] + int(last_usage.get("prompt_tokens", 0)),
             "cached_input_tokens": state["usage"]["cached_input_tokens"] + int(last_usage.get("cached_prompt_tokens", 0)),
             "output_tokens": state["usage"]["output_tokens"] + int(last_usage.get("completion_tokens", 0))}
    usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
    log(session, "   LLM trả lời sau %.1f s · token %s · gọi %d tool", time.perf_counter() - started,
        short(getattr(chat_llm, "last_usage", None)), len(calls))
    if message.get("content"):
        log(session, "   LLM ghi chú: %s", short(message["content"]))
    for call in calls:
        log(session, "   → %s(%s)", call["function"]["name"], short(call["function"]["arguments"]))
    submit = next((call for call in calls if call["function"]["name"] == SUBMIT_TOOL), None)
    return {"llm_turns": turn, "usage": usage, "messages": [*state["messages"], message],
            "pending_submit": {"id": submit["id"], "arguments": submit["function"]["arguments"]} if submit else None}


def after_llm(state: GraphState) -> str:
    if state.get("status"):
        return END
    pending = state.get("pending_submit")
    if any(pending is None or call["id"] != pending["id"] for call in _calls(state)):
        log(state["session_id"], "   ⇒ sang node tools")
        return "tools"
    log(state["session_id"], "   ⇒ sang node build_xosc")
    return "build_xosc"


def tools(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    """Run every catalog call of the last turn (no LLM here); a submit waits for build_xosc."""
    catalog = CatalogTools([item.ref for item in runtime.context["selected_snapshots"]], seed=state["seed"],
                           graphs=runtime.context["lane_graphs"])
    pending = state.get("pending_submit")
    session = state["session_id"]
    log(session, "── [node tools] chạy song song %d tool đọc bản đồ",
        sum(pending is None or call["id"] != pending["id"] for call in _calls(state)))

    def answer(call: dict[str, Any]) -> dict[str, Any]:
        name, arguments = call["function"]["name"], call["function"]["arguments"]
        started = time.perf_counter()
        if name == SUBMIT_TOOL:
            content = json.dumps({"error": "Chỉ nộp một submit_scenario mỗi lượt."}, ensure_ascii=False)
        else:
            content = tool_result(catalog, name, arguments)
        log(session, "   ← %s · %.0f ms · %d ký tự: %s", name, (time.perf_counter() - started) * 1000, len(content), short(content))
        return {"role": "tool", "tool_call_id": call["id"], "content": content}

    todo = [call for call in _calls(state) if pending is None or call["id"] != pending["id"]]
    # Independent reads: run them at once, keep the answers in call order.
    with ThreadPoolExecutor(max_workers=max(1, len(todo))) as pool:
        answers = list(pool.map(answer, todo))
    return {"messages": [*state["messages"], *answers]}


def after_tools(state: GraphState) -> str:
    target = "build_xosc" if state.get("pending_submit") else "llm"
    log(state["session_id"], "   ⇒ sang node %s", target)
    return target


def build_xosc(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    """Check the submitted scenario by simulation and render the XOSC; failures go back to the LLM as the tool result."""
    request = runtime.context["request"]
    pending = cast(dict[str, str], state["pending_submit"])
    attempts = state["submit_attempts"] + 1
    out_of_attempts = attempts >= request.max_proposal_attempts or state["llm_turns"] >= MAX_LLM_TURNS
    session = state["session_id"]
    log(session, "── [node build_xosc] lần nộp %d/%d: %s", attempts, request.max_proposal_attempts, short(pending["arguments"]))
    scenario, feedback = None, None
    started = time.perf_counter()
    try:
        spec = ScenarioSpec.model_validate_json(pending["arguments"])
    except ValidationError as exc:
        feedback = {"valid": False, "issues": [{"code": "INVALID_ARGUMENTS", "message": exc.errors()[0]["msg"]}]}
    else:
        # The LLM's structure, with numbers tuned by simulation when only numbers are wrong.
        checked = tune(spec, request, runtime.context["selected_snapshots"], runtime.context["lane_graphs"])
        if isinstance(checked, ValidationResult):
            feedback = {"valid": False, "issues": [issue.model_dump() for issue in checked.issues]}
        else:
            scenario = _scenario(session, runtime, checked)
            feedback = {"valid": True, "xosc_sha256": scenario.xosc_sha256, "incident": checked.metrics,
                        "auto_tuned": checked.tuning}
    log(session, "   mô phỏng + kiểm tra: %.0f ms", (time.perf_counter() - started) * 1000)
    unavailable = None
    if scenario is not None:
        scenario, carla_issue, unavailable = _carla_validate(session, runtime, scenario)
        if carla_issue is not None:
            feedback = {"valid": False, "issues": [carla_issue]}
        elif unavailable is not None:
            feedback = {"valid": False, "issues": [{"code": "CARLA_VALIDATION_UNAVAILABLE", "message": unavailable}]}
        elif scenario is not None and scenario.carla_validation is not None:
            feedback["carla"] = scenario.carla_validation
    if scenario is None and unavailable is None and out_of_attempts:
        # The LLM's last attempt failed too: the plan's own default structure, solved at the places that fit it.
        scenario, unavailable = _fallback(session, runtime)
    usage = state["usage"]
    if scenario is not None:
        plan = scenario.plan
        log(session, "   ✓ hợp lệ · %s · ego %s %g km/h · %s · %s", plan.title, plan.ego.blueprint_id, plan.ego.speed_kmh,
            ", ".join(f"{a.id}={a.kind} {a.speed_kmh:g} km/h" for a in plan.actors), plan.environment.weather_preset)
        log(session, "   sự cố (%s): %s", plan.critical_actor, short(plan.metrics))
        if plan.tuning:
            log(session, "   tự chỉnh số liệu: %s", "; ".join(plan.tuning))
        log(session, "   XOSC %d ký tự · sha256=%s", len(scenario.xosc), scenario.xosc_sha256[:12])
        log(session, "   XOSC:\n%s", scenario.xosc, level=logging.DEBUG)
    else:
        log(session, "   ✗ chưa hợp lệ: %s", short(feedback["issues"]))
    answer = {"role": "tool", "tool_call_id": pending["id"], "content": json.dumps(feedback, ensure_ascii=False)}
    update: dict[str, Any] = {"messages": [*state["messages"], answer], "submit_attempts": attempts,
                              "pending_submit": None, "scenario": scenario, "usage": usage}
    if unavailable is not None:
        update.update(_failed(runtime, "CARLA_VALIDATION_UNAVAILABLE", unavailable))
    elif scenario is None and out_of_attempts:
        codes = "; ".join(f"{item['code']}: {item['message']}" for item in feedback["issues"])
        update.update(_failed(runtime, "NO_VALID_PLAN", codes or "Không tạo được kịch bản hợp lệ."))
    return update


def _scenario(session: str, runtime: Runtime[GraphContext], checked: ScenarioPlan) -> GeneratedScenario:
    request = runtime.context["request"]
    map_name = request.case_plan.map_name
    snapshot = next(item for item in runtime.context["selected_snapshots"] if item.ref.map_name == map_name)
    xml, digest = render_xosc(checked, map_name)
    return GeneratedScenario(
        scenario_id=hashlib.sha256(f"{session}:{digest}".encode()).hexdigest()[:24],
        variant_no=1, snapshot=snapshot.ref, site_id=checked.start_id, plan=checked, case_plan=request.case_plan,
        xosc=xml, xosc_sha256=digest,
    )


def _fallback(session: str, runtime: Runtime[GraphContext]) -> tuple[GeneratedScenario | None, str | None]:
    """The case plan's default structure, solved place by place and run on CARLA like an LLM submission:
    (the first one kept, why CARLA could not be asked)."""
    request = runtime.context["request"]
    plan = request.case_plan
    snapshot = next((item for item in runtime.context["selected_snapshots"] if item.ref.map_name == plan.map_name), None)
    graph = runtime.context["lane_graphs"].get(plan.map_name)
    if snapshot is None or graph is None:
        return None, None
    log(session, "── [fallback] LLM hết lượt: hệ thống tự dựng %s theo case_plan và tìm số bằng mô phỏng", plan.behaviour)
    runs = 0
    for spec, notes in compose(request, snapshot, graph):
        checked = check(spec, request, runtime.context["selected_snapshots"], runtime.context["lane_graphs"])
        if not isinstance(checked, ScenarioPlan):
            continue
        scenario = _scenario(session, runtime, checked.model_copy(update={"tuning": [f"FALLBACK: {note}" for note in notes]}))
        log(session, "   fallback: %s", "; ".join(notes))
        runs += 1
        kept, issue, unavailable = _carla_validate(session, runtime, scenario)
        if unavailable is not None or kept is not None:
            return kept, unavailable
        log(session, "   fallback bị CARLA từ chối: %s", short(issue))
        if runs >= FALLBACK_CARLA_RUNS:
            break
    return None, None


def _carla_validate(session: str, runtime: Runtime[GraphContext],
                    scenario: GeneratedScenario) -> tuple[GeneratedScenario | None, dict[str, Any] | None, str | None]:
    """Run the simulation-valid XOSC on the project's Bridge CARLA with the no-brain ego (it keeps lane and speed).

    Returns (scenario with its CARLA verdict, or None when the ego did not collide; the issue for the LLM then;
    why the run must stop when CARLA is required but gave no verdict)."""
    check: CarlaCheck | None = runtime.context.get("carla")
    bridge_uid = runtime.context["request"].validator_bridge_uid
    if check is None:
        return scenario, None, None
    if bridge_uid is None:
        if check.mode == "required":
            return None, None, "Project chưa ghép Bridge nên không kiểm tra được kịch bản trên CARLA."
        log(session, "   CARLA: bỏ qua (project chưa ghép Bridge)")
        return scenario, None, None
    verdict, off_plan = None, None
    for attempt in range(1, CARLA_RUN_TRIES + 1):
        log(session, "── [CARLA] chạy XOSC trên Bridge %s với ego không phản ứng (lần %d)…", bridge_uid, attempt)
        started = time.perf_counter()
        verdict = check.validator.validate(bridge_uid, scenario.xosc, scenario.xosc_sha256, check.timeout_s)
        log(session, "   CARLA %.1f s: %s", time.perf_counter() - started, verdict.as_metrics())
        off_plan = None
        if verdict.ran:
            # The run counts only when it played the plan up to the hazard (app.scenario.run_check).
            trace = run_check.unpack(verdict.trace_gz_b64)
            off_plan = run_check.deviations(scenario.plan, trace) if trace is not None else None
            if off_plan is None:
                log(session, "   CARLA: không có trace để đối chiếu tốc độ và khoảng cách tại T0", level=logging.WARNING)
            elif off_plan:
                log(session, "   CARLA chạy lệch kế hoạch: %s", "; ".join(off_plan), level=logging.WARNING)
                continue
            break
        # A ScenarioRunner failure (crash, actors not spawned) is often CARLA's state of the moment: run it again.
        if verdict.code in BRIDGE_AWAY_CODES:
            break
    if off_plan:
        return None, None, ("CARLA_RUN_OFF_PLAN: lần chạy trên CARLA không đúng kịch bản đã kiểm tra nên không dùng làm "
                            "kết quả (" + "; ".join(off_plan) + "). Cần Bridge mới (ego và xe khác giữ đúng tốc độ).")
    checked = scenario.model_copy(update={"carla_validation": verdict.as_metrics(), "carla_trace": verdict.trace_gz_b64})
    if not verdict.ran:
        reason = f"{verdict.code}: {verdict.message or 'không có kết quả'}"
        if verdict.code not in BRIDGE_AWAY_CODES:
            # CARLA answered but could not play it: a case without a CARLA run has no preview, so it is not kept.
            spawn = any(word in (verdict.message or "") for word in ("Cannot spawn actor", "Unable to add actors"))
            return None, {"code": "CARLA_SPAWN_FAILED" if spawn else "CARLA_RUN_FAILED", "message": (
                "CARLA không đặt được xe tại vị trí đã chọn (ScenarioRunner: Cannot spawn actor): chọn ego.start khác "
                "bằng find_locations, tránh sát giao lộ và mép đường." if spawn else
                f"ScenarioRunner lỗi {CARLA_RUN_TRIES} lần khi chạy kịch bản này trên CARLA ({(verdict.message or '')[-200:]}): "
                "chọn ego.start khác bằng find_locations."), "field": "ego.start"}, None
        if check.mode == "required":
            return None, None, f"Không kiểm tra được trên CARLA ({reason})."
        log(session, "   CARLA: Bridge không sẵn sàng, vẫn lưu theo mô phỏng (%s)", reason, level=logging.WARNING)
        return checked, None, None
    if verdict.collision:
        return checked, None, None
    critical = scenario.plan.critical_actor
    hit = (verdict.invalid_reason or f"ego va chạm {verdict.collision_with} chứ không phải {critical}") if verdict.collision_with \
        else "ego không va chạm"
    return None, {"code": "NO_COLLISION_IN_CARLA", "message": (
        f"Đã chạy kịch bản trên CARLA với ego KHÔNG phản ứng (giữ làn, giữ tốc độ) trong "
        f"{verdict.scenario_duration_s or scenario.plan.duration_s:g} s: {hit}. Test case chỉ hợp lệ khi ego "
        f"không phản ứng thì va chạm với {critical}: cho {critical} vào đường của ego gần hơn hoặc muộn hơn, hoặc tăng "
        f"chênh lệch tốc độ, nhưng lúc vào làn vẫn để ego còn cơ hội né."), "field": "actions"}, None


def after_build(state: GraphState) -> str:
    target = "save" if state.get("scenario") is not None else END if state.get("status") else "llm"
    log(state["session_id"], "   ⇒ %s", "kết thúc" if target == END else f"sang node {target}")
    return target


def save(state: GraphState, runtime: Runtime[GraphContext]) -> dict[str, Any]:
    """Store the XOSC through the Backend for the project and user that asked; without save_to it is only returned."""
    request = runtime.context["request"]
    scenario = cast(GeneratedScenario, state["scenario"])
    session = state["session_id"]
    if request.save_to is None:
        log(session, "── [node save] không có save_to: chỉ trả kết quả, không ghi DB")
        return {"status": "completed"}
    log(session, "── [node save] ghi DB qua Backend · project=%d · user=%d · snapshot=%d", request.save_to.project_id,
        request.save_to.user_id, scenario.snapshot.snapshot_id)
    payload = {
        "save_to": request.save_to.model_dump(), "snapshot_id": scenario.snapshot.snapshot_id,
        "model_name": runtime.context["llm"].model_name,
        # carla_trace is excluded from dumps; the Backend stores it as the test case preview.
        "scenario": {**scenario.model_dump(mode="json"), "carla_trace": scenario.carla_trace},
    }
    try:
        generation_id = cast(CatalogApi, runtime.context["catalog_api"]).save_scenario(payload)
    except ToolError as exc:
        return {"scenario": None, **_failed(runtime, "SAVE_FAILED", str(exc))}
    log(session, "   ✓ đã lưu ScenarioGeneration id=%d", generation_id)
    return {"status": "completed", "scenario": scenario.model_copy(update={"generation_id": generation_id})}


def build_graph():
    builder = StateGraph(GraphState, context_schema=GraphContext)
    builder.add_node("llm", llm)
    builder.add_node("tools", tools)
    builder.add_node("build_xosc", build_xosc)
    builder.add_node("save", save)
    builder.add_edge(START, "llm")
    builder.add_conditional_edges("llm", after_llm, ["tools", "build_xosc", END])
    builder.add_conditional_edges("tools", after_tools, ["llm", "build_xosc"])
    builder.add_conditional_edges("build_xosc", after_build, ["save", "llm", END])
    builder.add_edge("save", END)
    return builder.compile(name="planned_case_v3")


GENERATION_GRAPH = build_graph()


def _context(request: GenerationRequest, model_name: str, catalog_api: CatalogApi, carla: CarlaCheck | None) -> Any:
    """What the deterministic nodes read from a LangGraph runtime, for running them outside the graph."""
    return SimpleNamespace(context={
        "request": request, "selected_snapshots": request.selected_snapshots, "llm": SimpleNamespace(model_name=model_name),
        "catalog_api": catalog_api, "carla": carla,
        "lane_graphs": {item.ref.map_name: lane_graph(item.ref.content_hash, item.catalog) for item in request.selected_snapshots}})


def _done(request: GenerationRequest, update: dict[str, Any]) -> GraphState:
    usage = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    return cast(GraphState, {"session_id": request.session_id, "usage": usage, "map_failures": [], "scenario": None,
                             "llm_turns": 0, "submit_attempts": 0, **update})


def save_scenario(request: GenerationRequest, scenario: GeneratedScenario, model_name: str,
                  catalog_api: CatalogApi) -> GraphState:
    """The save node for a scenario made outside the graph (a family's anchor kept as composed)."""
    state = cast(GraphState, {"session_id": request.session_id, "scenario": scenario})
    return _done(request, {"scenario": scenario, **save(state, _context(request, model_name, catalog_api, None))})


def run_variant(request: GenerationRequest, prototype: ScenarioSpec, model_name: str, catalog_api: CatalogApi,
                carla: CarlaCheck | None = None) -> GraphState:
    """One case of a family without the LLM: the anchor's structure at this case's speed, weather, light and
    difficulty, its numbers found by simulation, then the CARLA run and the save like a composed case."""
    session, plan = request.session_id, request.case_plan
    runtime = _context(request, model_name, catalog_api, carla)
    log(session, "══ BIẾN THỂ · từ cấu trúc của ô neo · %s", plan.title)
    problems: list[str] = []
    for attempt in range(VARIANT_TRIES):
        tried = request.model_copy(update={"seed": (request.seed or 0) + 1000 * attempt})
        runtime.context["request"] = tried
        spec = prototype.model_copy(update={"title": plan.title, "ego": prototype.ego.model_copy(
            update={"speed_kmh": plan.ego_speed_kmh})})
        checked = tune(spec, tried, tried.selected_snapshots, runtime.context["lane_graphs"])
        if isinstance(checked, ValidationResult):
            problems = [f"{issue.code}: {issue.message}" for issue in checked.issues]
            log(session, "   lần %d: mô phỏng chưa đạt: %s", attempt + 1, short(problems))
            continue
        kept, issue, unavailable = _carla_validate(session, runtime, _scenario(session, runtime, checked))
        if unavailable is not None:
            return _done(request, _failed(runtime, "CARLA_VALIDATION_UNAVAILABLE", unavailable))
        if kept is not None:
            state = cast(GraphState, {"session_id": session, "scenario": kept})
            return _done(request, {"scenario": kept, **save(state, runtime)})
        problems = [f"{issue['code']}: {issue['message']}"]
        log(session, "   lần %d: CARLA từ chối: %s", attempt + 1, short(problems))
    return _done(request, _failed(runtime, "VARIANT_UNREACHABLE", (
        f"Không chỉnh được cấu trúc của ô neo cho case này sau {VARIANT_TRIES} lần: " + "; ".join(problems[:3]))[:2000]))


def run_graph(request: GenerationRequest, llm_client: ChatLLM, seed: int, catalog_api: CatalogApi,
              carla: CarlaCheck | None = None) -> GraphState:
    state = initial_state(request, seed)
    session = request.session_id
    log(session, "══ BẮT ĐẦU · model=%s · seed=%d · maps=%s", llm_client.model_name, seed,
        [item.ref.map_name for item in request.selected_snapshots])
    log(session, "   system prompt:\n%s", state["messages"][0]["content"], level=logging.DEBUG)
    log(session, "   user: %s", state["messages"][1]["content"])
    started = time.perf_counter()
    # Each LLM turn can be followed by tools and build_xosc (three steps per turn), then save.
    final = cast(GraphState, GENERATION_GRAPH.invoke(
        state,
        context={"request": request, "selected_snapshots": request.selected_snapshots, "llm": llm_client,
                 "catalog_api": catalog_api, "carla": carla,
                 "lane_graphs": {item.ref.map_name: lane_graph(item.ref.content_hash, item.catalog)
                                 for item in request.selected_snapshots}},
        config={"recursion_limit": 3 * MAX_LLM_TURNS + 6},
    ))
    log(session, "══ KẾT THÚC · status=%s · %d lượt LLM · %d lần nộp · usage=%s · %.1f s", final.get("status"), final["llm_turns"],
        final["submit_attempts"], final["usage"], time.perf_counter() - started)
    return final
