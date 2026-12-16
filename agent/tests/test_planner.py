from __future__ import annotations

import json

from app.contracts import BuilderRunRequest
from app.llm.planner import (
    ASSESS_TOOL, PLAN_TOOL, AssessPrompt, SubmitPlan, assessment_verdict, facts, make_plan, plan_problems,
)
from app.llm.tools import SUBMIT_TOOL
from app.scenario.lanes import LaneGraph
from app.service import run_builder
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_service import PLAN, VALID, FakeBackend, ScriptedLLM
from world import snapshot

PRESETS = ["ClearNoon", "HardRainNight", "WetSunset"]
TOWN01 = snapshot("Town01", 1, presets=PRESETS)
SINGLE = snapshot("Town02", 2, presets=PRESETS, single_lane=True)
GRAPHS = {"Town01": LaneGraph(TOWN01.catalog), "Town02": LaneGraph(SINGLE.catalog)}
WEATHER = [("ClearNoon", "day"), ("HardRainNight", "night"), ("WetSunset", "sunset")]
NO_CONTEXT = {"weather_quote": None, "weather": [], "lighting_quote": None, "lighting": None, "road_quote": None, "road": None,
              "side_quote": None, "side": None, "speed_quote": None, "ego_speed_kmh": None, "objective_quote": None,
              "requirement_ref": None}


def cases(count: int, **changes) -> list[dict]:
    return [{**PLAN, "case_no": index + 1, "weather_preset": WEATHER[index % 3][0], "lighting": WEATHER[index % 3][1],
             "ego_speed_kmh": 40 + 10 * index, **changes} for index in range(count)]


def assess(actor: str | None = "xe máy", situation: str | None = "tạt đầu", behaviours=("cut_in", "cut_in_brake"),
           unsupported: str | None = None, questions=(), **context) -> dict:
    return {"actor_quote": actor, "situation_quote": situation, "situation_behaviours": list(behaviours),
            "unsupported": unsupported, "questions": list(questions), **NO_CONTEXT, **context}


def problems(plan: dict, count: int, snapshots=(TOWN01,), form=None, prompt: str = "xe máy tạt đầu",
             assessment: dict | None = None) -> list[str]:
    return plan_problems(SubmitPlan.model_validate(plan), count, list(snapshots), GRAPHS, form or {}, prompt,
                         AssessPrompt.model_validate(assessment or assess()))


def test_the_planner_sees_what_each_map_can_host():
    seen = facts("xe máy tạt đầu", 3, [TOWN01, SINGLE], GRAPHS, {"Town02": {"actor_types": ["truck"]}}, 7, None)
    town01, town02 = seen["maps"]["Town01"], seen["maps"]["Town02"]
    assert town01["vehicle_kinds"] == ["bicycle", "car", "motorcycle", "truck"] and town01["weather_presets"] == PRESETS
    assert "intersection_4way_approach" in town01["adjacent_lane_roads"] and town01["adjacent_lane_sides"] == ["left", "right"]
    assert town02["adjacent_lane_roads"] == [] and "any" in town02["same_lane_roads"] and town02["form"] == {"actor_types": ["truck"]}
    assert set(seen["behaviours"]) >= {"cut_in", "sudden_brake", "stopped_vehicle"} and "rear_approach" not in seen["behaviours"]
    assert seen["variety_seed"] == 7 and seen["actor_limits"]["bicycle"]["max_speed_kmh"] == 35


def verdict(prompt: str, form_actor_types=(), **changes):
    return assessment_verdict(AssessPrompt.model_validate(assess(**changes)), prompt, list(form_actor_types))


def test_a_description_needs_a_quoted_actor_and_a_quoted_situation_and_nothing_else():
    # Seen live: "xe tải phanh gấp trước ô tô" was refused for lacking context. Context is never required.
    assert verdict("xe tải phanh gấp trước ô tô", actor="xe tải", situation="phanh gấp", behaviours=["sudden_brake"]) == (None, None)
    rejection, _ = verdict("xe máy trên cao tốc", situation=None, behaviours=[], questions=["Xe máy làm gì?"])
    assert rejection.missing == ["situation"] and rejection.questions == ["Xe máy làm gì?"]
    rejection, _ = verdict("tạt đầu ô tô ego", actor=None)
    assert rejection.missing == ["actor"]
    assert verdict("tạt đầu ô tô ego", ["truck"], actor=None) == (None, None)  # the form gives the actor
    rejection, _ = verdict("xe máy tạt đầu khi người đi bộ băng qua", unsupported="người đi bộ băng qua")
    assert rejection.missing == [] and rejection.unsupported == "người đi bộ băng qua"


