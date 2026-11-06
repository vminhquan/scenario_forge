"""Bounded live verification of installed CARLA maps for motorcycle cut-in.

Each map earns VERIFIED only through an eligible observed CARLA run. This
changes the live world and restores the original map in a finally block.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from time import time

from src.services.active_testing import LocalScenarioSpec
from src.services.campaign_contract import CampaignSpec
from src.services.local_demo import LocalDemoService, template


def save(path: Path, report: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def verify_map(service: LocalDemoService, name: str, duration_s: float) -> dict:
    loaded = service.carla.load_map(name)
    if not loaded.get("ok"):
        return {"map": name, "status": "LOAD_FAILED", "error": loaded.get("error", loaded.get("status"))}
    catalog = service.refresh_maps()
    row = next((m for m in catalog["maps"] if m["map_name"] == name), None)
    if not row or not row.get("supported_scenario_capabilities"):
        return {"map": name, "status": "UNSUPPORTED", "reason": "No supported motorcycle blueprint/topology"}
    attempts = []
    for road_context in ("straight", "junction"):
        if road_context == "junction" and not row.get("junction_count"):
            continue
        prompt = "Motorcycle cut-in at an urban intersection in clear weather" if road_context == "junction" else "Motorcycle cut-in on an urban straight road in clear weather"
        seed = template(prompt, name, "motorcycle_cut_in")
        seed.duration_s = duration_s
        seed.trigger_policy = "distance"
        seed.ir.ego.road_type = "junction" if road_context == "junction" else "urban_straight"
        prepared = service.prepare(LocalScenarioSpec.model_validate(seed.model_dump(mode="json")),
                                   creator="map_verification")
        if not prepared["validation"]["valid"]:
            attempts.append({"road_context": road_context, "status": "SEED_INFEASIBLE",
                             "errors": prepared["validation"]["errors"]})
            continue
        campaign = CampaignSpec(
            name=f"Map verification {name} {road_context}",
            test_objective=prompt,
            odd_scope={"road_context": road_context, "weather": ["clear"], "road_surface": "dry"},
            target_critical_scenarios=1,
            simulation_budget=1,
            candidate_generation_limit=96,
            map_policy={"mode": "explicit", "map_name": name},
            created_by="map_verification",
            seed_scenario_id=seed.scenario_id,
            selection_strategy="random",
        )
        cid = service.create_campaign(campaign.model_dump(mode="json"))["id"]
        validation = service.validate_campaign(cid, require_live=True)
        if not validation["valid"]:
            attempts.append({"road_context": road_context, "status": "VALIDATION_FAILED",
                             "campaign_id": cid, "errors": validation["errors"]})
            continue
        result = service.run_campaign(cid)
        recorded = {run["run_id"]: run for run in service.memory.runs()}
        runs = [recorded[rid] for rid in result["runs"]]
        attempts.append({"road_context": road_context, "status": result["status"],
                         "campaign_id": cid, "counters": result["counters"],
                         "runs": [{"run_id": run["run_id"], "verdict": run["status"],
                                   "eligible": run.get("adaptive_evidence_eligible"),
                                   "quality_reasons": run.get("adaptive_evidence_reasons"),
                                   "simulation_started": run.get("simulation_started")}
                                  for run in runs]})
        if any(run.get("adaptive_evidence_eligible") is True for run in runs):
            break
        if result["status"] == "SYSTEM_ERROR":
            break
    status = next((m["verification_status"] for m in service.map_catalog.read()["maps"]
                   if m["map_name"] == name), "UNKNOWN")
    return {"map": name, "status": status, "attempts": attempts,
            "map_hash": row.get("map_hash"), "sampled_waypoints": row.get("sampled_waypoint_count")}


def main() -> None:
    root = Path(os.getenv("SFORGE_OUTPUT_DIR", "generated")) / "local_demo"
    duration_s = float(os.getenv("SFORGE_MAP_VERIFY_DURATION_S", "6"))
    if not 1 <= duration_s <= 15:
        raise ValueError("Map verification duration must be between 1 and 15 seconds")
    service = LocalDemoService(root)
    health = service.carla.health_check()
    if not health.get("ok") or not health.get("world_ticking"):
        raise RuntimeError("CARLA must already be running and ticking")
    original = health["map"].split("/")[-1]
    catalog = service.refresh_maps()
    requested = set(sys.argv[1:])
    names = [m["map_name"] for m in catalog["maps"]
             if m["availability"] and (not requested or m["map_name"] in requested)]
    if requested - set(names):
        raise ValueError("Requested maps are not available: " + ", ".join(sorted(requested - set(names))))
    # Preserve provenance for older catalog rows that predate verified_run_id.
    current = next(m for m in catalog["maps"] if m["map_name"] == original)
    if current.get("verification_status") == "VERIFIED" and not current.get("verified_run_id"):
        matches = [run for run in service.memory.runs()
                   if run.get("adaptive_evidence_eligible") is True
                   and (run.get("spec") or {}).get("ir", {}).get("map_name") == original
                   and (run.get("spec") or {}).get("world_hash") == current.get("map_hash")]
        if matches:
            service.map_catalog.mark_verified(original, current["map_hash"], matches[-1]["run_id"])
    report_path = root / (f"map_verification_{duration_s:g}s_retry_report.json" if requested else
                          f"map_verification_{duration_s:g}s_report.json")
    report = {"started_at_epoch_s": time(), "original_map": original, "maps": [],
              "scope": f"one or two bounded {duration_s:g} s motorcycle cut-in attempts per installed map",
              "verified_requires": "eligible observed CARLA run on matching OpenDRIVE hash"}
    save(report_path, report)
    try:
        for index, name in enumerate(names, 1):
            known = next(m for m in service.map_catalog.read()["maps"] if m["map_name"] == name)
            print(f"[{index}/{len(names)}] {name}: starting", flush=True)
            if name == original and known.get("verification_status") == "VERIFIED":
                item = {"map": name, "status": "VERIFIED", "note": "Existing eligible observed run",
                        "verified_run_id": known.get("verified_run_id"), "map_hash": known.get("map_hash")}
            else:
                try:
                    item = verify_map(service, name, duration_s)
                except Exception as exc:
                    item = {"map": name, "status": "ERROR", "error": str(exc)}
            report["maps"].append(item)
            save(report_path, report)
            print(f"[{index}/{len(names)}] {name}: {item['status']}", flush=True)
            if item["status"] in ("LOAD_FAILED", "ERROR"):
                state = service.carla.health_check()
                if not state.get("ok"):
                    report["aborted"] = "CARLA server no longer healthy"
                    break
    finally:
        state = service.carla.health_check()
        if state.get("ok") and state["map"].split("/")[-1] != original:
            restored = service.carla.load_map(original)
            report["restored_original_map"] = bool(restored.get("ok"))
            if restored.get("ok"):
                service.refresh_maps()
            else:
                report["restore_error"] = restored.get("error", restored.get("status"))
        else:
            report["restored_original_map"] = state.get("ok") is True
        report["finished_at_epoch_s"] = time()
        save(report_path, report)
        print("REPORT=" + str(report_path.resolve()), flush=True)
        print("RESTORED_ORIGINAL_MAP=" + str(report["restored_original_map"]), flush=True)


if __name__ == "__main__":
    main()
