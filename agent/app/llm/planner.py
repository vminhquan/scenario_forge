"""Planner đứng trước vòng lặp soạn scenario: mô tả đã đủ chưa, và nó sinh ra những test case nào?

1. assess_prompt (mỗi session một bước LLM hẹp): trích actor và tình huống từ mô tả, nêu các loại actor và behaviour
   mà chúng mang nghĩa, cùng bối cảnh mà mô tả nêu. Mô tả chỉ hợp lệ khi cả hai trích dẫn thật sự có trong mô tả và
   tình huống mang nghĩa ít nhất một behaviour (bối cảnh như loại đường, tốc độ hay thời tiết không bao giờ bắt buộc).
   Nếu không, run dừng lại và báo phần còn thiếu.
2. Các case, do code sinh (app.scenario.coverage): một bảng pairwise trên các họ mà những behaviour và loại actor đó
   tạo ra trên các map đã chọn, thời tiết, ánh sáng, dải tốc độ và các mức độ khó. Những gì mô tả nêu hoặc form đánh
   dấu được giữ cố định cho mọi case.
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
from app.scenario import coverage
from app.scenario.lanes import LaneGraph
from app.scenario.plan import CUT_IN_FAMILY, OCCLUDER_KINDS, ActorKind, Behaviour, CasePlan, Lighting, Road
from openai import pydantic_function_tool
from pydantic import BaseModel, Field, ValidationError

ASSESS_TOOL = "assess_prompt"
MAX_ASSESS_TURNS = 3

ASSESS_SYSTEM = """You check a user's description of one test case for a generator of driving test scenarios in CARLA.
The vehicle under test is the ego. Call assess_prompt exactly once. Only assess; do not plan.

Input: `prompt` (the user's description, in any language), `form_actor_types` (actor kinds ticked on the form; may be
empty) and `capabilities` (what the system can build).

1. Every *_quote field and requirement_ref is a span copied verbatim from `prompt` (same language, same words), or
   null when the prompt does not state it. Never translate, paraphrase or invent a quote: the system checks each one.
2. actor_quote: the words naming the road user that causes the incident. Another road user the prompt names only to
   hide, reveal or surround it is not the actor. A non-empty form_actor_types also gives the actor; then actor_quote
   may be null. actor_kinds: every key of capabilities.actor_kinds the actor_quote can mean, by its key or its
   also_called words (several when the words fit several); [] without an actor_quote or when no kind fits.
3. situation_quote: the words naming the ACTION of that road user that creates the hazard for the ego (a manoeuvre,
   a speed change, stopping). Place, time, speed, weather and adjectives such as "dangerous" are context, not a
   situation.
4. situation_behaviours: every key of capabilities.behaviours whose label, also_called words or how match the
   situation (several when the words fit several). [] when there is no situation or when no behaviour fits.
   occluder_quote: the words naming another road user that hides the actor from the ego or moves out of the way to
   reveal it (a large vehicle in the next lane, one parked at the roadside, the one ahead that changes lane); null when
   there is none. It is never the actor. occluder_kinds: the keys of capabilities.actor_kinds it can mean. With an
   occluder, situation_behaviours are only the behaviours where another vehicle hides the actor or reveals it.
5. unsupported: the verbatim span of any part of the prompt that the capabilities cannot build (a road user that is not
   in actor_kinds, a placement outside capabilities.placement, an action no behaviour covers, an object or condition
   not listed); an actor_quote no kind fits and a situation_quote no behaviour fits are such spans. Report it even
   when the rest is buildable, and never swap it for something close. Null otherwise.
6. Context is never required. State a context value only together with its quote, otherwise both null (weather []):
   weather from capabilities.weather_conditions, lighting from capabilities.lighting, road from capabilities.roads,
   side = where the actor appears relative to the ego, ego_speed_kmh = the ego's own speed, gap_m = the distance
   between the ego and that road user (in metres), actor_speed_kmh = that road user's own speed.
