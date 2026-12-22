from __future__ import annotations

import itertools
import json

from app.contracts import BuilderRunRequest
from app.llm.planner import ASSESS_TOOL, AssessPrompt, assessment_verdict, plan_cases
from app.llm.tools import SUBMIT_TOOL
from app.scenario.coverage import pairwise, reference_limit, speed_range
from app.scenario.lanes import LaneGraph
from app.service import run_builder
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_service import VALID, FakeBackend, ScriptedLLM
from world import snapshot

PRESETS = ["ClearNoon", "HardRainNight", "WetSunset"]
TOWN01 = snapshot("Town01", 1, presets=PRESETS)
SINGLE = snapshot("Town02", 2, presets=PRESETS, single_lane=True)
GRAPHS = {"Town01": LaneGraph(TOWN01.catalog), "Town02": LaneGraph(SINGLE.catalog)}
NO_CONTEXT = {"weather_quote": None, "weather": [], "lighting_quote": None, "lighting": None, "road_quote": None, "road": None,
              "side_quote": None, "side": None, "speed_quote": None, "ego_speed_kmh": None, "gap_quote": None, "gap_m": None,
              "actor_speed_quote": None, "actor_speed_kmh": None, "scene_quote": None, "parked_vehicles": None,
              "bystanders": None, "objective_quote": None, "requirement_ref": None, "occluder_quote": None, "occluder_kinds": []}


def assess(actor: str | None = "xe máy", situation: str | None = "tạt đầu", behaviours=("cut_in", "cut_in_brake"),
           unsupported: str | None = None, questions=(), kinds=None, **context) -> dict:
    return {"actor_quote": actor, "actor_kinds": list(kinds if kinds is not None else (["motorcycle"] if actor else [])),
            "situation_quote": situation, "situation_behaviours": list(behaviours), "unsupported": unsupported,
            "questions": list(questions), **NO_CONTEXT, **context}


def planned(prompt: str = "xe máy tạt đầu", snapshots=(TOWN01,), form=None, levels=None, **changes):
    llm = ScriptedLLM([[(ASSESS_TOOL, assess(**changes))]])
    result = plan_cases(llm, session="s", prompt=prompt, snapshots=list(snapshots), graphs=GRAPHS, form=form or {},
                        levels=levels, seed=3)
    return result, llm


def verdict(prompt: str, form_actor_types=(), **changes):
    return assessment_verdict(AssessPrompt.model_validate(assess(**changes)), prompt, list(form_actor_types))


def test_a_description_needs_a_quoted_actor_and_a_quoted_situation_and_nothing_else():
    # Đã gặp thực tế: "xe tải phanh gấp trước ô tô" bị từ chối vì thiếu bối cảnh. Bối cảnh không bao giờ là bắt buộc.
    assert verdict("xe tải phanh gấp trước ô tô", actor="xe tải", situation="phanh gấp", behaviours=["sudden_brake"]) == (None, None)
    rejection, _ = verdict("xe máy trên cao tốc", situation=None, behaviours=[], questions=["Xe máy làm gì?"])
    assert rejection.missing == ["situation"] and rejection.questions == ["Xe máy làm gì?"]
    rejection, _ = verdict("tạt đầu ô tô ego", actor=None)
    assert rejection.missing == ["actor"]
    assert verdict("tạt đầu ô tô ego", ["truck"], actor=None) == (None, None)  # form cung cấp actor
    rejection, _ = verdict("xe máy tạt đầu khi con trâu băng qua", unsupported="con trâu băng qua")
    assert rejection.missing == [] and rejection.unsupported == "con trâu băng qua"


def test_a_malformed_assessment_is_sent_back():
    # Đã gặp thực tế: một situation bị bịa ra cho "xe máy trên cao tốc"; một trích dẫn ít nhất phải có trong mô tả...
    assert "không phải nguyên văn" in verdict("xe máy trên cao tốc", situation="tạt đầu")[1]
    # ...và một situation phải ứng với behaviour nào đó, nếu không thì nó chỉ là bối cảnh.
    assert "situation_behaviours rỗng" in verdict("xe máy trên cao tốc", situation="trên cao tốc", behaviours=[])[1]
    # Một trích dẫn actor phải nêu một loại actor nào đó.
    assert "actor_kinds rỗng" in verdict("xe máy tạt đầu", kinds=[])[1]
    # Một trích dẫn không khớp loại hay behaviour nào, được báo là không hỗ trợ, là một lời từ chối rõ ràng (đã gặp thực tế:
    # "người đi bộ" bị lặp vòng khi chưa hỗ trợ pedestrian).
    prompt = "Ego 40 km/h, con chó bất ngờ lao ra đường"
    rejection, problem = verdict(prompt, actor="con chó", kinds=[], situation="bất ngờ lao ra đường", behaviours=[],
                                 unsupported="con chó")
    assert problem is None and rejection.unsupported == "con chó"


