from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.modules.builder.schemas import BuilderMapOptions, BuilderSessionCreate
from app.modules.builder.service import case_title, fallback_title, run_payload, session_search_text


def test_fallback_title_is_the_first_clause_in_a_few_words() -> None:
    assert fallback_title("xe máy tạt đầu ô tô ở ngã tư, ego 40 km/h") == "Xe máy tạt đầu ô tô ở ngã tư"
    assert len(fallback_title("một hai ba bốn năm sáu bảy tám chín mười mười một mười hai mười ba").split()) == 12


def test_session_requires_exactly_one_ego_shared_by_every_map() -> None:
    with pytest.raises(ValidationError, match="exactly one ego"):
        BuilderSessionCreate(description="Xe máy tạt đầu", maps=[
            BuilderMapOptions(map_code="Town03", ego_vehicle_codes=["vehicle.tesla.model3"]),
            BuilderMapOptions(map_code="Town04"),
        ])
    with pytest.raises(ValidationError, match="exactly one ego"):
        BuilderSessionCreate(description="Xe máy tạt đầu", maps=[
            BuilderMapOptions(map_code="Town03", ego_vehicle_codes=["vehicle.tesla.model3", "vehicle.audi.a2"]),
        ])
    body = BuilderSessionCreate(description="Xe máy tạt đầu", maps=[
        BuilderMapOptions(map_code="Town03", ego_vehicle_codes=["vehicle.tesla.model3"]),
    ])
    assert body.ego_vehicle_code == "vehicle.tesla.model3"


def test_session_ego_is_copied_onto_every_map() -> None:
    body = BuilderSessionCreate(description="Xe máy tạt đầu", ego_vehicle_code="vehicle.audi.a2", maps=[
        BuilderMapOptions(map_code="Town03", ego_vehicle_codes=["vehicle.tesla.model3"]),
        BuilderMapOptions(map_code="Town04"),
    ])
    assert [item.ego_vehicle_codes for item in body.maps] == [["vehicle.audi.a2"], ["vehicle.audi.a2"]]


def test_session_search_text_ignores_case_and_diacritics() -> None:
    text = session_search_text(42, "Xe máy tạt đầu", "Đường ướt, mưa to", [{"map_code": "Town10HD_Opt"}], ["Mưa đêm"])
    assert text == "42 xe may tat dau duong uot mua to town10hd opt mua dem"


def test_the_user_picks_the_difficulty_levels_of_the_session() -> None:
    base = {"description": "xe máy tạt đầu", "ego_vehicle_code": "vehicle.audi.a2",
            "maps": [{"map_code": "Town03"}, {"map_code": "Town04"}]}
    assert [item.danger_levels for item in BuilderSessionCreate(**base).maps] == [["HIGH"], ["HIGH"]]  # Rất khó
    body = BuilderSessionCreate(**base, difficulty_levels=["LOW", "CRITICAL"])
    assert [item.danger_levels for item in body.maps] == [["LOW", "CRITICAL"], ["LOW", "CRITICAL"]]
    with pytest.raises(ValidationError):
        BuilderSessionCreate(**base, difficulty_levels=[])


def snapshot(snapshot_id: int, map_name: str) -> SimpleNamespace:
    return SimpleNamespace(id=snapshot_id, map_name=map_name, content_hash=f"{snapshot_id:064x}",
                           catalog={"map_name": map_name, "vehicles": []})


def test_the_agent_gets_every_map_and_what_was_ticked_and_decides_the_rest() -> None:
    maps = [BuilderMapOptions(map_code="Town03", catalog_snapshot_id=7, ego_vehicle_codes=["vehicle.audi.a2"],
                              adversary_types=["motorcycle"], environment_codes=["rain", "night"]),
            BuilderMapOptions(map_code="Town04", ego_vehicle_codes=["vehicle.audi.a2"], danger_levels=["CRITICAL", "LOW"])]
    builder = SimpleNamespace(id=42, prompt="Xe máy tạt đầu ô tô", target_count=0)
    actor = SimpleNamespace(project_id=3, id=8)
    payload = run_payload(builder, maps, [snapshot(7, "Town03"), snapshot(9, "Town04")], actor, "bridge-1", None)
    assert payload["difficulty_levels"] == ["LOW", "CRITICAL"] and "target_count" not in payload and payload["seed"] == 42 and payload["ego_blueprint_id"] == "vehicle.audi.a2"
    assert [item["ref"]["snapshot_id"] for item in payload["selected_snapshots"]] == [7, 9]
    # Only what the user ticked: nothing is spread or cycled here any more (the Agent's planner does it).
    assert payload["form"] == {"Town03": {"actor_types": ["motorcycle"], "environment_codes": ["rain", "night"]}}
    assert payload["save_to"] == {"project_id": 3, "user_id": 8, "prompt": "Xe máy tạt đầu ô tô", "request_hash": None}
    assert payload["validator_bridge_uid"] == "bridge-1"