def test_a_malformed_assessment_is_sent_back():
    # Seen live: a situation invented for "xe máy trên cao tốc"; a quote must at least be in the description...
    assert "không phải nguyên văn" in verdict("xe máy trên cao tốc", situation="tạt đầu")[1]
    # ...and a situation must mean some behaviour, else it is only context.
    assert "situation_behaviours rỗng" in verdict("xe máy trên cao tốc", situation="trên cao tốc", behaviours=[])[1]


def test_a_plan_must_use_real_facts_places_and_the_assessed_behaviours():
    assert problems({"cases": cases(3)}, 3) == []
    wrong = cases(1, critical_actor_kind="bus", weather_preset="Snow")
    found = problems({"cases": wrong}, 1)
    assert any("không có xe loại bus" in item for item in found) and any("Snow" in item for item in found)
    # A cut-in needs a neighbouring lane: none on the single-lane map.
    found = problems({"cases": cases(1, map_name="Town02")}, 1, (TOWN01, SINGLE))
    assert any("multi_lane" in item for item in found)
    assert "Cần đúng 2 case" in problems({"cases": cases(1)}, 2)[0]
    locked = problems({"cases": cases(1)}, 1,
                      form={"Town01": {"actor_types": ["truck"], "environment_codes": ["night"]}})
    assert any("loại tác nhân" in item for item in locked) and any("môi trường" in item for item in locked)
    # Seen live: "phanh gấp" planned as cut_in_brake. The plan keeps to the behaviours the situation means.
    drift = problems({"cases": cases(1, critical_actor_kind="truck")}, 1, prompt="xe tải phanh gấp",
                     assessment=assess("xe tải", "phanh gấp", ["sudden_brake"]))
    assert any("chỉ dùng ['sudden_brake']" in item for item in drift)


def test_an_objective_or_requirement_must_be_quoted_from_the_description():
    prompt = "xe máy tạt đầu, kiểm tra khả năng phanh khẩn cấp theo REQ-AEB-01"
    assert verdict(prompt, objective_quote="kiểm tra khả năng phanh khẩn cấp", requirement_ref="REQ-AEB-01") == (None, None)
    assert "không phải nguyên văn" in verdict(prompt, objective_quote="đánh giá tầm nhìn")[1]
    assert "không phải nguyên văn" in verdict(prompt, requirement_ref="REQ-LKA-02")[1]


def test_every_case_keeps_the_described_objective_and_invents_no_requirement():
    prompt = "xe máy tạt đầu, kiểm tra khả năng phanh khẩn cấp theo REQ-AEB-01"
    told = assess(objective_quote="kiểm tra khả năng phanh khẩn cấp", requirement_ref="REQ-AEB-01")
    kept = {"category": "SOTIF", "statement": "Kiểm tra khả năng phanh khẩn cấp khi xe máy tạt đầu", "odd_position": "INSIDE",
            "requirement_ref": "REQ-AEB-01"}
    assert problems({"cases": cases(1, objective=kept)}, 1, prompt=prompt, assessment=told) == []
    found = problems({"cases": cases(1, objective={**kept, "statement": "Ego tránh xe máy", "requirement_ref": None})}, 1,
                     prompt=prompt, assessment=told)
    assert any("phải chứa nguyên văn" in item for item in found) and any("REQ-AEB-01" in item for item in found)
    invented = problems({"cases": cases(1, objective={**kept, "requirement_ref": "REQ-X"})}, 1)
    assert any("không tự đặt" in item for item in invented)
    assert any("trống" in item for item in problems({"cases": cases(1, objective={**kept, "statement": " ", "requirement_ref": None})}, 1))