OCCLUDED_CUT_IN = "xe máy bị xe tải che khuất ở làn bên rồi tạt đầu"


def test_the_road_user_that_hides_the_actor_is_never_the_actor():
    # Đã gặp thực tế: chiếc xe tải che xe máy bị coi là actor, và một cut-in thường được dựng ra.
    hidden = {"situation": "tạt đầu", "behaviours": ["occluded_cut_in"], "occluder_quote": "xe tải",
              "occluder_kinds": ["truck"]}
    assert verdict(OCCLUDED_CUT_IN, **hidden) == (None, None)
    assert "trùng actor_quote" in verdict(OCCLUDED_CUT_IN, actor="xe tải", kinds=["truck"], **hidden)[1]
    assert "không có tình huống bị che khuất" in verdict(OCCLUDED_CUT_IN, **{**hidden, "behaviours": ["cut_in"]})[1]
    assert "occluder_kinds rỗng" in verdict(OCCLUDED_CUT_IN, **{**hidden, "occluder_kinds": []})[1]
    assert "là từ chỉ việc che" in verdict(OCCLUDED_CUT_IN, actor="xe tải", kinds=["truck"],
                                          **{**hidden, "occluder_quote": "khuất"})[1]
    # Bỏ occluder đi không che được những từ nói rằng nó có mặt.
    assert "bị che khuất hoặc lộ ra ('khuất')" in verdict(OCCLUDED_CUT_IN, actor="xe tải", kinds=["truck"],
                                                          behaviours=["cut_in"])[1]


def test_a_well_read_occluder_turns_a_plain_behaviour_into_its_occluded_one():
    # Đã gặp thực tế: một đứa trẻ bị xe đỗ che khuất bị hiểu thành pedestrian_crossing ở mọi lần thử lại.
    prompt = "Trẻ em lao ra từ sau xe đỗ bên trái, ego 30 km/h"
    result, llm = planned(prompt, actor="Trẻ em", kinds=["pedestrian"], situation="lao ra", behaviours=["pedestrian_crossing"],
                          occluder_quote="xe đỗ bên trái", occluder_kinds=["car"])
    assert len(llm.sent) == 1 and {case.behaviour for case in result.cases} == {"occluded_pedestrian"}
    prompt = "xe tải phía trước chuyển làn để lộ ô tô đứng yên"
    result, _ = planned(prompt, actor="ô tô đứng yên", kinds=["car"], situation="chuyển làn", behaviours=["cut_in"],
                        occluder_quote="xe tải", occluder_kinds=["truck"])
    assert {case.behaviour for case in result.cases} == {"cut_out_reveal"}
    result, _ = planned(OCCLUDED_CUT_IN, situation="tạt đầu", behaviours=["cut_in"], occluder_quote="xe tải",
                        occluder_kinds=["truck"])
    assert {case.behaviour for case in result.cases} == {"occluded_cut_in"}


def test_an_occluder_keeps_only_the_occluded_behaviours_and_is_the_supporting_vehicle():
    result, _ = planned(OCCLUDED_CUT_IN, situation="tạt đầu", behaviours=["cut_in", "occluded_cut_in"],
                        occluder_quote="xe tải", occluder_kinds=["truck"])
    assert result.failure is None and {case.behaviour for case in result.cases} == {"occluded_cut_in"}
    assert all(case.supporting_actor_kinds == ["truck"] for case in result.cases)
    result, _ = planned(OCCLUDED_CUT_IN, situation="tạt đầu", behaviours=["cut_in", "occluded_cut_in"])
    assert {case.behaviour for case in result.cases} == {"occluded_cut_in"}  # kể cả khi không trích dẫn occluder
    # Xe dời đi để lộ actor là xe mà mô tả nêu tên, không mặc định là ô tô con.
    prompt = "xe tải phía trước chuyển làn để lộ ô tô đứng yên"
    result, _ = planned(prompt, actor="ô tô", kinds=["car"], situation="chuyển làn để lộ", behaviours=["cut_out_reveal"],
                        occluder_quote="xe tải", occluder_kinds=["truck"])
    assert result.failure is None and all(case.supporting_actor_kinds == ["truck"] for case in result.cases)


