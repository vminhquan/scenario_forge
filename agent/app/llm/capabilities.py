"""What the system can build, read from the code: the one source every LLM prompt gets its catalog from.

The system prompts only describe the role, the steps and the output; adding or removing a behaviour, an actor kind or
an action type changes this data, never a prompt.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from app.scenario.physics import LIMITS
from app.scenario.plan import BEHAVIOURS, ActorKind, Lighting, Road
from app.scenario.spec import ActionSpec

# Where actors can be: the scenario places vehicles on lanes by lane_offset from the ego (simulate, render).
PLACEMENT = ("Every actor is a vehicle on a driving lane that runs in the same direction as the ego's lane; the ego "
             "keeps its lane and drives straight on along its road.")
WeatherCondition = Literal["rain", "fog", "cloudy", "sunny", "wet", "dust"]  # app.scenario.environment.preset


def capabilities() -> dict[str, Any]:
    return {
        "placement": PLACEMENT,
        "actor_kinds": list(get_args(ActorKind)),
        "actor_actions": list(get_args(ActionSpec.model_fields["type"].annotation)),
        "behaviours": {key: {"label": info.label, "how": info.recipe, "needs_adjacent_lane": info.adjacent_lane}
                       for key, info in BEHAVIOURS.items()},
        "roads": list(get_args(Road)),
        "lighting": list(get_args(Lighting)),
        "weather_conditions": list(get_args(WeatherCondition)),
        "actor_limits": {kind: {"max_speed_kmh": item.max_speed_kmh, "max_decel_mps2": item.max_decel_mps2}
                         for kind, item in LIMITS.items()},
    }