def test_case_titles_use_the_planned_title_when_there_is_one() -> None:
    builder = SimpleNamespace(title="Xe máy tạt đầu", maps=[{}, {}])
    assert case_title(builder, 3, "Town04", "Xe tải phanh gấp lúc mưa đêm") == "Xe tải phanh gấp lúc mưa đêm (#3) · Town04"
    assert case_title(SimpleNamespace(title="Xe máy tạt đầu", maps=[{}]), 1, "Town04", None) == "Xe máy tạt đầu (#1)"


class FakeAgent:
    def __init__(self, events: list[dict]):
        self.events, self.payloads = events, []

    async def title(self, *, description: str) -> dict:
        return {"title": description}

    async def builder_run(self, payload):
        self.payloads.append(payload)
        for event in self.events:
            yield event


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        return SimpleNamespace(id=key, title_source="USER", prompt="Xe máy tạt đầu", target_count=3, maps=[
            {"map_code": "Town03", "ego_vehicle_codes": ["vehicle.audi.a2"]}])

    async def refresh(self, row):
        return None

    async def execute(self, statement):
        self.executed = [*getattr(self, "executed", []), statement]

    async def commit(self):
        return None


async def test_events_become_saved_cases_errors_and_a_finished_session(monkeypatch) -> None:
    from app.modules.builder import service

    saved, errors, finished, calls = [], [], [], []

    async def fake_save(builder_id, builder, actor, event, snapshot_ids, llm_source):
        saved.append((event["case_no"], event["map_name"], snapshot_ids))

    async def fake_record(builder_id, error):
        errors.append(error)

    async def fake_finish(builder_id):
        finished.append(builder_id)

    async def fake_snapshot(session, project_id, snapshot_id, map_code):
        return snapshot(7, map_code)

    async def fake_resolve(session, user_id):
        return None, "system"

    async def fake_bridge(session, project_id):
        return None

    async def fake_log_call(session, actor, **fields):
        calls.append(fields)

    monkeypatch.setattr(service, "SessionFactory", FakeSession)
    monkeypatch.setattr(service, "snapshot_for_map", fake_snapshot)
    monkeypatch.setattr(service, "resolve_llm", fake_resolve)
    monkeypatch.setattr(service, "project_bridge_uid", fake_bridge)
    monkeypatch.setattr(service, "save_case", fake_save)
    monkeypatch.setattr(service, "record_error", fake_record)
    monkeypatch.setattr(service, "finish_session", fake_finish)
    monkeypatch.setattr(service, "log_call", fake_log_call)
    actor = SimpleNamespace(project_id=3, id=8)
    agent = FakeAgent([
        {"event": "plan", "cases": [{}, {}, {}], "usage": {"input_tokens": 10}},
        {"event": "heartbeat"},
        {"event": "case_done", "case_no": 2, "map_name": "Town03", "generation_id": 5},
        {"event": "case_failed", "case_no": 1, "map_name": "Town03", "code": "NO_VALID_PLAN", "message": "TTC 4 s"},
        {"event": "case_done", "case_no": 3, "map_name": "Town03", "generation_id": 6},
        {"event": "done"},
    ])
    await service.run_session(1, actor, agent)
    assert [item[:2] for item in saved] == [(2, "Town03"), (3, "Town03")] and saved[0][2] == {"Town03": 7}
    assert errors == [{"variant_no": 1, "map_code": "Town03", "code": "NO_VALID_PLAN", "message": "TTC 4 s"}]
    assert finished == [1] and [call["kind"] for call in calls] == ["PLAN", "GENERATE"]
    assert agent.payloads[0]["difficulty_levels"] == []  # the session predates the choice: agent2's default

    # The planner refused the description: one session-level error, no case.
    saved.clear(), errors.clear()
    refused = FakeAgent([{"event": "rejected", "code": "PROMPT_INCOMPLETE", "message": "Mô tả thiếu tình huống.",
                          "questions": ["Xe máy làm gì?"], "usage": {}}])
    await service.run_session(2, actor, refused)
    assert saved == [] and errors == [{"variant_no": 0, "map_code": "", "code": "PROMPT_INCOMPLETE",
                                       "message": "Mô tả thiếu tình huống. Xe máy làm gì?"}]
    assert finished == [1, 2]