7. scene_quote: the words naming other road users around that take no part in the incident (capabilities.background):
   vehicles parked along the road, people standing on the pavement, a crowd. Not the vehicle that hides or reveals the
   actor (that is part of the situation), and nothing the prompt does not name: a place such as a residential area
   alone is not a scene. parked_vehicles and bystanders: the numbers it states; without a number 8 for words meaning
   many or crowded, else 3; 0 for the one it does not name; both null without scene_quote. Moving crowds or other
   actors that act are unsupported.
8. objective_quote: what the user wants to test in the driving system. requirement_ref: a requirement id or name the
   prompt cites.
9. questions: when the actor or the situation is missing, 1-2 short questions in the language of the prompt that ask
   for exactly the missing part; otherwise [].
Infer nothing the prompt does not say. When the prompt is ambiguous or contradicts itself, quote only what it states."""

# Cách đọc từng case bị che khuất, dùng làm phản hồi khi bản đánh giá bỏ sót nó.
OCCLUDED_HOW = ("người đi bộ bị xe đỗ che rồi lao ra: occluded_pedestrian (actor = người đi bộ, occluder = xe đỗ); xe ở làn "
                "bên bị xe lớn che rồi chuyển vào làn ego: occluded_cut_in (actor = xe chuyển làn, occluder = xe lớn); xe "
                "phía trước chuyển làn làm lộ xe đứng yên hoặc chạy chậm: cut_out_reveal (actor = xe đứng yên/chạy chậm, "
                "occluder = xe chuyển làn)")

# Từ cho biết một người tham gia giao thông bị che hoặc lộ ra: khi đó mô tả là case bị che khuất, dù LLM đọc thế nào.
OCCLUSION_WORDS = ("khuất", "để lộ", "lộ ra", "hidden", "occlud", "reveal")
REVEAL_WORDS = ("để lộ", "lộ ra", "reveal")

QUOTE = "Verbatim span of the prompt stating {}; null when the prompt does not state it."


class AssessPrompt(BaseModel):
    """Assessment of the description: actor, situation (and the behaviours it means), what cannot be built, context."""

    actor_quote: str | None = Field(description=QUOTE.format("the road user that causes the incident"))
    actor_kinds: list[ActorKind] = Field(description="Keys of capabilities.actor_kinds the actor_quote can mean; [] "
                                                      "without an actor_quote.")
    situation_quote: str | None = Field(description=QUOTE.format("the action of that road user that creates the hazard"))
    situation_behaviours: list[Behaviour] = Field(description="Keys of capabilities.behaviours the situation means; [] "
                                                              "when there is no situation.")
    occluder_quote: str | None = Field(description=QUOTE.format(
        "another road user that hides the actor from the ego or moves away to reveal it"))
    occluder_kinds: list[ActorKind] = Field(description="Keys of capabilities.actor_kinds the occluder_quote can mean; [] "
                                                        "without an occluder_quote.")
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
    gap_quote: str | None = Field(description=QUOTE.format("the distance between the ego and that road user"))
    gap_m: float | None
    actor_speed_quote: str | None = Field(description=QUOTE.format("that road user's own speed"))
    actor_speed_kmh: float | None
    scene_quote: str | None = Field(description=QUOTE.format("road users around that take no part in the incident"))
    parked_vehicles: int | None = Field(description="Vehicles parked at the roadside the scene_quote means; null "
                                                    "without scene_quote.")
    bystanders: int | None = Field(description="People standing around the scene_quote means; null without scene_quote.")
    objective_quote: str | None = Field(description=QUOTE.format("what the user wants to test in the driving system"))
    requirement_ref: str | None = Field(description=QUOTE.format("a requirement id or name (e.g. REQ-AEB-01)"))

    def fixed(self, prompt: str) -> dict[str, Any]:
        """Bối cảnh mà mô tả thật sự nêu (trích dẫn của nó có trong mô tả), dưới dạng giá trị giữ cố định cho mọi case."""
        values = {"weather": (self.weather_quote, self.weather or None), "lighting": (self.lighting_quote, self.lighting),
                  "road": (self.road_quote, self.road), "side": (self.side_quote, self.side),
                  "ego_speed_kmh": (self.speed_quote, self.ego_speed_kmh),
                  "hazard_gap_m": (self.gap_quote, self.gap_m),
                  "critical_speed_kmh": (self.actor_speed_quote, self.actor_speed_kmh),
                  "parked_vehicles": (self.scene_quote, self.parked_vehicles or None),
                  "bystanders": (self.scene_quote, self.bystanders or None)}
        return {name: value for name, (quote, value) in values.items() if value is not None and _quoted(quote, prompt)}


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
    # Chính planner thất bại (lỗi LLM, hết lượt mà chưa có đánh giá hợp lệ, không map nào dựng được case nào).
    failure: tuple[str, str] | None = None
    usage: dict[str, int] = field(default_factory=lambda: {"input_tokens": 0, "cached_input_tokens": 0,
                                                           "output_tokens": 0, "total_tokens": 0})


def _normal(text: str | None) -> str:
    """Chữ thường, gộp mọi khoảng trắng thành một dấu cách."""
    return " ".join((text or "").lower().split())


def _quoted(quote: str | None, prompt: str) -> bool:
    text = _normal(quote)
    return bool(text) and text in _normal(prompt)


def _form_actor_types(form: dict[str, dict], maps: list[str]) -> list[str]:
    """Các loại actor được đánh dấu trên mọi map (chỉ khi đó form mới cho biết actor)."""
    if not maps or not all((form.get(name) or {}).get("actor_types") for name in maps):
        return []
    return sorted({kind for name in maps for kind in form[name]["actor_types"]})


def _occluder_problem(assessment: AssessPrompt) -> str | None:
    """Mọi cách đọc sai người/xe che hoặc làm lộ actor (lấy từ chỉ việc che thay cho chiếc xe, nhầm nó là actor, loại
    không khớp gì, behaviour không có occluder), báo cùng lúc vì LLM sửa đúng những gì được nói. Không sai thì None."""
    occluder = _normal(assessment.occluder_quote)
    actor = _normal(assessment.actor_quote)
    problems = []
    if any(word in occluder for word in OCCLUSION_WORDS):
        # Đã gặp thực tế: occluder_quote='khuất', còn chiếc xe tải che xe máy lại bị giữ làm actor.
        problems.append(f"occluder_quote={assessment.occluder_quote!r} là từ chỉ việc che/làm lộ: occluder_quote phải là "
                        "cụm từ nêu chính chiếc xe che khuất hoặc tránh ra để lộ tác nhân")
    if actor and (actor in occluder or occluder in actor):
        problems.append(f"occluder_quote={assessment.occluder_quote!r} trùng actor_quote={assessment.actor_quote!r}: "
                        "actor_quote là xe/người gây sự cố, occluder_quote là xe khác che khuất hoặc tránh ra để lộ nó")
    if not assessment.occluder_kinds and not assessment.unsupported:
        problems.append(f"occluder_quote={assessment.occluder_quote!r} nhưng occluder_kinds rỗng: nêu loại xe cụm từ đó "
                        "có nghĩa, hoặc chép cụm từ vào unsupported nếu không loại nào đúng")
    if assessment.situation_quote and not set(assessment.situation_behaviours) & set(OCCLUDER_KINDS):
        problems.append(f"có occluder_quote={assessment.occluder_quote!r} nhưng situation_behaviours="
                        f"{assessment.situation_behaviours} không có tình huống bị che khuất")
    return "; ".join(problems) + f". {OCCLUDED_HOW}." if problems else None


def _occluded(assessment: AssessPrompt, prompt: str) -> AssessPrompt:
    """Behaviour bị che khuất mà một occluder đọc đúng mang nghĩa, khi LLM vẫn giữ behaviour thường (đã gặp thực tế:
    đứa trẻ bị che bị đọc thành pedestrian_crossing ba lần): người đi bộ bước ra từ sau occluder; xe mà occluder tránh
    ra thì bị lộ ra; cut-in đi ra từ sau occluder."""
    occluder = _normal(assessment.occluder_quote)
    actor = _normal(assessment.actor_quote)
    chosen = set(assessment.situation_behaviours)
    if (not occluder or not assessment.occluder_kinds or chosen & set(OCCLUDER_KINDS)
            or any(word in occluder for word in OCCLUSION_WORDS) or (actor and (actor in occluder or occluder in actor))):
        return assessment
    if assessment.actor_kinds and set(assessment.actor_kinds) == {"pedestrian"}:
        wanted = "occluded_pedestrian"
    elif any(word in prompt.lower() for word in REVEAL_WORDS):
        wanted = "cut_out_reveal"
    elif chosen & CUT_IN_FAMILY:
        wanted = "occluded_cut_in"
    else:
        return assessment
    return assessment.model_copy(update={"situation_behaviours": [wanted]})


def assessment_verdict(assessment: AssessPrompt, prompt: str, form_actor_types: list[str]) -> tuple[Rejection | None, str | None]:
    """(rejection, None) khi prompt không hợp lệ; (None, problem) khi chính bản đánh giá sai dạng; (None, None) khi ổn."""
    for name, quote in (("actor_quote", assessment.actor_quote), ("situation_quote", assessment.situation_quote),
                        ("occluder_quote", assessment.occluder_quote),
                        ("unsupported", assessment.unsupported), ("objective_quote", assessment.objective_quote),
                        ("scene_quote", assessment.scene_quote),
                        ("requirement_ref", assessment.requirement_ref)):
        if quote is not None and not _quoted(quote, prompt):
            return None, f"{name}={quote!r} không phải nguyên văn trong mô tả: chỉ trích cụm từ có trong mô tả, không có thì null."
    # Trích dẫn không khớp gì là thứ hệ thống không dựng được: phải báo vào unsupported.
    if assessment.actor_quote is not None and not assessment.actor_kinds and not assessment.unsupported:
        return None, (f"actor_quote={assessment.actor_quote!r} nhưng actor_kinds rỗng: nêu loại xe cụm từ đó có nghĩa (xem "
                      "also_called), hoặc chép cụm từ vào unsupported nếu không loại nào đúng, hoặc actor_quote=null nếu "
                      "đó không phải tác nhân.")
    if assessment.situation_quote is not None and not assessment.situation_behaviours and not assessment.unsupported:
        return None, (f"situation_quote={assessment.situation_quote!r} nhưng situation_behaviours rỗng: nêu behaviour tình "
                      "huống đó có nghĩa (xem also_called), hoặc chép cụm từ vào unsupported nếu không behaviour nào "
                      "đúng, hoặc situation_quote=null nếu đó chỉ là bối cảnh.")
    if assessment.occluder_quote is not None:
        problem = _occluder_problem(assessment)
        if problem:
            return None, problem
    said = next((word for word in OCCLUSION_WORDS if word in prompt.lower()), None)
    if said and assessment.situation_quote and not set(assessment.situation_behaviours) & set(OCCLUDER_KINDS):
        # Đã gặp thực tế: xe tải che xe máy bị đọc thành actor, và occluder bị bỏ mất ở lần thử lại.
        return None, (f"mô tả nói có thứ bị che khuất hoặc lộ ra ({said!r}) nhưng situation_behaviours="
                      f"{assessment.situation_behaviours}: {OCCLUDED_HOW}.")
    missing = ([] if assessment.actor_quote or form_actor_types else ["actor"]) + (
        [] if assessment.situation_quote else ["situation"])
    if missing:
        labels = {"actor": "tác nhân (xe nào gây sự cố)", "situation": "tình huống (hành động gây sự cố, ví dụ tạt đầu, phanh gấp)"}
        reason = "Mô tả chưa nêu " + " và ".join(labels[item] for item in missing) + "."
        return Rejection(missing, None, reason, assessment.questions), None
    if assessment.unsupported:
        return Rejection([], assessment.unsupported, "Hệ thống chưa dựng được yêu cầu này (mới hỗ trợ xe trên làn cùng chiều "
                         "với ego và người đi bộ băng qua đường).", assessment.questions), None
    return None, None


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
    """Một tool message cho mỗi call trong lượt: phản hồi cho call đầu, lời nhắc cho các call còn lại."""
    other = json.dumps({"error": "Chỉ một lần gọi mỗi lượt."}, ensure_ascii=False)
    return [{"role": "tool", "tool_call_id": call["id"],
             "content": json.dumps(first, ensure_ascii=False) if index == 0 else other}
            for index, call in enumerate(message["tool_calls"])]


def _turns(llm: Any, messages: list[dict[str, Any]], tool: type[BaseModel], name: str, turns: int, result: PlanResult,
           session: str, judge) -> tuple[Any, list[str]]:
    """Hỏi `tool` tối đa `turns` lần. `judge(parsed)` trả (value, None) để dừng hoặc (None, problems) để thử lại."""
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
    """Bản đánh giá và kết luận của nó, hoặc None cùng các vấn đề còn lại sau khi hết lượt."""
    assess_input = {"prompt": prompt, "form_actor_types": actor_types, "capabilities": capabilities()}
    messages = [{"role": "system", "content": ASSESS_SYSTEM},
                {"role": "user", "content": json.dumps(assess_input, ensure_ascii=False)}]

    def judge(parsed: AssessPrompt):
        parsed = _occluded(parsed, prompt)
        rejection, problem = assessment_verdict(parsed, prompt, actor_types)
        return (parsed, rejection), ([problem] if problem else [])

    return _turns(llm, messages, AssessPrompt, ASSESS_TOOL, MAX_ASSESS_TURNS, result, session, judge)


def plan_cases(llm: Any, *, session: str, prompt: str, snapshots: list[SelectedSnapshot],
               graphs: dict[str, LaneGraph], form: dict[str, dict] | None = None, levels: list[str] | None = None,
               seed: int = 0) -> PlanResult:
    form = form or {}
    result = PlanResult()
    maps = [item.ref.map_name for item in snapshots]
    actor_types = _form_actor_types(form, maps)
    log(session, "── [planner] maps=%s · độ khó=%s", maps, levels)
    try:
        verdict, problems = assess(llm, prompt, actor_types, result, session)
    except LLMCallError as exc:
        result.failure = (exc.code, str(exc))
        return result
    if verdict is None:
        result.failure = ("PLAN_FAILED", "Không đánh giá được mô tả: " + "; ".join(problems[:3]))
        return result
    assessment, rejection = verdict
    log(session, "   đánh giá: tác nhân=%r %s · tình huống=%r → %s · che/làm lộ=%r %s", assessment.actor_quote,
        assessment.actor_kinds, assessment.situation_quote, assessment.situation_behaviours, assessment.occluder_quote,
        assessment.occluder_kinds)
    if rejection is not None:
        result.rejection = rejection
        return result
    fixed = assessment.fixed(prompt)
    objective = assessment.objective_quote if _quoted(assessment.objective_quote, prompt) else None
    behaviours = list(assessment.situation_behaviours)
    if assessment.occluder_quote or set(behaviours) & set(OCCLUDER_KINDS):
        # Có người/xe che hoặc làm lộ actor: chỉ các behaviour có occluder mới khớp mô tả (đã gặp thực tế: dựng
        # cut-in thường cho "xe phía trước chuyển làn để lộ một xe chết máy").
        behaviours = [item for item in behaviours if item in OCCLUDER_KINDS]
    result.cases = coverage.cases(
        behaviours=behaviours, actor_kinds=list(assessment.actor_kinds), fixed=fixed,
        occluder_kinds=list(assessment.occluder_kinds) or None,
        objective_quote=objective,
        requirement_ref=assessment.requirement_ref if _quoted(assessment.requirement_ref, prompt) else None,
        snapshots=snapshots, graphs=graphs, form=form, levels=levels, seed=seed)
    if not result.cases:
        result.failure = ("NO_BUILDABLE_CASE", "Các map đã chọn không dựng được tình huống này với loại xe, loại đường, "
                          "thời tiết và môi trường đã chọn: đổi map hoặc bỏ bớt lựa chọn.")
        return result
    log(session, "   ✓ %d case (pairwise): %s", len(result.cases), short([case.title for case in result.cases]))
    result.from_prompt = ["actor", "situation", *sorted(fixed)] + (["objective"] if objective else [])
    return result
