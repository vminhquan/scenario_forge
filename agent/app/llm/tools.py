"""Tools of the composing LLM node. None of them contains an LLM, and none is tied to one kind of scenario.

- find_locations: where the ego can start, filtered by what any behaviour may need (road kind, a neighbouring lane on
  a side and how far it continues, a junction ahead, path length).
- describe_location: the ego's way around a position, on the same ds_m axis the actors use: lanes on each side,
  junctions, markings. Enough to place any actor on a real lane.
Both are answered from the lane graph of the snapshot the run received, so they cost no Backend round trip.

``submit_scenario`` (a ScenarioSpec) is how the LLM says it has enough information: the graph routes it to
``build_xosc``, which checks it by simulation and renders the XOSC. Whether the prompt can be built at all was decided
by the planner before this loop.
"""

from __future__ import annotations

import json
from typing import Any, Literal

import httpx
from app.catalog.models import SnapshotRef
from app.scenario.explore import describe, find_starts, lane_profile
from app.scenario.lanes import LaneGraph
from app.scenario.spec import ScenarioSpec
from openai import pydantic_function_tool
from pydantic import BaseModel, Field, ValidationError

# Fields are all required with null meaning "not set": the API's strict tool schema does not allow defaults.

SUBMIT_TOOL = "submit_scenario"
LocationTag = Literal["straight", "gentle_curve", "curve", "junction_approach", "intersection_4way_approach",
                      "multi_lane", "single_lane", "roadside_parking_left", "roadside_parking_right", "outer_lane_left",
                      "outer_lane_right"]


class FindLocations(BaseModel):
    """Find start positions for the ego on every driving lane of the map (order shuffled per variant). Each has tags, the
    distance it can drive on, the junction ahead, the number of same-direction lanes on the left/right and how far each
    adjacent lane continues. Set only the filters case_plan needs; with 0 results drop an optional filter."""

    map_name: str = Field(description="The map of case_plan.")
    tags: list[LocationTag] | None = Field(description="All must be present. curve/straight/junction_approach/"
                                                       "intersection_4way_approach from case_plan.road; "
                                                       "roadside_parking_<side>: a shoulder or parking lane beyond the "
                                                       "driving lanes on that side, where a vehicle can park; "
                                                       "outer_lane_<side>: no other driving lane between the ego's "
                                                       "lane and the road edge on that side (a pedestrian there steps "
                                                       "straight into the ego's lane).")
    adjacent_lane: Literal["left", "right", "either"] | None = Field(
        description="A same-direction lane next to the ego on this side (case_plan.side, or either when side is null). "
                    "Null when the behaviour needs no adjacent lane.")
    min_adjacent_m: float | None = Field(description="The adjacent lane must continue at least this far ahead (m), enough "
                                                     "to reach the lane change, usually 60-100. Null when not needed.")
    min_path_m: float | None = Field(description="Least distance the ego can drive on (m), about speed × duration + 50.")
    max_junction_ahead_m: float | None = Field(description="A junction ahead within this distance (m), when case_plan.road "
                                                           "is junction_approach/intersection_4way_approach. Null otherwise.")
    limit: int | None = Field(description="Number of positions returned, 1-20 (default 10).")


class DescribeLocation(BaseModel):
    """The ego's way around a position every 20 m along ds_m (the axis actors are placed on: + ahead, - behind):
    road/lane/s, same-direction lanes on the left/right, inside a junction or not, markings; plus the junction ahead and
    the curvature."""

    map_name: str = Field(description="The map of case_plan.")
    road_id: int
    lane_id: int
    s: float
    ahead_m: float | None = Field(description="How far ahead to look (m, at most 300; default 150).")
    behind_m: float | None = Field(description="How far behind to look (m, at most 100; default 40).")


TOOLS: dict[str, type[BaseModel]] = {"find_locations": FindLocations, "describe_location": DescribeLocation}


class ToolError(RuntimeError):
    pass


class CatalogApi:
    """The Backend's internal endpoint for the Agent: the scenario save."""

    def __init__(self, base_url: str, api_key: str | None, *, timeout: float = 10.0, client: httpx.Client | None = None):
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout)

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, f"/api/v1/internal/agent{path}", **kwargs)
        except httpx.HTTPError as exc:
            raise ToolError(f"Backend không phản hồi: {type(exc).__name__}") from exc
        if response.status_code == 404:
            raise ToolError("Không tìm thấy dữ liệu yêu cầu trong snapshot.")
        if response.status_code not in (200, 201):
            raise ToolError(f"Backend trả lỗi {response.status_code}.")
        return response.json()

    def save_scenario(self, payload: dict[str, Any]) -> int:
        return int(self._request("POST", "/scenario-generations", json=payload)["generation_id"])


def _spec(model: type[BaseModel], name: str) -> dict[str, Any]:
    return pydantic_function_tool(model, name=name)


def _arguments(model: type[BaseModel], arguments: str) -> BaseModel:
    try:
        return model.model_validate_json(arguments)
    except ValidationError as exc:
        raise ToolError(f"Tham số không hợp lệ: {exc.errors()[0]['msg']}") from exc


class CatalogTools:
    """Runs the map questions of this run on the lane graphs of the selected snapshots."""

    def __init__(self, refs: list[SnapshotRef], *, seed: int | None = None, graphs: dict[str, LaneGraph] | None = None):
        self._seed, self._graphs = seed, graphs or {}
        self._maps = {ref.map_name for ref in refs}

    @staticmethod
    def specs() -> list[dict[str, Any]]:
        return [*(_spec(model, name) for name, model in TOOLS.items()), _spec(ScenarioSpec, SUBMIT_TOOL)]

    def run(self, name: str, arguments: str) -> dict[str, Any]:
        model = TOOLS.get(name)
        if model is None:
            raise ToolError(f"Không có tool {name}.")
        args = _arguments(model, arguments)
        if args.map_name not in self._maps:
            raise ToolError(f"Map phải là một trong: {', '.join(sorted(self._maps))}.")
        graph = self._graphs.get(args.map_name)
        if graph is None:
            raise ToolError("Chưa có dữ liệu làn đường của map này.")
        if name == "find_locations":
            return find_starts(graph, tags=list(args.tags or []), min_path_m=args.min_path_m, adjacent_lane=args.adjacent_lane,
                               min_adjacent_m=args.min_adjacent_m, max_junction_ahead_m=args.max_junction_ahead_m,
                               seed=self._seed, limit=args.limit)
        ahead = min(max(args.ahead_m or 150.0, 20.0), 300.0)
        behind = min(max(args.behind_m if args.behind_m is not None else 40.0, 0.0), 100.0)
        found = lane_profile(graph, args.road_id, args.lane_id, args.s, ahead, behind)
        if found is None:
            raise ToolError("Không có làn xe chạy tại vị trí này; lấy vị trí từ find_locations.")
        return {"location": describe(graph, args.road_id, args.lane_id, args.s).as_dict(), **found}


def tool_result(tools: CatalogTools, name: str, arguments: str) -> str:
    """JSON for the tool message; failures are reported to the model instead of aborting the generation."""
    try:
        result = tools.run(name, arguments)
    except ToolError as exc:
        result = {"error": str(exc)}
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))