def test_open_choices_must_be_spread_and_told_ones_kept():
    same = cases(3, weather_preset="HardRainNight", lighting="night", ego_speed_kmh=50)
    found = problems({"cases": same}, 3)
    assert {item.split(":")[0] for item in found} == {"Mô tả không nói thời tiết", "Mô tả không nói ánh sáng",
                                                       "Mô tả không nói tốc độ ego"}
    assert any("HardRainNight với lighting day" in item for item in found)
    # Stated by the description: the same value everywhere is right, and every case must keep it.
    stated = assess(weather_quote="mưa", weather=["rain"], lighting_quote="đêm", lighting="night", speed_quote="50 km/h",
                    ego_speed_kmh=50)
    prompt = "xe máy tạt đầu lúc mưa đêm, ego 50 km/h"
    assert problems({"cases": same}, 3, prompt=prompt, assessment=stated) == []
    # Seen live: "ban đêm" stated, cases spread over day/sunset/night.
    found = problems({"cases": cases(3)}, 3, prompt=prompt, assessment=stated)
    assert any("lighting=night nhưng case là day" in item for item in found)
    assert any("thời tiết ['rain']" in item for item in found)
    fast = problems({"cases": cases(3, ego_speed_kmh=80)}, 3, prompt=prompt, assessment=stated)
    assert any("ego 50 km/h nhưng case là 80" in item for item in fast)
    # A value whose quote the description does not contain is not stated: the dimension stays open.
    unquoted = assess(lighting_quote="ban ngày", lighting="day")
    assert problems({"cases": cases(3)}, 3, assessment=unquoted) == []


def test_the_planner_assesses_then_plans_and_fixes_what_comes_back():
    llm = ScriptedLLM([[(ASSESS_TOOL, assess())],
                       [(PLAN_TOOL, {"cases": cases(2, weather_preset="Snow")})],
                       [(PLAN_TOOL, {"cases": cases(2)})]])
    result = make_plan(llm, session="s", prompt="xe máy tạt đầu", count=2, snapshots=[TOWN01], graphs=GRAPHS)
    assert result.failure is None and [case.case_no for case in result.cases] == [1, 2] and len(llm.sent) == 3
    assert llm.sent[0]["tools"] == [ASSESS_TOOL] and llm.sent[1]["tools"] == [PLAN_TOOL]
    assert json.loads(llm.sent[1]["messages"][1]["content"])["assessment"]["situation_behaviours"] == ["cut_in", "cut_in_brake"]
    feedback = json.loads(llm.sent[2]["messages"][-1]["content"])
    assert feedback["valid"] is False and any("Snow" in item for item in feedback["problems"])


def test_a_live_mistake_in_the_assessment_is_corrected_before_planning():
    llm = ScriptedLLM([[(ASSESS_TOOL, assess(situation="tạt đầu"))],
                       [(ASSESS_TOOL, assess(situation=None, behaviours=[], questions=["Xe máy làm gì?"]))]])
    result = make_plan(llm, session="s", prompt="xe máy trên cao tốc", count=3, snapshots=[TOWN01], graphs=GRAPHS)
    assert result.rejection is not None and result.rejection.missing == ["situation"] and len(llm.sent) == 2


def builder_body(**changes) -> BuilderRunRequest:
    return BuilderRunRequest.model_validate({"session_id": "b1", "prompt": "Xe máy tạt đầu ô tô", "seed": 1,
                                             "selected_snapshots": [TOWN01], "target_count": 2,
                                             "ego_blueprint_id": "vehicle.tesla.model3", **changes})


def factory(planner: list) -> tuple[list, callable]:
    made = []

    def new_llm():
        llm = ScriptedLLM(planner if not made else [[(SUBMIT_TOOL, VALID)]])
        made.append(llm)
        return llm
    return made, new_llm


PLANNED = [[(ASSESS_TOOL, assess())], [(PLAN_TOOL, {"cases": cases(2)})]]


def test_a_builder_session_plans_once_then_reports_every_case():
    made, new_llm = factory(PLANNED)
    events = list(run_builder(builder_body(), new_llm, FakeBackend()))
    kinds = [event["event"] for event in events if event["event"] != "heartbeat"]
    assert kinds[0] == "plan" and kinds[-1] == "done" and sorted(kinds[1:-1]) == ["case_done", "case_done"]
    done = sorted((event for event in events if event["event"] == "case_done"), key=lambda event: event["case_no"])
    assert [event["case_no"] for event in done] == [1, 2] and all(event["scenario"]["xosc"] for event in done)
    # One planner, then one composing LLM per case, each seeing its own plan.
    assert len(made) == 3
    plans = sorted(json.loads(llm.sent[0]["messages"][1]["content"])["case_plan"]["weather_preset"] for llm in made[1:])
    assert plans == ["ClearNoon", "HardRainNight"]