def test_the_planner_gets_everyday_names_for_every_kind_and_behaviour():
    from app.llm.capabilities import capabilities

    # Đã gặp thực tế: gpt-4o-mini không ánh xạ "xe con" sang car, cũng không ánh xạ "lạng lách" sang weaving.
    data = capabilities()
    assert "xe con" in data["actor_kinds"]["car"]["also_called"]
    assert "lạng lách" in data["behaviours"]["weaving"]["also_called"]
    assert all(item["also_called"] for item in [*data["actor_kinds"].values(), *data["behaviours"].values()])


def test_an_objective_or_requirement_must_be_quoted_from_the_description():
    prompt = "xe máy tạt đầu, kiểm tra khả năng phanh khẩn cấp theo REQ-AEB-01"
    assert verdict(prompt, objective_quote="kiểm tra khả năng phanh khẩn cấp", requirement_ref="REQ-AEB-01") == (None, None)
    assert "không phải nguyên văn" in verdict(prompt, objective_quote="đánh giá tầm nhìn")[1]
    assert "không phải nguyên văn" in verdict(prompt, requirement_ref="REQ-LKA-02")[1]


def test_pairwise_covers_every_pair_with_few_rows():
    factors = {"a": [1, 2], "b": ["x", "y"], "c": [True, False]}
    rows = pairwise(factors, lambda row: True, seed=1)
    assert len(rows) == 4  # thay vì 8: mọi cặp giá trị của hai yếu tố vẫn gặp nhau
    for one, two in itertools.combinations(factors, 2):
        assert {(row[one], row[two]) for row in rows} == set(itertools.product(factors[one], factors[two]))
    assert all(row["a"] != 2 or row["b"] != "y" for row in pairwise(factors, lambda row: (row["a"], row["b"]) != (2, "y"), 1))


def test_speed_bands_follow_the_road_limit_or_fixed_ranges():
    assert speed_range("legal", 50) == (45.0, 50.0) and speed_range("slow", 50) == (25.0, 35.0)
    assert speed_range("over", None) == (80.0, 110.0)  # bản đồ không có giới hạn tốc độ
    assert speed_range("stated", 50, stated_kmh=60) == (60.0, 60.0)  # đúng tốc độ đã nêu
    catalog = type(TOWN01.catalog).model_validate({**TOWN01.catalog.model_dump(), "road_speeds": [
        {"road_id": 1, "from_s": 0, "max_kmh": 48.3}, {"road_id": 2, "from_s": 0, "max_kmh": 48.3},
        {"road_id": 3, "from_s": 0, "max_kmh": 80.5}]})
    assert reference_limit(catalog) == 48.3 and reference_limit(TOWN01.catalog) is None


def test_the_cases_cover_what_the_description_leaves_open_with_one_llm_call():
    result, llm = planned()
    cases = result.cases
    assert result.failure is None and len(llm.sent) == 1 and llm.sent[0]["tools"] == [ASSESS_TOOL]
    assert [case.case_no for case in cases] == list(range(1, len(cases) + 1))
    # Các family đi liền nhau (case đầu của mỗi family là anchor mà LLM soạn).
    order = [case.behaviour for case in cases]
    assert order == sorted(order, key=order.index) and set(order) == {"cut_in", "cut_in_brake"}
    for one, two in itertools.combinations(("behaviour", "weather_preset", "lighting", "speed_band"), 2):
        values = {(getattr(case, one), getattr(case, two)) for case in cases}
        assert len(values) == len({getattr(case, one) for case in cases}) * len({getattr(case, two) for case in cases})
    assert {case.lighting for case in cases} == {"day", "sunset", "night"}
    assert {case.speed_band for case in cases} == {"slow", "legal", "over"}
    assert {case.difficulty for case in cases} == {"HIGH"}  # mức mặc định
    assert all(case.ego_speed_range_kmh[0] <= case.ego_speed_kmh <= case.ego_speed_range_kmh[1] for case in cases)
    assert cases[0].title.startswith("Xe máy tạt đầu") and cases[0].objective.category == "SOTIF"
    assert result.from_prompt == ["actor", "situation"]


