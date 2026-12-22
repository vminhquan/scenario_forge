from __future__ import annotations

import json

import httpx
from app.llm.tools import SUBMIT_TOOL, TOOLS, CatalogApi, CatalogTools, tool_result
from app.scenario.lanes import LaneGraph
from world import snapshot


def backend(handler) -> CatalogApi:
    client = httpx.Client(base_url="http://backend", headers={"X-API-Key": "k"}, transport=httpx.MockTransport(handler))
    return CatalogApi("http://backend", "k", client=client)


def recording(seen: list, answer: dict | None = None, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=answer if answer is not None else {"ok": True})
    return handler


SELECTED = snapshot("Town04", 108)
FIND = {"map_name": "Town04", "tags": None, "adjacent_lane": None, "min_adjacent_m": None, "min_path_m": None,
        "max_junction_ahead_m": None, "limit": 3}


def tools(seed: int | None = 3) -> CatalogTools:
    return CatalogTools([SELECTED.ref], seed=seed, graphs={"Town04": LaneGraph(SELECTED.catalog)})


def test_the_llm_is_offered_general_map_questions_and_the_submit():
    names = [spec["function"]["name"] for spec in CatalogTools.specs()]
    assert names == [*TOOLS, SUBMIT_TOOL] == ["find_locations", "describe_location", SUBMIT_TOOL]
    assert all(spec["function"]["strict"] for spec in CatalogTools.specs())


def test_find_locations_filters_on_what_any_behaviour_may_need():
    run = tools()
    every = json.loads(tool_result(run, "find_locations", json.dumps(FIND)))
    assert every["total_matching"] > 0 and len(every["starts"]) == 3
    right = json.loads(tool_result(run, "find_locations", json.dumps({**FIND, "adjacent_lane": "right", "min_adjacent_m": 80})))
    assert right["total_matching"] > 0 and all(item["right_lane_continues_m"] >= 80 for item in right["starts"])
    junction = json.loads(tool_result(run, "find_locations", json.dumps(
        {**FIND, "tags": ["intersection_4way_approach"], "max_junction_ahead_m": 50})))
    assert junction["total_matching"] > 0 and all(item["junction_ahead_m"] <= 50 for item in junction["starts"])
    single = json.loads(tool_result(run, "find_locations", json.dumps({**FIND, "tags": ["single_lane"]})))
    assert all(item["left_lanes_same_direction"] + item["right_lanes_same_direction"] == 0 for item in single["starts"])
    # Seed quyết định thứ tự câu trả lời, nên các case chạy song song được đề xuất những vị trí khác nhau.
    other = json.loads(tool_result(tools(seed=9), "find_locations", json.dumps(FIND)))
    assert other["starts"] != every["starts"]


def test_describe_location_profiles_the_way_on_the_actors_axis():
    answer = json.loads(tool_result(tools(), "describe_location", json.dumps(
        {"map_name": "Town04", "road_id": 1, "lane_id": -1, "s": 40, "ahead_m": 100, "behind_m": 20})))
    assert answer["location"]["right_lanes_same_direction"] == 1
    assert [row["ds_m"] for row in answer["profile"]] == [-20, 0, 20, 40, 60, 80, 100]
    assert all(row["lanes_right"] == 1 and row["lanes_left"] == 0 for row in answer["profile"])
    missing = json.loads(tool_result(tools(), "describe_location", json.dumps(
        {"map_name": "Town04", "road_id": 9, "lane_id": -1, "s": 0, "ahead_m": None, "behind_m": None})))
    assert "find_locations" in missing["error"]


def test_a_map_that_was_not_selected_or_an_unknown_tool_is_refused():
    error = json.loads(tool_result(tools(), "find_locations", json.dumps({**FIND, "map_name": "Town05"})))
    assert "Town04" in error["error"]
    assert "Không có tool" in json.loads(tool_result(tools(), "search_cut_in_sites", "{}"))["error"]


def test_save_posts_the_scenario_and_returns_the_id():
    seen = []
    assert backend(recording(seen, {"generation_id": 55}, 201)).save_scenario({"snapshot_id": 1}) == 55
    assert seen[0].method == "POST" and seen[0].url.path == "/api/v1/internal/agent/scenario-generations"
    assert seen[0].headers["X-API-Key"] == "k"
