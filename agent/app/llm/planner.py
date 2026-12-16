"""The planner LLM in front of the composing loop: is the prompt complete, and what are the n test cases?

Two narrow LLM steps, once per Builder session (once per single generation):

1. assess_prompt: quote the actor and the situation from the description and name the behaviours the situation means.
   The prompt is valid only when both quotes are really in it and the situation means at least one behaviour (context
   such as the road, the speed or the weather is never required). Otherwise the run stops with what is missing.
2. submit_plan: `target_count` CasePlans using only those behaviours, checked here against the maps' real data
   (vehicle kinds, weather presets, places) and against an even spread of what the description leaves open.

The checks only report and send back: every choice stays with the LLM.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from app.catalog.models import SelectedSnapshot
from app.llm.capabilities import WeatherCondition, capabilities
from app.llm.client import LLMCallError
from app.logs import log, short
from app.scenario.environment import preset
from app.scenario.lanes import LaneGraph
from app.scenario.physics import LIMITS, kind_of
from app.scenario.plan import BEHAVIOURS, Behaviour, CasePlan, Lighting, Road, case_problems, map_facts
from openai import pydantic_function_tool
from pydantic import BaseModel, Field, ValidationError

ASSESS_TOOL = "assess_prompt"
PLAN_TOOL = "submit_plan"
MAX_ASSESS_TURNS = 2
MAX_PLAN_TURNS = 3

ASSESS_SYSTEM = """You check a user's description of one test case for a generator of driving test scenarios in CARLA.
The vehicle under test is the ego. Call assess_prompt exactly once. Only assess; do not plan.

Input: `prompt` (the user's description, in any language), `form_actor_types` (actor kinds ticked on the form; may be
empty) and `capabilities` (what the system can build).

1. Every *_quote field and requirement_ref is a span copied verbatim from `prompt` (same language, same words), or
   null when the prompt does not state it. Never translate, paraphrase or invent a quote: the system checks each one.
2. actor_quote: the words naming the road user that causes the incident. A non-empty form_actor_types also gives the
   actor; then actor_quote may be null.
3. situation_quote: the words naming the ACTION of that road user that creates the hazard for the ego (a manoeuvre,
   a speed change, stopping). Place, time, speed, weather and adjectives such as "dangerous" are context, not a
   situation.
4. situation_behaviours: every key of capabilities.behaviours whose label or how matches the situation (several when
   the words fit several). [] when there is no situation.
5. unsupported: the verbatim span of any part of the prompt that the capabilities cannot build (a road user that is not
   in actor_kinds, a placement outside capabilities.placement, an action no behaviour covers, an object or condition
   not listed). Report it even when the rest is buildable, and never swap it for something close. Null otherwise.
6. Context is never required. State a context value only together with its quote, otherwise both null (weather []):
   weather from capabilities.weather_conditions, lighting from capabilities.lighting, road from capabilities.roads,
   side = where the actor appears relative to the ego, ego_speed_kmh = the ego's own speed.
7. objective_quote: what the user wants to test in the driving system. requirement_ref: a requirement id or name the
   prompt cites.
8. questions: when the actor or the situation is missing, 1-2 short questions in the language of the prompt that ask
   for exactly the missing part; otherwise [].
Infer nothing the prompt does not say. When the prompt is ambiguous or contradicts itself, quote only what it states."""

PLAN_SYSTEM = """Bạn lập khung sườn cho đúng target_count test case kiểm thử ô tô ego trong CARLA, từ mô tả đã được kiểm tra
hợp lệ (assessment: tác nhân, tình huống và các behaviour tình huống đó có nghĩa). Một LLM khác sẽ dựng từng case trên
bản đồ theo đúng khung của bạn, nên khung phải cụ thể và dựng được. Gọi submit_plan.

- Mỗi case là một CasePlan; mọi giá trị phải có trong dữ liệu maps: vehicle_kinds, weather_presets, same_lane_roads /
  adjacent_lane_roads (loại đường có chỗ dựng; "any" = road null), adjacent_lane_sides.
