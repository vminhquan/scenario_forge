from __future__ import annotations

import json

from app.graph import MAX_LLM_TURNS
from app.llm.client import LLMCallError
from app.llm.planner import ASSESS_TOOL, PLAN_TOOL
from app.llm.tools import SUBMIT_TOOL
from app.service import generate
from test_service import FAR, PLAN, READS, VALID, WRONG_LANE, FakeBackend, ScriptedLLM, request
from world import snapshot

ASSESSED = {"actor_quote": "Xe máy", "situation_quote": "tạt đầu", "situation_behaviours": ["cut_in"], "unsupported": None,
            "questions": [], "weather_quote": None, "weather": [], "lighting_quote": None, "lighting": None,
            "road_quote": None, "road": None, "side_quote": None, "side": None, "speed_quote": None, "ego_speed_kmh": None,
            "outcome_quote": None, "expected": None, "objective_quote": None, "requirement_ref": None}
SAVE_TO = {"project_id": 3, "user_id": 8, "prompt": "Xe máy tạt đầu ô tô", "request_hash": "h"}


def tool_answers(llm: ScriptedLLM, turn: int) -> list[dict]:
    """Tool results the LLM saw at the start of `turn` (1-based), parsed."""
    messages = llm.sent[turn - 1]["messages"]
    tail = []
    for message in reversed(messages):
        if message["role"] != "tool":
            break
        tail.insert(0, json.loads(message["content"]))
    return tail


def test_reads_in_parallel_then_submits_builds_and_saves() -> None:
    llm, backend = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend()
    result = generate(request(save_to=SAVE_TO), llm, backend)
    assert result.status == "completed" and len(result.scenarios) == 1
    scenario = result.scenarios[0]
    assert scenario.generation_id == 99 and "<OpenSCENARIO>" in scenario.xosc
    assert scenario.plan.ego.blueprint_id == "vehicle.tesla.model3" and scenario.plan.environment.weather_preset == "ClearNoon"
    assert scenario.site_id == "1:-1:20" and scenario.plan.metrics["min_ttc_s"] <= 3
    # Both map questions of turn 1 were answered from the lane graph.
    found, around = tool_answers(llm, 2)
    assert found["total_matching"] > 0 and all(item["right_lane_continues_m"] >= 60 for item in found["starts"])
    assert around["location"]["road_id"] == 1 and any(row["lanes_right"] == 1 for row in around["profile"])
    saved = backend.saved[0]
    assert saved["save_to"] == SAVE_TO and saved["snapshot_id"] == 1 and saved["model_name"] == "test-llm"
    assert saved["scenario"]["xosc_sha256"] == scenario.xosc_sha256
    # The planner's frame (test scenario + objective) travels with the saved scenario.
    assert saved["scenario"]["case_plan"]["objective"]["category"] == "SOTIF"


def test_without_save_to_the_scenario_is_only_returned() -> None:
    backend = FakeBackend()
    result = generate(request(), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), backend)
    assert result.status == "completed" and result.scenarios[0].generation_id is None and backend.saved == []


def test_numbers_only_failures_are_tuned_by_simulation() -> None:
    # FAR merges 250 m ahead: only numbers are wrong, so the system tunes them instead of spending LLM attempts.
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, FAR)]])
    result = generate(request(), llm, FakeBackend())
    assert result.status == "completed" and len(llm.sent) == 2
    tuning = result.scenarios[0].plan.tuning
    assert tuning and tuning[0].startswith("CUT_IN_TOO_FAR: moto1 xuất phát ds_m=")
    # The structure stays the LLM's: same actor, same lane, same manoeuvre.
    plan = result.scenarios[0].plan
    assert [actor.id for actor in plan.actors] == ["moto1"] and plan.actions[0].type == "lane_change"


def test_a_wrong_structure_goes_back_to_the_llm() -> None:
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, WRONG_LANE)], [(SUBMIT_TOOL, VALID)]])
    result = generate(request(), llm, FakeBackend())
    assert result.status == "completed" and len(llm.sent) == 3
    [feedback] = tool_answers(llm, 3)
    assert [issue["code"] for issue in feedback["issues"]] == ["NO_INCIDENT", "PLAN_BEHAVIOUR_MISMATCH"]


def test_facts_missing_from_the_catalog_are_reported_back() -> None:
    wrong = {**VALID, "ego": {**VALID["ego"], "blueprint_id": "vehicle.audi.a2"},
             "actors": [{**VALID["actors"][0], "blueprint_id": "vehicle.made.up"}]}
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, wrong)], [(SUBMIT_TOOL, VALID)]])
    assert generate(request(), llm, FakeBackend()).status == "completed"
    codes = {issue["code"] for issue in tool_answers(llm, 3)[0]["issues"]}
    assert codes == {"UNKNOWN_BLUEPRINT", "EGO_LOCKED"}


def test_after_the_attempts_the_system_builds_the_planned_case_itself() -> None:
    llm = ScriptedLLM([[(SUBMIT_TOOL, WRONG_LANE)]] * 5)
    result = generate(request(), llm, FakeBackend())
    assert result.status == "completed" and len(llm.sent) == 5
    plan = result.scenarios[0].plan
    assert plan.tuning[0].startswith("FALLBACK: hệ thống tự dựng theo case_plan (cut_in)")
    # What the case plan fixed: a motorcycle merging from the next lane in front of the ego; the passive ego collides.
    assert [actor.kind for actor in plan.actors] == ["motorcycle"] and plan.actions[0].type == "lane_change"
    assert plan.metrics["collision"] is True