def test_the_gap_and_speeds_the_description_states_reach_every_case_exactly():
    prompt = "Ego chạy 60 km/h, xe máy 40 km/h tạt đầu cách 10 m"
    result, _ = planned(prompt, speed_quote="Ego chạy 60 km/h", ego_speed_kmh=60, gap_quote="cách 10 m", gap_m=10,
                        actor_speed_quote="xe máy 40 km/h", actor_speed_kmh=40)
    assert {(case.ego_speed_range_kmh, case.hazard_gap_m, case.critical_speed_kmh) for case in result.cases} == {
        ((60.0, 60.0), 10.0, 40.0)}
    # Các con số đó quyết định sự cố khó tới đâu: không mức nào bị áp lên chúng, kể cả mức của form.
    assert {case.difficulty for case in result.cases} == {None}
    assert all(case.title.endswith("độ khó theo mô tả") for case in result.cases)
    picked, _ = planned(prompt, gap_quote="cách 10 m", gap_m=10, actor_speed_quote="xe máy 40 km/h", actor_speed_kmh=40,
                        levels=["LOW", "CRITICAL"])
    assert {case.difficulty for case in picked.cases} == {None}
    # Khi tốc độ của actor còn để ngỏ, tốc độ đó được tune để mỗi case đạt mức của nó.
    gap_only, _ = planned(prompt, gap_quote="cách 10 m", gap_m=10, levels=["LOW", "CRITICAL"])
    assert {case.difficulty for case in gap_only.cases} == {"LOW", "CRITICAL"}
    assert {"ego_speed_kmh", "hazard_gap_m", "critical_speed_kmh"} <= set(result.from_prompt)
    # Một con số không có chữ tương ứng trong mô tả thì không được giữ.
    result, _ = planned("xe máy tạt đầu", gap_quote="cách 10 m", gap_m=10)
    assert {case.hazard_gap_m for case in result.cases} == {None}


def test_what_the_description_states_holds_every_case():
    prompt = "xe máy tạt đầu lúc mưa ban đêm, ego 50 km/h"
    result, _ = planned(prompt, weather_quote="mưa", weather=["rain"], lighting_quote="ban đêm", lighting="night",
                        speed_quote="50 km/h", ego_speed_kmh=50, levels=["LOW", "CRITICAL"])
    cases = result.cases
    assert {case.lighting for case in cases} == {"night"} and {case.weather_preset for case in cases} == {"HardRainNight"}
    assert {case.ego_speed_range_kmh for case in cases} == {(50.0, 50.0)} and {case.speed_band for case in cases} == {"stated"}
    assert {(case.behaviour, case.difficulty) for case in cases} == set(itertools.product(("cut_in", "cut_in_brake"),
                                                                                          ("LOW", "CRITICAL")))
    assert result.from_prompt == ["actor", "situation", "ego_speed_kmh", "lighting", "weather"]
    # Một giá trị mà trích dẫn không có trong mô tả thì coi như chưa nêu: ánh sáng vẫn để ngỏ.
    result, _ = planned(lighting_quote="ban ngày", lighting="day")
    assert {case.lighting for case in result.cases} == {"day", "sunset", "night"}


def test_the_form_and_the_maps_narrow_the_cases():
    night = planned(form={"Town01": {"actor_types": [], "environment_codes": ["night"]}})[0].cases
    assert {case.lighting for case in night} == {"night"}
    # Cut-in cần một lane bên cạnh: bản đồ một lane không có case nào loại này.
    assert {case.map_name for case in planned(snapshots=(TOWN01, SINGLE))[0].cases} == {"Town01"}
    result, _ = planned(snapshots=(SINGLE,))
    assert result.cases == [] and result.failure[0] == "NO_BUILDABLE_CASE"
    # Form đánh dấu xe tải: xe máy trong mô tả không thuộc số đó.
    assert planned(form={"Town01": {"actor_types": ["truck"], "environment_codes": []}})[0].failure[0] == "NO_BUILDABLE_CASE"
    # Khi mô tả không có actor, các loại trong form là actor.
    trucks = planned("tạt đầu ô tô ego", actor=None, form={"Town01": {"actor_types": ["truck"], "environment_codes": []}})[0]
    assert {case.critical_actor_kind for case in trucks.cases} == {"truck"}


def test_every_case_keeps_the_described_objective_and_requirement():
    prompt = "xe máy tạt đầu, kiểm tra khả năng phanh khẩn cấp theo REQ-AEB-01"
    result, _ = planned(prompt, objective_quote="kiểm tra khả năng phanh khẩn cấp", requirement_ref="REQ-AEB-01")
    assert {case.objective.statement for case in result.cases} == {"kiểm tra khả năng phanh khẩn cấp"}
    assert {case.objective.requirement_ref for case in result.cases} == {"REQ-AEB-01"}


