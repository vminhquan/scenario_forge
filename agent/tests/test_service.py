from __future__ import annotations

import json
from typing import Any

from app.contracts import GenerationRequest
from app.llm.tools import SUBMIT_TOOL, ToolError
from fastapi.testclient import TestClient
from pydantic import SecretStr
from world import snapshot

# A motorcycle from the right lane merging in front of the ego and slowing down: passes the simulation checks.
VALID = {
    "map_name": "Town01", "title": "Xe máy tạt đầu rồi giảm tốc",
    "ego": {"blueprint_id": None, "start": {"road_id": 1, "lane_id": -1, "s": 20}, "speed_kmh": 50},
    "actors": [{"id": "moto1", "blueprint_id": "vehicle.yamaha.yzf", "lane_offset": -1, "ds_m": 12, "speed_kmh": 50}],
    "actions": [
        {"actor": "moto1", "at_time_s": 1, "type": "lane_change", "target_speed_kmh": None, "acceleration_mps2": None,
         "direction": "left", "duration_s": 2.0},
        {"actor": "moto1", "at_time_s": 3, "type": "speed", "target_speed_kmh": 30, "acceleration_mps2": 3,
         "direction": None, "duration_s": None},
    ],
    "critical_actor": "moto1", "duration_s": 8,
}
# What the planner fixed for that case.
PLAN = {"case_no": 1, "map_name": "Town01", "title": "Xe máy tạt đầu", "behaviour": "cut_in", "critical_actor_kind": "motorcycle",
        "supporting_actor_kinds": [], "side": None, "road": None, "ego_speed_kmh": 50, "weather_preset": "ClearNoon",
        "lighting": "day", "expected": "near_miss", "details": "",
        "objective": {"category": "SOTIF", "statement": "Kiểm tra ego tránh được xe máy tạt đầu", "odd_position": "INSIDE", "requirement_ref": None}}
# The same motorcycle placed 250 m ahead: only numbers are wrong (the system can tune them).
FAR = {**VALID, "actors": [{**VALID["actors"][0], "ds_m": 250}]}
# The motorcycle never changes lanes, so it never gets in the ego's way: a structural mistake only the LLM can fix.
WRONG_LANE = {**VALID, "actions": []}
# A first turn reading two things at once; vehicles and weather come with the prefetched catalog.
READS = [("find_locations", {"map_name": "Town01", "tags": None, "adjacent_lane": "right", "min_adjacent_m": 60,
                             "min_path_m": None, "max_junction_ahead_m": None, "limit": 5}),
         ("describe_location", {"map_name": "Town01", "road_id": 1, "lane_id": -1, "s": 20, "ahead_m": None, "behind_m": None})]


class ScriptedLLM:
    """Replays one list of (tool name, arguments) per turn and records what it was sent."""

    model_name = "test-llm"

    def __init__(self, turns: list[list[tuple[str, dict]]], rating: dict | None = None):
        self.turns, self.sent, self.rated = list(turns), [], []
        self.rating = rating or {"level": "HIGH", "reason": "TTC lúc vào làn 1.2 s ở 50 km/h."}

    def chat(self, messages, tools, tool_choice="required") -> dict[str, Any]:
        if [item["function"]["name"] for item in tools] == ["rate_danger"]:
            # The danger rating of a kept case: answered aside, so scripted turns stay the composing ones.
            self.rated.append(json.loads(messages[1]["content"]))
            return {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"r{len(self.rated)}", "type": "function",
                 "function": {"name": "rate_danger", "arguments": json.dumps(self.rating)}}]}
        self.sent.append({"messages": list(messages), "tool_choice": tool_choice,
                          "tools": [item["function"]["name"] for item in tools]})
        turn = self.turns.pop(0) if self.turns else [(SUBMIT_TOOL, VALID)]
        number = len(self.sent)
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"t{number}-{index}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            for index, (name, args) in enumerate(turn)
        ]}


class FakeBackend:
    """The Backend's internal save endpoint; records each saved payload."""

    def __init__(self, *, save_error: bool = False):
        self.saved: list[dict] = []
        self.save_error = save_error

    def save_scenario(self, payload):
        if self.save_error:
            raise ToolError("Backend trả lỗi 500.")
        self.saved.append(payload)
        return 99


def request(**changes) -> GenerationRequest:
    values = {"session_id": "session-1", "prompt": "Xe máy tạt đầu ô tô", "seed": 4,
              "selected_snapshots": [snapshot("Town01", 1, presets=["ClearNoon", "HardRainNight"])],
              "ego_blueprint_id": "vehicle.tesla.model3", "case_plan": PLAN}
    return GenerationRequest.model_validate({**values, **changes})


def test_http_boundary_requires_key_and_backend(monkeypatch) -> None:
    from app import api

    class Settings:
        agent_api_key = SecretStr("test-key")
        model_name = "test-llm"
        backend_url = None
        carla_validation = "off"

    monkeypatch.setattr(api, "get_settings", Settings)
    monkeypatch.setattr(api, "from_settings", lambda settings, override=None: ScriptedLLM([READS]))
    monkeypatch.setattr(api, "_catalog_api", lambda url, key: FakeBackend())
    body = request().model_dump(mode="json")
    with TestClient(api.app) as client:
        assert client.post("/v1/scenarios/generate", json=body).status_code == 401
        missing = client.post("/v1/scenarios/generate", json=body, headers={"X-API-Key": "test-key"})
        Settings.backend_url = "http://backend"
        response = client.post("/v1/scenarios/generate", json=body, headers={"X-API-Key": "test-key"})
    assert missing.status_code == 503 and missing.json()["detail"]["code"] == "BACKEND_NOT_CONFIGURED"
    assert response.status_code == 200
    assert response.json()["scenarios"][0]["site_id"] == "1:-1:20"



def test_an_llm_service_failure_answers_503(monkeypatch) -> None:
    from app import api
    from app.llm.client import LLMCallError

    class Settings:
        agent_api_key = None
        model_name = "test-llm"
        backend_url = "http://backend"
        carla_validation = "off"

    class NoCredit(ScriptedLLM):
        def chat(self, messages, tools, tool_choice="required"):
            raise LLMCallError("LLM_QUOTA_EXHAUSTED", "Tài khoản OpenAI đã hết credit.")

    monkeypatch.setattr(api, "get_settings", Settings)
    monkeypatch.setattr(api, "from_settings", lambda settings, override=None: NoCredit([]))
    monkeypatch.setattr(api, "_catalog_api", lambda url, key: FakeBackend())
    with TestClient(api.app) as client:
        response = client.post("/v1/scenarios/generate", json=request().model_dump(mode="json"))
    assert response.status_code == 503 and response.json()["detail"]["code"] == "LLM_QUOTA_EXHAUSTED"