def test_the_run_fails_when_the_map_cannot_host_the_plan_either() -> None:
    # One lane per direction: no place for a cut-in, neither for the LLM nor for the default structure.
    llm = ScriptedLLM([[(SUBMIT_TOOL, WRONG_LANE)]] * 5)
    result = generate(request(selected_snapshots=[snapshot("Town01", 7, presets=["ClearNoon"], single_lane=True)]), llm,
                      FakeBackend())
    assert result.status == "failed" and result.map_failures[0].code == "NO_VALID_PLAN"
    assert "NO_SUCH_LANE" in result.map_failures[0].message


def test_the_last_turn_must_submit() -> None:
    llm = ScriptedLLM([[READS[1]]] * (MAX_LLM_TURNS - 1))
    result = generate(request(), llm, FakeBackend())
    assert result.status == "completed" and len(llm.sent) == MAX_LLM_TURNS
    assert llm.sent[-1]["tool_choice"] == {"type": "function", "function": {"name": SUBMIT_TOOL}}
    assert all(item["tool_choice"] == "required" for item in llm.sent[:-1])


def test_llm_error_and_save_error_fail_the_run() -> None:
    class Broken(ScriptedLLM):
        def chat(self, messages, tools, tool_choice="required"):
            raise LLMCallError("LLM_EMPTY_RESPONSE", "Không có dữ liệu.")

    assert generate(request(), Broken([]), FakeBackend()).map_failures[0].code == "LLM_EMPTY_RESPONSE"
    result = generate(request(save_to=SAVE_TO), ScriptedLLM([[(SUBMIT_TOOL, VALID)]]), FakeBackend(save_error=True))
    assert result.status == "failed" and result.scenarios == [] and result.map_failures[0].code == "SAVE_FAILED"


def test_two_submits_in_one_turn_answer_every_call() -> None:
    llm = ScriptedLLM([[(SUBMIT_TOOL, VALID), (SUBMIT_TOOL, VALID)]])
    result = generate(request(), llm, FakeBackend())
    assert result.status == "completed"


def test_the_first_message_carries_the_plan_the_limits_and_the_vehicles_it_needs() -> None:
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]])
    generate(request(), llm, FakeBackend())
    facts = json.loads(llm.sent[0]["messages"][1]["content"])
    assert facts["case_plan"] == PLAN and "làn kề" in facts["behaviour_recipe"]
    assert {item["kind"] for item in facts["catalog"]["vehicles"]} == {"motorcycle"}  # the kinds the plan uses
    assert [item["id"] for item in facts["catalog"]["ego"]] == ["vehicle.tesla.model3"]  # the locked ego only
    assert facts["actor_limits"]["truck"]["min_lane_change_s"] == 2.9
    # The composing LLM is offered map questions and the submit only: rejecting is the planner's.
    assert llm.sent[0]["tools"] == ["find_locations", "describe_location", SUBMIT_TOOL]


def test_without_a_plan_the_planner_writes_one_first() -> None:
    plan = {"cases": [PLAN]}
    llm = ScriptedLLM([[(ASSESS_TOOL, ASSESSED)], [(PLAN_TOOL, plan)], READS, [(SUBMIT_TOOL, VALID)]])
    result = generate(request(case_plan=None), llm, FakeBackend())
    assert result.status == "completed" and len(llm.sent) == 4
    composing = json.loads(llm.sent[2]["messages"][1]["content"])
    assert composing["case_plan"]["behaviour"] == "cut_in"


def test_a_prompt_without_a_situation_is_rejected_by_the_planner() -> None:
    questions = ["Xe máy gây ra tình huống gì (tạt đầu, phanh gấp...)?"]
    assessed = {**ASSESSED, "actor_quote": "xe máy", "situation_quote": None, "situation_behaviours": [], "questions": questions}
    llm = ScriptedLLM([[(ASSESS_TOOL, assessed)]])
    result = generate(request(prompt="xe máy trên đường cao tốc", case_plan=None), llm, FakeBackend())
    assert result.status == "needs_clarification" and len(llm.sent) == 1
    assert result.map_failures[0].code == "PROMPT_INCOMPLETE" and "tình huống" in result.map_failures[0].message
    assert result.clarification_questions == questions


def test_usage_is_summed_across_llm_turns() -> None:
    class MeteredLLM(ScriptedLLM):
        def chat(self, messages, tools, tool_choice="required"):
            self.last_usage = {"prompt_tokens": 100 * (len(self.sent) + 1), "cached_prompt_tokens": 50,
                               "completion_tokens": 20}
            return super().chat(messages, tools, tool_choice)

    result = generate(request(), MeteredLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend())
    # Two composing turns (100 + 200) and the danger rating of the kept case (300).
    assert result.usage == {"input_tokens": 600, "cached_input_tokens": 150, "output_tokens": 60, "total_tokens": 660}


def test_a_kept_case_is_rated_by_the_llm_from_what_was_measured() -> None:
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]], rating={"level": "CRITICAL", "reason": "Vào làn khi TTC 0.6 s."})
    result = generate(request(), llm, FakeBackend())
    plan = result.scenarios[0].plan
    assert plan.danger_level == "CRITICAL" and plan.danger_reason == "Vào làn khi TTC 0.6 s."
    [facts] = llm.rated
    assert facts["behaviour"]["key"] == "cut_in" and facts["critical_actor"]["kind"] == "motorcycle"
    assert facts["measured"]["min_ttc_s"] == plan.metrics["min_ttc_s"] and facts["environment"]["lighting"] == "day"
    # A failed rating keeps the case, unrated.
    broken = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]], rating={"level": "EXTREME", "reason": "?"})
    plan = generate(request(), broken, FakeBackend()).scenarios[0].plan
    assert plan.danger_level is None