def test_a_builder_session_with_an_incomplete_prompt_stops_at_the_planner():
    made, new_llm = factory([[(ASSESS_TOOL, assess(actor=None, questions=["Xe nào tạt đầu?"]))]])
    events = list(run_builder(builder_body(prompt="tạt đầu ô tô ego"), new_llm, FakeBackend()))
    assert [event["event"] for event in events] == ["rejected"] and len(made) == 1
    assert events[0]["code"] == "PROMPT_INCOMPLETE" and events[0]["questions"] == ["Xe nào tạt đầu?"]


def test_the_builder_endpoint_streams_ndjson(monkeypatch):
    from app import api

    class Settings:
        agent_api_key = SecretStr("test-key")
        model_name = "test-llm"
        backend_url = "http://backend"
        carla_validation = "off"

    made, new_llm = factory(PLANNED)
    monkeypatch.setattr(api, "get_settings", Settings)
    checked = []

    def from_settings(settings, override=None):
        # The first client only proves a key is configured; the planner and the cases get their own.
        checked.append(override)
        return ScriptedLLM([]) if len(checked) == 1 else new_llm()

    monkeypatch.setattr(api, "from_settings", from_settings)
    monkeypatch.setattr(api, "_catalog_api", lambda url, key: FakeBackend())
    with TestClient(api.app) as client:
        assert client.post("/v1/builder/run", json=builder_body().model_dump(mode="json")).status_code == 401
        response = client.post("/v1/builder/run", json=builder_body().model_dump(mode="json"), headers={"X-API-Key": "test-key"})
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/x-ndjson")
    assert events[0]["event"] == "plan" and events[-1]["event"] == "done"
    assert sum(event["event"] == "case_done" for event in events) == 2


def test_the_prompts_hold_no_catalog_the_code_gives_it():
    from app.llm.capabilities import capabilities
    from app.llm.planner import ASSESS_SYSTEM
    from app.llm.prompts import SYSTEM
    from app.scenario.plan import BEHAVIOURS

    data = capabilities()
    assert set(data["behaviours"]) == set(BEHAVIOURS) and data["actor_actions"] == ["speed", "lane_change", "brake_to_stop"]
    assert "motorcycle" in data["actor_kinds"] and "night" in data["lighting"] and "rain" in data["weather_conditions"]
    for prompt in (ASSESS_SYSTEM, SYSTEM):
        assert prompt.isascii()  # English
        assert not [key for key in BEHAVIOURS if key in prompt]
    assert not [kind for kind in data["actor_kinds"] if f" {kind}" in ASSESS_SYSTEM]


def test_every_eval_case_states_known_expectations():
    from pathlib import Path

    from app.scenario.plan import BEHAVIOURS
    from eval.run_assess import EXPECTATIONS, PROMPTS

    files = sorted(PROMPTS.glob("*.json"))
    assert len(files) == 6
    for path in files:
        for case in json.loads(Path(path).read_text(encoding="utf-8")):
            assert case["prompt"] and set(case["expect"]) <= EXPECTATIONS, path.name
            assert set(case["expect"].get("behaviours_any", [])) <= set(BEHAVIOURS), path.name


def test_the_eval_scores_an_answer_against_its_expectations():
    from eval.run_assess import score

    prompt = "Xe máy tạt đầu bên phải lúc trời mưa"
    answer = AssessPrompt.model_validate(assess(actor="Xe máy", side_quote="bên phải", side="right",
                                                weather_quote="trời mưa", weather=["rain"]))
    expect = {"valid": True, "actor": "Xe máy", "behaviours_any": ["cut_in"], "fixed": {"weather": ["rain"], "side": "right"}}
    assert score(expect, prompt, (answer, None), []) == []
    assert score({**expect, "fixed": {"side": "left"}}, prompt, (answer, None), []) == ["fixed side='right', want 'left'"]
