"""The planner in front of the composing loop: is the description complete, and which test cases does it make?

1. assess_prompt (one narrow LLM step per session): quote the actor and the situation from the description, name the
   actor kinds and behaviours they mean and the context it states. The description is valid only when both quotes are
   really in it and the situation means at least one behaviour (context such as the road, the speed or the weather is
   never required). Otherwise the run stops with what is missing.
2. The cases, by code (app.scenario.coverage): a pairwise table over the families those behaviours and actor kinds
   make on the picked maps, the weather, the lighting, the speed band and the difficulty levels; what the description
   states or the form ticks holds every case.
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

# How each occluded case reads, for the feedback on an assessment that misses it.
OCCLUDED_HOW = ("người đi bộ bị xe đỗ che rồi lao ra: occluded_pedestrian (actor = người đi bộ, occluder = xe đỗ); xe ở làn "
                "bên bị xe lớn che rồi chuyển vào làn ego: occluded_cut_in (actor = xe chuyển làn, occluder = xe lớn); xe "
                "phía trước chuyển làn làm lộ xe đứng yên hoặc chạy chậm: cut_out_reveal (actor = xe đứng yên/chạy chậm, "
                "occluder = xe chuyển làn)")

# Words that say a road user is hidden or revealed: the description is then an occluded case, whatever the LLM reads.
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
        """The context the description really states (its quote is in the description), as values to hold every case to."""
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
    # The planner itself failed (LLM error, no valid assessment after the turns, no case the maps can host).
    failure: tuple[str, str] | None = None
    usage: dict[str, int] = field(default_factory=lambda: {"input_tokens": 0, "cached_input_tokens": 0,
                                                           "output_tokens": 0, "total_tokens": 0})


def _quoted(quote: str | None, prompt: str) -> bool:
    text = " ".join((quote or "").lower().split())
    return bool(text) and text in " ".join(prompt.lower().split())


def _form_actor_types(form: dict[str, dict], maps: list[str]) -> list[str]:
    """Actor types ticked on every map (only then is the actor given by the form)."""
    if not maps or not all((form.get(name) or {}).get("actor_types") for name in maps):
        return []
    return sorted({kind for name in maps for kind in form[name]["actor_types"]})


def _occluder_problem(assessment: AssessPrompt) -> str | None:
    """Every way the road user that hides or reveals the actor is read wrong (an occlusion word for a vehicle, taken
    for the actor, a kind nothing fits, a behaviour without one), all at once: the LLM fixes what it is told; or None."""
    occluder = " ".join(assessment.occluder_quote.lower().split())
    actor = " ".join((assessment.actor_quote or "").lower().split())
    problems = []
    if any(word in occluder for word in OCCLUSION_WORDS):
        # Seen live: occluder_quote='khuất', the truck that hides the motorcycle kept as the actor.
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
    """The occluded behaviour a well-read occluder means, when the LLM kept a plain one (seen live: a hidden child read
    as pedestrian_crossing three times): a pedestrian steps out from behind it; a vehicle it moves away from is
    revealed; a cut-in comes out from behind it."""
    occluder = " ".join((assessment.occluder_quote or "").lower().split())
    actor = " ".join((assessment.actor_quote or "").lower().split())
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
    """(rejection, None) for an invalid prompt; (None, problem) when the assessment itself is malformed; (None, None) ok."""
    for name, quote in (("actor_quote", assessment.actor_quote), ("situation_quote", assessment.situation_quote),
                        ("occluder_quote", assessment.occluder_quote),
                        ("unsupported", assessment.unsupported), ("objective_quote", assessment.objective_quote),
                        ("scene_quote", assessment.scene_quote),
                        ("requirement_ref", assessment.requirement_ref)):
        if quote is not None and not _quoted(quote, prompt):
            return None, f"{name}={quote!r} không phải nguyên văn trong mô tả: chỉ trích cụm từ có trong mô tả, không có thì null."
    # A quote nothing fits is something the system cannot build: it must be reported as unsupported.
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
        # Seen live: the truck hiding a motorcycle read as the actor, with the occluder dropped on the retry.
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
        parsed = _occluded(parsed, prompt)
        rejection, problem = assessment_verdict(parsed, prompt, actor_types)
        return (parsed, rejection), ([problem] if problem else [])

    return _turns(llm, messages, AssessPrompt, ASSESS_TOOL, MAX_ASSESS_TURNS, result, session, judge)


def plan_cases(llm: Any, *, session: str, prompt: str, snapshots: list[SelectedSnapshot],
               graphs: dict[str, LaneGraph], form: dict[str, dict] | None = None, levels: list[str] | None = None,
               seed: int = 0) -> PlanResult:
    form = form or {}
    result = PlanResult()
    actor_types = _form_actor_types(form, [item.ref.map_name for item in snapshots])
    log(session, "── [planner] maps=%s · độ khó=%s", [item.ref.map_name for item in snapshots], levels)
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
        # A road user hides or reveals the actor: only the behaviours with one match the description (seen live: a
        # plain cut-in built for "the car ahead changes lane to reveal a broken-down car").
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
