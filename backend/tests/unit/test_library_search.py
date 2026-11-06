from __future__ import annotations

from app.modules.search.library import keyword_score
from app.modules.testcase.service import scenario_lines


def test_keyword_score_ignores_diacritics_and_counts_prompt_words_found() -> None:
    words = {"xe", "may", "mua"}  # normalize("xe máy mưa")
    assert keyword_score(words, "Xe máy tạt đầu khi trời mưa") == 1.0
    assert keyword_score(words, "Xe đạp băng qua đường") == 1 / 3
    assert keyword_score(set(), "anything") == 0.0


def test_scenario_lines_describe_the_generated_scenario_in_words() -> None:
    lines = scenario_lines({"scenario_ir": {
        "ego": {"blueprint": "vehicle.audi.a2", "speed_kmh": 50.0, "road_type": "urban_road"},
        "actors": [{"actor_type": "motorcycle", "blueprint": "vehicle.harley-davidson.low_rider",
                    "trigger": "lane_change", "speed_kmh": 45.0, "critical": True}],
        "weather": "clear", "weather_preset": "ClearNoon", "time_of_day_hour": 12.0,
    }})
    assert lines == [
        "Ego: vehicle.audi.a2 at 50.0 km/h on urban_road",
        "Actor: motorcycle vehicle.harley-davidson.low_rider, maneuver lane_change at 45.0 km/h, critical",
        "Weather: clear, ClearNoon",
        "Time of day: 12.0h",
    ]
    assert scenario_lines({}) == [] and scenario_lines({"scenario_ir": "broken"}) == []