def test_a_live_mistake_in_the_assessment_is_corrected():
    llm = ScriptedLLM([[(ASSESS_TOOL, assess(situation="tạt đầu"))],
                       [(ASSESS_TOOL, assess(situation=None, behaviours=[], questions=["Xe máy làm gì?"]))]])
    result = plan_cases(llm, session="s", prompt="xe máy trên cao tốc", snapshots=[TOWN01], graphs=GRAPHS)
    assert result.rejection is not None and result.rejection.missing == ["situation"] and len(llm.sent) == 2
    assert "capabilities" in json.loads(llm.sent[0]["messages"][1]["content"])


RAINY_NIGHT = "Xe máy tạt đầu ô tô lúc mưa ban đêm, ego 50 km/h"
STATED = assess("Xe máy", behaviours=["cut_in"], weather_quote="mưa", weather=["rain"], lighting_quote="ban đêm",
                lighting="night", speed_quote="50 km/h", ego_speed_kmh=50)


def builder_body(**changes) -> BuilderRunRequest:
    return BuilderRunRequest.model_validate({"session_id": "b1", "prompt": RAINY_NIGHT, "seed": 1,
                                             "selected_snapshots": [TOWN01], "difficulty_levels": ["HIGH", "MEDIUM"],
                                             "ego_blueprint_id": "vehicle.tesla.model3", **changes})


def factory(planner: list) -> tuple[list, callable]:
    made = []

    def new_llm():
        llm = ScriptedLLM(planner if not made else [[(SUBMIT_TOOL, VALID)]])
        made.append(llm)
        return llm
    return made, new_llm


def test_a_builder_session_composes_each_family_once_then_tunes_its_other_cases():
    made, new_llm = factory([[(ASSESS_TOOL, STATED)]])
    events = list(run_builder(builder_body(), new_llm, FakeBackend()))
    kinds = [event["event"] for event in events if event["event"] != "heartbeat"]
    assert kinds[0] == "plan" and kinds[-1] == "done" and sorted(kinds[1:-1]) == ["case_done", "case_done"]
    assert len(events[0]["cases"]) == 2
    done = sorted((event for event in events if event["event"] == "case_done"), key=lambda event: event["case_no"])
    assert [event["case_no"] for event in done] == [1, 2] and all(event["scenario"]["xosc"] for event in done)
    # Một lần gọi planner, rồi MỘT LLM soạn scenario cho family duy nhất: case còn lại lấy từ structure của nó.
    assert len(made) == 2
    levels = {event["scenario"]["plan"]["danger_level"] for event in done}
    assert levels == {"HIGH", "MEDIUM"}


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

    made, new_llm = factory([[(ASSESS_TOOL, STATED)]])
    monkeypatch.setattr(api, "get_settings", Settings)
    checked = []

    def from_settings(settings, override=None):
        # Client đầu tiên chỉ chứng minh đã cấu hình key; planner và các family có client riêng.
        checked.append(override)
        return ScriptedLLM([]) if len(checked) == 1 else new_llm()

    monkeypatch.setattr(api, "from_settings", from_settings)
    monkeypatch.setattr(api, "_catalog_api", lambda url, key: FakeBackend())
    body = builder_body(difficulty_levels=["HIGH"]).model_dump(mode="json")
    with TestClient(api.app) as client:
        assert client.post("/v1/builder/run", json=body).status_code == 401
        response = client.post("/v1/builder/run", json=body, headers={"X-API-Key": "test-key"})
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/x-ndjson")
    assert events[0]["event"] == "plan" and events[-1]["event"] == "done"
    assert sum(event["event"] == "case_done" for event in events) == 1


def test_the_prompts_hold_no_catalog_the_code_gives_it():
    from app.llm.capabilities import capabilities
    from app.llm.planner import ASSESS_SYSTEM
    from app.llm.prompts import SYSTEM
    from app.scenario.plan import BEHAVIOURS

    data = capabilities()
    assert set(data["behaviours"]) == set(BEHAVIOURS) and data["actor_actions"] == ["speed", "lane_change", "brake_to_stop"]
    assert "motorcycle" in data["actor_kinds"] and "night" in data["lighting"] and "rain" in data["weather_conditions"]
    for prompt in (ASSESS_SYSTEM, SYSTEM):
        assert prompt.isascii()  # tiếng Anh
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