- behaviour: CHỈ dùng các behaviour trong assessment.situation_behaviours (có thể luân phiên giữa chúng để đa dạng).
  Hành vi cần làn kề (needs_adjacent_lane) chỉ đặt ở map và loại đường có trong adjacent_lane_roads.
- critical_actor_kind: đúng tác nhân trong assessment (hoặc loại form đã chọn).
- assessment.fixed: bối cảnh mô tả đã nói → MỌI case phải đúng giá trị đó (weather: preset có đủ các điều kiện đó;
  lighting; road; side; ego_speed_kmh lệch tối đa 10). Form đã chọn môi trường cũng phải đúng.
- Chiều không có trong fixed → bạn chọn ngẫu nhiên nhưng TRẢI ĐỀU trên các case (dùng variety_seed để xáo thứ tự), không lặp một
  giá trị khi còn giá trị khác chưa dùng: thời tiết (weather_preset), ánh sáng (lighting day/sunset/night: ĐƯỢC KHÁC
  ánh sáng gốc của preset, ví dụ HardRainNight với lighting day, DustStorm với night), loại đường (road), phía làn kề
  (side), tốc độ ego (30-110 km/h, hợp với loại đường và loại xe), xe phụ.
- Map: TỰ CHỌN cho từng case theo mô tả và dữ liệu từng map (map nào có loại đường, làn kề, loại xe, thời tiết hợp
  nhất). Không cần chia đều hay dùng hết các map; dùng nhiều map khi chúng đều phù hợp và giúp case đa dạng hơn.
- Vật lý: actor_limits là giới hạn từng loại xe. Xe đạp tối đa 35 km/h nên ego chậm tương ứng; vượt rồi tạt
  (overtake_cut_in) cần tác nhân nhanh hơn ego.
- details: chép nguyên các chi tiết cụ thể của mô tả (tốc độ, khoảng cách, số xe, trái/phải...) mà người dựng phải giữ.
- title: ngắn, nêu tác nhân + hành vi + điều làm case này khác các case còn lại.
- objective (mục tiêu kiểm thử, theo ISO 34505): statement là 1 câu nêu case này kiểm tra ADS làm được điều gì trong
  bối cảnh của case; khi assessment.objective_quote có giá trị thì statement PHẢI chứa nguyên văn cụm đó. category:
  SOTIF cho tình huống do tác nhân bên ngoài, che khuất, thời tiết/ánh sáng khó (ADS không hỏng); FUNCTIONAL_SAFETY chỉ khi
  mô tả nói về lỗi/hỏng của hệ thống; NON_SAFETY khi mục tiêu không liên quan an toàn. odd_position: BOUNDARY khi case
  sát giới hạn (tốc độ cao, mưa to/sương/đêm, tác nhân rất gần), ngược lại INSIDE. requirement_ref: đúng
  assessment.requirement_ref, không tự đặt mã.
