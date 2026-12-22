from __future__ import annotations

import threading

import pytest

from app.bridges import BridgeRegistry, CarlaCheck, CarlaVerdict, sign_bridge_token, verify_bridge_token
from app.graph import FALLBACK_CARLA_RUNS
from app.llm.tools import SUBMIT_TOOL
from app.service import generate
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_graph import tool_answers
from test_service import READS, VALID, FakeBackend, ScriptedLLM, request


class FakeBridges:
    """Trả lời mỗi lần gọi validate bằng verdict kế tiếp và ghi lại nội dung được hỏi."""

    def __init__(self, *verdicts: CarlaVerdict):
        self.verdicts, self.calls = list(verdicts), []

    def validate(self, bridge_uid, xosc, xosc_sha256, timeout_s):
        self.calls.append((bridge_uid, xosc_sha256, timeout_s))
        return self.verdicts.pop(0)


CRASH = CarlaVerdict(ran=True, collision=True, collision_count=1, scenario_duration_s=6.2)
MISS = CarlaVerdict(ran=True, collision=False, scenario_duration_s=12.0)
AWAY = CarlaVerdict(ran=False, code="BRIDGE_NOT_CONNECTED", message="Bridge BRG-1 chưa kết nối agent.")


def test_tokens_are_signed_for_one_bridge_and_expire() -> None:
    token = sign_bridge_token("s3cret", "BRG-1", 2_000)
    assert verify_bridge_token("s3cret", token, now=1_000) == "BRG-1"
    assert verify_bridge_token("s3cret", token, now=2_001) is None
    assert verify_bridge_token("other", token, now=1_000) is None
    assert verify_bridge_token("s3cret", token.replace("BRG-1", "BRG-2"), now=1_000) is None
    # Không có secret thì không Bridge nào kết nối được, dù nó gửi gì.
    assert verify_bridge_token("", sign_bridge_token("", "BRG-1", 2_000), now=1_000) is None


def test_a_crash_in_carla_keeps_the_scenario() -> None:
    bridges = FakeBridges(CRASH)
    result = generate(request(validator_bridge_uid="BRG-1"), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend(),
                      CarlaCheck(bridges, "optional", 90))
    assert result.status == "completed"
    scenario = result.scenarios[0]
    assert bridges.calls == [("BRG-1", scenario.xosc_sha256, 90)]
    assert scenario.carla_validation["collision"] is True and scenario.carla_validation["collision_count"] == 1



def test_the_carla_trace_is_saved_with_the_scenario_but_never_shown_to_the_llm() -> None:
    traced = CarlaVerdict(ran=True, collision=True, collision_count=1, scenario_duration_s=6.2, trace_gz_b64="H4sI-trace")
    assert "trace_gz_b64" not in traced.as_metrics()
    backend = FakeBackend()
    save_to = {"project_id": 1, "user_id": 2, "prompt": "Xe máy tạt đầu ô tô"}
    result = generate(request(validator_bridge_uid="BRG-1", save_to=save_to), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]),
                      backend, CarlaCheck(FakeBridges(traced), "optional", 90))
    assert result.status == "completed"
    [payload] = backend.saved
    assert payload["scenario"]["carla_trace"] == "H4sI-trace"
    assert "trace_gz_b64" not in payload["scenario"]["carla_validation"]
    # Câu trả lời của API bỏ trace (có thể rất lớn) ra ngoài.
    assert "carla_trace" not in result.scenarios[0].model_dump()


def test_no_crash_in_carla_goes_back_to_the_llm() -> None:
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)], [(SUBMIT_TOOL, VALID)]])
    result = generate(request(validator_bridge_uid="BRG-1"), llm, FakeBackend(), CarlaCheck(FakeBridges(MISS, CRASH), "optional", 90))
    assert result.status == "completed" and len(llm.sent) == 3
    [feedback] = tool_answers(llm, 3)
    assert feedback["valid"] is False and [issue["code"] for issue in feedback["issues"]] == ["NO_COLLISION_IN_CARLA"]


def test_hitting_something_else_on_carla_is_no_valid_crash() -> None:
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)], [(SUBMIT_TOOL, VALID)]])
    rail = CarlaVerdict(ran=True, collision=False, collision_count=1, collision_with="static.prop.guardrail",
                        scenario_duration_s=3.1)
    result = generate(request(validator_bridge_uid="BRG-1"), llm, FakeBackend(), CarlaCheck(FakeBridges(rail, CRASH), "optional", 90))
    assert result.status == "completed"
    [feedback] = tool_answers(llm, 3)
    assert "static.prop.guardrail" in feedback["issues"][0]["message"]


def test_no_crash_until_the_last_attempt_fails_the_run() -> None:
    # Năm lần LLM submit, rồi đến các structure mặc định của plan: mỗi cái đều chạy trên CARLA và không cái nào va chạm ở đó.
    llm = ScriptedLLM([READS, *[[(SUBMIT_TOOL, VALID)]] * 5])
    bridges = FakeBridges(*[MISS] * (5 + FALLBACK_CARLA_RUNS))
    result = generate(request(validator_bridge_uid="BRG-1"), llm, FakeBackend(), CarlaCheck(bridges, "optional", 90))
    assert result.status == "failed" and result.map_failures[0].code == "NO_VALID_PLAN"
    assert len(bridges.calls) == 5 + FALLBACK_CARLA_RUNS
    assert "NO_COLLISION_IN_CARLA" in result.map_failures[0].message


