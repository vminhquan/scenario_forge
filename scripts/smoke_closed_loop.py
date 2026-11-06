"""One bounded live CARLA smoke run for the canonical campaign workflow."""
import json
from pathlib import Path

from src.services.campaign_contract import CampaignSpec
from src.services.local_demo import LocalDemoService


def main():
    root = Path(__file__).resolve().parents[1] / "generated" / "local_demo"
    service = LocalDemoService(root)
    duration = 12.0
    spec = CampaignSpec(
        name=f"Live CARLA closed-loop smoke {duration:g}s 2026-10-02",
        test_objective="Motorcycle cut-in at an urban junction in clear weather",
        target_critical_scenarios=1,
        simulation_budget=1,
        candidate_generation_limit=96,
        map_policy={"mode": "explicit", "map_name": "Town10HD_Opt"},
        created_by="scenarioforge_live_smoke",
        selection_strategy="random",
        seed_planner_mode="none",
    )
    campaign = service.create_campaign(spec.model_dump(mode="json"))
    cid = campaign["id"]
    print("CAMPAIGN_ID=" + cid, flush=True)
    validation = service.validate_campaign(cid, require_live=True)
    print("VALIDATION=" + json.dumps(validation, ensure_ascii=False), flush=True)
    if not validation["valid"]:
        raise RuntimeError("Live campaign validation failed")
    result = service.run_campaign(cid)
    recorded = {run["run_id"]: run for run in service.memory.runs()}
    runs = [recorded[rid] for rid in result["runs"]]
    summary = {
        "campaign_id": cid,
        "status": result["status"],
        "counters": result["counters"],
        "shortlist_count": len(result.get("shortlist", [])),
        "runs": [
            {
                "run_id": run["run_id"],
                "scenario_id": run["scenario_id"],
                "status": run["status"],
                "simulation_started": run.get("simulation_started"),
                "adaptive_evidence_eligible": run.get("adaptive_evidence_eligible"),
                "artifact_dir": run.get("artifact_dir"),
                "metrics": {key: (run.get("metrics") or {}).get(key) for key in (
                    "collision", "min_ttc_proxy", "min_projected_surface_gap",
                    "valid_test_exposure", "total_ticks", "runtime_s")},
                "reasons": (run.get("evaluation") or {}).get("reasons"),
                "error": (run.get("execution") or {}).get("error"),
            }
            for run in runs
        ],
        "error": result.get("error"),
    }
    print("LIVE_SMOKE_RESULT=" + json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