Nếu hệ thống trả lỗi cho khung, sửa đúng các case bị nêu rồi gọi lại submit_plan với ĐỦ target_count case."""


QUOTE = "Verbatim span of the prompt stating {}; null when the prompt does not state it."


class AssessPrompt(BaseModel):
    """Assessment of the description: actor, situation (and the behaviours it means), what cannot be built, context."""

    actor_quote: str | None = Field(description=QUOTE.format("the road user that causes the incident"))
    situation_quote: str | None = Field(description=QUOTE.format("the action of that road user that creates the hazard"))
    situation_behaviours: list[Behaviour] = Field(description="Keys of capabilities.behaviours the situation means; [] "
                                                              "when there is no situation.")
    unsupported: str | None = Field(description=QUOTE.format("what the capabilities cannot build"))
    questions: list[str] = Field(description="1-2 questions for the missing actor or situation; [] when nothing is "
                                             "missing.")
    weather_quote: str | None = Field(description=QUOTE.format("the weather"))
    weather: list[WeatherCondition] = Field(description="[] when not stated.")
    lighting_quote: str | None = Field(description=QUOTE.format("the light or time of day"))
    lighting: Lighting | None
    road_quote: str | None = Field(description=QUOTE.format("the kind of road"))
    road: Road | None
    side_quote: str | None = Field(description=QUOTE.format("the side the actor comes from"))
    side: Literal["left", "right"] | None
    speed_quote: str | None = Field(description=QUOTE.format("the ego's speed"))
    ego_speed_kmh: float | None
    objective_quote: str | None = Field(description=QUOTE.format("what the user wants to test in the driving system"))
    requirement_ref: str | None = Field(description=QUOTE.format("a requirement id or name (e.g. REQ-AEB-01)"))

    def fixed(self, prompt: str) -> dict[str, Any]:
        """The context the description really states (its quote is in the description), as values to hold every case to."""
        values = {"weather": (self.weather_quote, self.weather or None), "lighting": (self.lighting_quote, self.lighting),
                  "road": (self.road_quote, self.road), "side": (self.side_quote, self.side),
                  "ego_speed_kmh": (self.speed_quote, self.ego_speed_kmh)}
        return {name: value for name, (quote, value) in values.items() if value is not None and _quoted(quote, prompt)}


class SubmitPlan(BaseModel):
    """Khung sườn cho đúng target_count test case."""

    cases: list[CasePlan]


@dataclass
class Rejection:
    missing: list[str]
    unsupported: str | None
    reason: str
    questions: list[str]


@dataclass
class PlanResult:
    cases: list[CasePlan] = field(default_factory=list)
    from_prompt: list[str] = field(default_factory=list)
    rejection: Rejection | None = None
    # The planner itself failed (LLM error, or no valid plan after the turns): code and message.
    failure: tuple[str, str] | None = None
    usage: dict[str, int] = field(default_factory=lambda: {"input_tokens": 0, "cached_input_tokens": 0,
                                                           "output_tokens": 0, "total_tokens": 0})


def _quoted(quote: str | None, prompt: str) -> bool:
    text = " ".join((quote or "").lower().split())
    return bool(text) and text in " ".join(prompt.lower().split())


def _kinds(snapshot: SelectedSnapshot) -> set[str]:
    return {kind for item in snapshot.catalog.vehicles if (kind := kind_of(item)) is not None}


def _form_actor_types(form: dict[str, dict], maps: list[str]) -> list[str]:
    """Actor types ticked on every map (only then is the actor given by the form)."""
    if not maps or not all((form.get(name) or {}).get("actor_types") for name in maps):
        return []
    return sorted({kind for name in maps for kind in form[name]["actor_types"]})


def facts(prompt: str, count: int, snapshots: list[SelectedSnapshot], graphs: dict[str, LaneGraph],
          form: dict[str, dict], seed: int, ego_blueprint_id: str | None) -> dict[str, Any]:
    maps = {}
    for item in snapshots:
        name = item.ref.map_name
        maps[name] = map_facts(graphs[name], _kinds(item), list(item.catalog.weather_presets))
        if any((form.get(name) or {}).values()):
            maps[name]["form"] = form[name]
    return {
        "prompt": prompt, "target_count": count, "variety_seed": seed, "ego_blueprint_id": ego_blueprint_id,
        "maps": maps,
        "behaviours": {key: {"label": info.label, "needs_adjacent_lane": info.adjacent_lane, "how": info.recipe}
                       for key, info in BEHAVIOURS.items()},
        "actor_limits": {kind: {"max_speed_kmh": limits.max_speed_kmh, "max_decel_mps2": limits.max_decel_mps2}
                         for kind, limits in LIMITS.items()},
    }


def assessment_verdict(assessment: AssessPrompt, prompt: str, form_actor_types: list[str]) -> tuple[Rejection | None, str | None]:
    """(rejection, None) for an invalid prompt; (None, problem) when the assessment itself is malformed; (None, None) ok."""
    for name, quote in (("actor_quote", assessment.actor_quote), ("situation_quote", assessment.situation_quote),
                        ("unsupported", assessment.unsupported), ("objective_quote", assessment.objective_quote),
                        ("requirement_ref", assessment.requirement_ref)):
        if quote is not None and not _quoted(quote, prompt):
            return None, f"{name}={quote!r} không phải nguyên văn trong mô tả: chỉ trích cụm từ có trong mô tả, không có thì null."
    if assessment.situation_quote is not None and not assessment.situation_behaviours:
        return None, (f"situation_quote={assessment.situation_quote!r} nhưng situation_behaviours rỗng: nêu behaviour tình "
                      "huống đó có nghĩa, hoặc situation_quote=null nếu đó chỉ là bối cảnh.")
    missing = ([] if assessment.actor_quote or form_actor_types else ["actor"]) + (
        [] if assessment.situation_quote else ["situation"])
    if missing:
        labels = {"actor": "tác nhân (xe nào gây sự cố)", "situation": "tình huống (hành động gây sự cố, ví dụ tạt đầu, phanh gấp)"}
        reason = "Mô tả chưa nêu " + " và ".join(labels[item] for item in missing) + "."
        return Rejection(missing, None, reason, assessment.questions), None
    if assessment.unsupported:
        return Rejection([], assessment.unsupported, "Hệ thống chưa dựng được yêu cầu này (mới hỗ trợ các loại xe trên làn "
                         "cùng chiều với ego).", assessment.questions), None
    return None, None


def plan_problems(plan: SubmitPlan, count: int, snapshots: list[SelectedSnapshot], graphs: dict[str, LaneGraph],
                  form: dict[str, dict], prompt: str, assessment: AssessPrompt | None = None) -> list[str]:
    """What is wrong with a submitted plan: wrong count, facts the maps do not have, open choices not spread."""
    if len(plan.cases) != count:
        return [f"Cần đúng {count} case, đang có {len(plan.cases)}."]
    by_map = {item.ref.map_name: item for item in snapshots}
    problems: list[str] = []
    for case in plan.cases:
        snapshot = by_map.get(case.map_name)
        problems += case_problems(case, graphs.get(case.map_name), _kinds(snapshot) if snapshot else set(),
                                  list(snapshot.catalog.weather_presets) if snapshot else [], form.get(case.map_name))
    fixed = assessment.fixed(prompt) if assessment is not None else {}
    if assessment is not None:
        allowed = set(assessment.situation_behaviours)
        drifted = sorted({case.behaviour for case in plan.cases} - allowed)
        if drifted:
            problems.append(f"behaviour {drifted} không đúng tình huống \"{assessment.situation_quote}\": chỉ dùng "
                            f"{sorted(allowed)}.")
    problems += _fixed_problems(plan.cases, fixed)
    if assessment is not None:
        problems += _objective_problems(plan.cases, assessment, prompt)
    if problems or count < 2:
        return problems
    locked_environment = any((form.get(name) or {}).get("environment_codes") for name in by_map)
    told = {{"ego_speed_kmh": "speed"}.get(name, name) for name in fixed}
    if locked_environment:
        told |= {"weather", "lighting"}

    def spread(dimension: str, values: list, available: int, label: str, hint: str = "") -> None:
        wanted = min(count, available)
        if dimension not in told and len(set(values)) < wanted:
            problems.append(f"Mô tả không nói {label}: {count} case phải dùng ít nhất {wanted} giá trị khác nhau "
                            f"(đang dùng {len(set(values))}: {sorted(map(str, set(values)))}).{hint}")

    used = {case.map_name for case in plan.cases}
    presets = {name for item in snapshots if item.ref.map_name in used for name in item.catalog.weather_presets
               if preset(name) is not None}
    spread("weather", [case.weather_preset for case in plan.cases], min(len(presets), 6), "thời tiết")
    spread("lighting", [case.lighting for case in plan.cases], 3, "ánh sáng",
           " lighting được khác ánh sáng gốc của preset (ví dụ HardRainNight với lighting day).")
    spread("speed", [round(case.ego_speed_kmh) for case in plan.cases], 3, "tốc độ ego")
    return problems


def _fixed_problems(cases: list[CasePlan], fixed: dict[str, Any]) -> list[str]:
    """Every case keeps the context the description states."""
    problems = []
    for case in cases:
        where = f"case {case.case_no}"
        found = preset(case.weather_preset)
        if "weather" in fixed and found is not None and not set(fixed["weather"]) <= found.conditions:
            problems.append(f"{where}: mô tả nói thời tiết {fixed['weather']} nhưng preset {case.weather_preset} chỉ có "
                            f"{sorted(found.conditions)}.")
        for name in ("lighting", "road", "side"):
            if name in fixed and getattr(case, name) != fixed[name]:
                problems.append(f"{where}: mô tả nói {name}={fixed[name]} nhưng case là {getattr(case, name)}.")
        if "ego_speed_kmh" in fixed and abs(case.ego_speed_kmh - fixed["ego_speed_kmh"]) > 10:
            problems.append(f"{where}: mô tả nói ego {fixed['ego_speed_kmh']:g} km/h nhưng case là {case.ego_speed_kmh:g}.")
    return problems


def _objective_problems(cases: list[CasePlan], assessment: AssessPrompt, prompt: str) -> list[str]:
    """Every case states its objective, keeps the one the description gives and invents no requirement id."""
    quote = assessment.objective_quote if _quoted(assessment.objective_quote, prompt) else None
    requirement = assessment.requirement_ref if _quoted(assessment.requirement_ref, prompt) else None
    problems = []
    for case in cases:
        where = f"case {case.case_no}"
        statement = " ".join(case.objective.statement.lower().split())
        if not statement:
            problems.append(f"{where}: objective.statement trống: nêu case kiểm tra ADS làm được điều gì.")
        elif quote and " ".join(quote.lower().split()) not in statement:
            problems.append(f"{where}: objective.statement phải chứa nguyên văn mục tiêu của mô tả \"{quote}\".")
        if case.objective.requirement_ref != requirement:
            problems.append(f"{where}: objective.requirement_ref phải là {requirement!r} (đúng mã mô tả nêu, không tự đặt).")
    return problems


def _ask(llm: Any, messages: list[dict[str, Any]], tool: type[BaseModel], name: str, result: PlanResult,
         session: str) -> dict[str, Any]:
    started = time.perf_counter()
    message = llm.chat(messages, [pydantic_function_tool(tool, name=name)], {"type": "function", "function": {"name": name}})
    used = getattr(llm, "last_usage", None) or {}
    for key, source in (("input_tokens", "prompt_tokens"), ("cached_input_tokens", "cached_prompt_tokens"),
                        ("output_tokens", "completion_tokens")):
        result.usage[key] += int(used.get(source, 0))
    result.usage["total_tokens"] = result.usage["input_tokens"] + result.usage["output_tokens"]
    log(session, "   planner %s trả lời sau %.1f s · token %s", name, time.perf_counter() - started, short(used))
    return message


def _answers(message: dict[str, Any], first: dict[str, Any]) -> list[dict[str, Any]]:
    """A tool message for every call of the turn: the feedback for the first, a reminder for any other."""
    other = json.dumps({"error": "Chỉ một lần gọi mỗi lượt."}, ensure_ascii=False)
    return [{"role": "tool", "tool_call_id": call["id"],
             "content": json.dumps(first, ensure_ascii=False) if index == 0 else other}
            for index, call in enumerate(message["tool_calls"])]


def _turns(llm: Any, messages: list[dict[str, Any]], tool: type[BaseModel], name: str, turns: int, result: PlanResult,
           session: str, judge) -> tuple[Any, list[str]]:
    """Ask for `tool` up to `turns` times; `judge(parsed)` returns (value, None) to stop or (None, problems) to retry."""
    problems: list[str] = []
    for turn in range(1, turns + 1):
        message = _ask(llm, messages, tool, name, result, session)
        messages.append(message)
        call = message["tool_calls"][0]
        try:
            parsed = tool.model_validate_json(call["function"]["arguments"])
        except ValidationError as exc:
            problems = [f"Tham số không hợp lệ: {exc.errors()[0]['msg']}"]
        else:
            value, problems = judge(parsed)
            if not problems:
                return value, []
        log(session, "   planner %s lượt %d chưa đạt: %s", name, turn, short(problems), level=logging.WARNING)
        messages += _answers(message, {"valid": False, "problems": problems})
    return None, problems


def assess(llm: Any, prompt: str, actor_types: list[str], result: PlanResult,
           session: str) -> tuple[tuple[AssessPrompt, Rejection | None] | None, list[str]]:
    """The assessment and its verdict, or None and the problems left after the turns."""
    assess_input = {"prompt": prompt, "form_actor_types": actor_types, "capabilities": capabilities()}
    messages = [{"role": "system", "content": ASSESS_SYSTEM},
                {"role": "user", "content": json.dumps(assess_input, ensure_ascii=False)}]

    def judge(parsed: AssessPrompt):
        rejection, problem = assessment_verdict(parsed, prompt, actor_types)
        return (parsed, rejection), ([problem] if problem else [])

    return _turns(llm, messages, AssessPrompt, ASSESS_TOOL, MAX_ASSESS_TURNS, result, session, judge)


def make_plan(llm: Any, *, session: str, prompt: str, count: int, snapshots: list[SelectedSnapshot],
              graphs: dict[str, LaneGraph], form: dict[str, dict] | None = None, seed: int = 0,
              ego_blueprint_id: str | None = None) -> PlanResult:
    form = form or {}
    result = PlanResult()
    user = facts(prompt, count, snapshots, graphs, form, seed, ego_blueprint_id)
    actor_types = _form_actor_types(form, list(user["maps"]))
    log(session, "── [planner] %d case · maps=%s", count, list(user["maps"]))
    try:
        # 1. Is the description complete?
        verdict, problems = assess(llm, prompt, actor_types, result, session)
        if verdict is None:
            result.failure = ("PLAN_FAILED", "Không đánh giá được mô tả: " + "; ".join(problems[:3]))
            return result
        assessment, rejection = verdict
        log(session, "   đánh giá: tác nhân=%r · tình huống=%r → %s", assessment.actor_quote, assessment.situation_quote,
            assessment.situation_behaviours)
        if rejection is not None:
            result.rejection = rejection
            return result

        # 2. The n cases.
        plan_input = {**user, "assessment": {"actor": assessment.actor_quote or f"form: {actor_types}",
                                             "situation": assessment.situation_quote,
                                             "situation_behaviours": assessment.situation_behaviours,
                                             "fixed": assessment.fixed(prompt),
                                             "objective_quote": assessment.objective_quote,
                                             "requirement_ref": assessment.requirement_ref}}
        messages = [{"role": "system", "content": PLAN_SYSTEM},
                    {"role": "user", "content": json.dumps(plan_input, ensure_ascii=False)}]

        def judge_plan(parsed: SubmitPlan):
            parsed.cases = [case.model_copy(update={"case_no": index + 1}) for index, case in enumerate(parsed.cases)]
            return parsed, plan_problems(parsed, count, snapshots, graphs, form, prompt, assessment)

        plan, problems = _turns(llm, messages, SubmitPlan, PLAN_TOOL, MAX_PLAN_TURNS, result, session, judge_plan)
    except LLMCallError as exc:
        result.failure = (exc.code, str(exc))
        return result
    if plan is None:
        result.failure = ("PLAN_FAILED", "Không lập được khung test case hợp lệ: " + "; ".join(problems[:5]))
        return result
    log(session, "   ✓ khung %d case: %s", count, short([case.title for case in plan.cases]))
    result.cases = plan.cases
    result.from_prompt = ["actor", "situation", *sorted(assessment.fixed(prompt))] + (
        ["objective"] if _quoted(assessment.objective_quote, prompt) else [])
    return result
