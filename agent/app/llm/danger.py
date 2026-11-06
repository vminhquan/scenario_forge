"""How dangerous a built test case is, judged by the LLM from what was measured (not from the intent).

Every kept case collides when the ego does not react, so "dangerous" here means how hard the incident is to avoid for
a reasonable ADS: the time and distance it has once the actor gets in its way, how fast it closes in, and what
weather, light and road make perception and braking harder. One small call per kept case; no thresholds in code.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from app.scenario.plan import BEHAVIOURS, CasePlan
from app.scenario.spec import ScenarioPlan
from openai import pydantic_function_tool
from pydantic import BaseModel, Field, ValidationError

DANGER_TOOL = "rate_danger"

SYSTEM = """Bạn đánh giá MỨC NGUY HIỂM của một test case kiểm thử ô tô tự lái (ego) đã dựng và đo bằng mô phỏng.
Mọi case đều va chạm khi ego KHÔNG phản ứng, nên nguy hiểm ở đây là MỨC KHÓ TRÁNH đối với một hệ thống lái tự động
phản ứng hợp lý: nó còn bao nhiêu thời gian và khoảng cách để xử lý kể từ lúc tác nhân đi vào đường của ego, tốc độ
áp sát, và điều kiện làm khó nhận biết hoặc khó phanh (đêm, mưa, sương/bụi, mặt đường ướt/trơn, xe nhỏ khó thấy,
bị che khuất, khúc cua, giao lộ).

Thang mức (chọn một):
- LOW: còn nhiều thời gian và khoảng cách, điều kiện thuận lợi; phanh bình thường là tránh được.
- MEDIUM: cần phản ứng kịp thời, phanh mạnh vừa phải; điều kiện bình thường hoặc hơi khó.
- HIGH: thời gian xử lý ngắn hoặc tốc độ áp sát lớn, cần phanh gấp/đánh lái; hoặc điều kiện khó làm chậm nhận biết.
- CRITICAL: gần như không kịp: thời gian lúc tác nhân vào đường rất ngắn so với tốc độ, hoặc nhiều yếu tố khó cùng lúc.
Cân nhắc tổng thể các số đo và bối cảnh, không dựa vào một con số. Gọi rate_danger với level và reason: 1-2 câu tiếng
Việt nêu các yếu tố quyết định, kèm số đo chính (ví dụ TTC lúc vào làn, tốc độ áp sát)."""


class RateDanger(BaseModel):
    """Mức nguy hiểm (mức khó tránh) của test case."""

    level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    reason: str = Field(description="1-2 câu tiếng Việt: yếu tố quyết định và số đo chính.")


def facts(plan: ScenarioPlan, case: CasePlan | None, carla: dict[str, Any] | None) -> dict[str, Any]:
    critical = next((actor for actor in plan.actors if actor.id == plan.critical_actor), None)
    environment = plan.environment
    return {
        "behaviour": {"key": case.behaviour, "label": BEHAVIOURS[case.behaviour].label} if case else None,
        "road": case.road if case else None,
        "ego": {"speed_kmh": plan.ego.speed_kmh},
        "critical_actor": {"kind": critical.kind, "speed_kmh": critical.speed_kmh,
                           "length_m": critical.length_m, "width_m": critical.width_m} if critical else None,
        "other_actors": [{"kind": actor.kind, "speed_kmh": actor.speed_kmh} for actor in plan.actors
                         if actor.id != plan.critical_actor],
        "actions_of_critical": [{"type": action.type, "at_time_s": action.at_time_s,
                                 "acceleration_mps2": action.acceleration_mps2, "target_speed_kmh": action.target_speed_kmh}
                                for action in plan.actions if action.actor == plan.critical_actor],
        "environment": {"weather": environment.weather_conditions, "lighting": environment.lighting,
                        "road_surface": environment.road_surface, "friction": environment.friction_scale_factor},
        # Simulation with a non-reacting ego: entry_ttc_s = TTC when the actor gets in the ego's way.
        "measured": plan.metrics,
        "carla": {key: (carla or {}).get(key) for key in ("ran", "collision", "scenario_duration_s")} if carla else None,
    }


def rate(llm: Any, plan: ScenarioPlan, case: CasePlan | None, carla: dict[str, Any] | None) -> tuple[RateDanger | None, dict]:
    """(rating, token usage); None when the model gives no usable answer (the case is kept without a rating)."""
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(facts(plan, case, carla), ensure_ascii=False)}]
    message = llm.chat(messages, [pydantic_function_tool(RateDanger, name=DANGER_TOOL)],
                       {"type": "function", "function": {"name": DANGER_TOOL}})
    usage = dict(getattr(llm, "last_usage", None) or {})
    try:
        return RateDanger.model_validate_json(message["tool_calls"][0]["function"]["arguments"]), usage
    except (ValidationError, IndexError, KeyError):
        return None, usage