def test_a_default_structure_confirmed_by_carla_is_kept_after_the_llm_attempts() -> None:
    llm = ScriptedLLM([READS, *[[(SUBMIT_TOOL, VALID)]] * 5])
    bridges = FakeBridges(*[MISS] * 5, MISS, CRASH)
    result = generate(request(validator_bridge_uid="BRG-1"), llm, FakeBackend(), CarlaCheck(bridges, "optional", 90))
    assert result.status == "completed" and len(bridges.calls) == 7
    scenario = result.scenarios[0]
    assert scenario.carla_validation["collision"] is True and scenario.plan.tuning[0].startswith("FALLBACK: ")


def test_without_a_verdict_optional_saves_and_required_fails() -> None:
    backend = FakeBackend()
    kept = generate(request(validator_bridge_uid="BRG-1"), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), backend,
                    CarlaCheck(FakeBridges(AWAY), "optional", 90))
    assert kept.status == "completed" and kept.scenarios[0].carla_validation["code"] == "BRIDGE_NOT_CONNECTED"
    failed = generate(request(validator_bridge_uid="BRG-1"), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend(),
                      CarlaCheck(FakeBridges(AWAY), "required", 90))
    assert failed.status == "failed" and failed.map_failures[0].code == "CARLA_VALIDATION_UNAVAILABLE"
    unpaired = generate(request(), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend(),
                        CarlaCheck(FakeBridges(), "required", 90))
    assert unpaired.status == "failed" and unpaired.map_failures[0].code == "CARLA_VALIDATION_UNAVAILABLE"


def test_a_bridge_socket_answers_validate_requests(monkeypatch) -> None:
    from app import api

    class Settings:
        bridge_agent_secret = SecretStr("s3cret")

    registry = BridgeRegistry()
    monkeypatch.setattr(api, "get_settings", Settings)
    monkeypatch.setattr(api, "BRIDGES", registry)
    token = sign_bridge_token("s3cret", "BRG-1", 4_000_000_000)
    with TestClient(api.app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            client.websocket_connect("/v1/bridge/ws", headers={"Authorization": "Bearer bad"}).__enter__()
        assert refused.value.code == 1008
        with client.websocket_connect("/v1/bridge/ws", headers={"Authorization": f"Bearer {token}"}) as bridge:
            assert bridge.receive_json() == {"type": "agent.welcome", "bridge_uid": "BRG-1"}
            verdicts: list[CarlaVerdict] = []
            worker = threading.Thread(target=lambda: verdicts.append(registry.validate("BRG-1", "<OpenSCENARIO/>", "ab", 30)))
            worker.start()
            asked = bridge.receive_json()
            assert asked["type"] == "validate.request" and asked["xosc"] == "<OpenSCENARIO/>" and asked["timeout_s"] == 30
            bridge.send_json({"type": "validate.result", "request_id": asked["request_id"], "status": "ok",
                              "collision": True, "collision_count": 2, "scenario_duration_s": 4.5, "wall_time_ms": 9000})
            worker.join(5)
    assert verdicts == [CarlaVerdict(ran=True, collision=True, collision_count=2, scenario_duration_s=4.5, wall_time_ms=9000)]
    assert registry.validate("BRG-1", "x", "y", 1).code == "BRIDGE_NOT_CONNECTED"


SPAWN = CarlaVerdict(ran=False, code="SCENARIO_RUNNER_ERROR", message=(
    "Cannot spawn actor vehicle.audi.a2 at position Location(x=156.657227, y=302.533203, z=0.000000)\n"
    "WARNING: Not all actors were spawned\nError: Unable to add actors"))
SEGFAULT = CarlaVerdict(ran=False, code="SCENARIO_RUNNER_ERROR", message="ScenarioRunner không tạo báo cáo (exit -11).")


def test_a_runner_failure_is_run_again_and_a_case_without_a_carla_run_is_never_kept() -> None:
    # Đã gặp thực tế (TC-000160/161): ScenarioRunner không spawn được ego, hoặc bị crash (exit -11); các case vẫn được lưu
    # dù không có lần chạy nào, nên không có preview.
    once = FakeBridges(SEGFAULT, CRASH)
    result = generate(request(validator_bridge_uid="BRG-1"), ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)]]), FakeBackend(),
                      CarlaCheck(once, "optional", 90))
    assert result.status == "completed" and len(once.calls) == 2 and result.scenarios[0].carla_validation["ran"] is True
    # Hai lần cùng một lỗi: quay lại LLM để chọn chỗ khác, không lưu khi không có preview.
    llm = ScriptedLLM([READS, [(SUBMIT_TOOL, VALID)], [(SUBMIT_TOOL, VALID)]])
    bridges = FakeBridges(SPAWN, SPAWN, CRASH)
    result = generate(request(validator_bridge_uid="BRG-1"), llm, FakeBackend(), CarlaCheck(bridges, "optional", 90))
    assert result.status == "completed" and len(bridges.calls) == 3 and result.scenarios[0].carla_validation["ran"] is True
    [feedback] = tool_answers(llm, 3)
    assert [issue["code"] for issue in feedback["issues"]] == ["CARLA_SPAWN_FAILED"]
    assert "find_locations" in feedback["issues"][0]["message"]
