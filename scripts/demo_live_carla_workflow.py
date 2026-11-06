"""Run one human-gated ScenarioForge workflow against a local CARLA server.

This command automates the two API decisions with distinct demo identities. It
must only be used for a local demonstration; production review requires real
authenticated human operators.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.routes import BackendServices, create_app


def main() -> None:
    root = Path("output") / f"live_demo_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    root.mkdir(parents=True, exist_ok=True)
    services = BackendServices(
        db_path=root / "registry.db", library_root=root / "library",
        output_dir=root / "generated", rag_location=":memory:",
    )
    client = TestClient(create_app(services))

    def post(path: str, payload: dict) -> dict:
        response = client.post(path, json=payload)
        data = response.json()
        if response.status_code >= 400:
            raise RuntimeError(f"{path}: HTTP {response.status_code}: {data}")
        return data

    try:
        started = post("/api/v1/workflows", {
            "prompt": "Xe máy tạt đầu xe ego tại ngã tư Town03 khi trời mưa nhẹ",
            "creator": "demo_creator", "offline_mode": True,
        })
        workflow_id = started["id"]
        confirmed = post(f"/api/v1/workflows/{workflow_id}/intent", {
            "action": "confirm", "operator": "demo_creator",
        })
        approved = post(f"/api/v1/workflows/{workflow_id}/review", {
            "action": "approve", "reviewer": "demo_safety_reviewer",
            "notes": "Local API integration demo; validated IR and script",
        })
        run = post(f"/api/v1/workflows/{workflow_id}/runs", {
            "execute_carla": True, "policy_id": "carla_autopilot",
        })
        detail = client.get(f"/api/v1/workflows/{workflow_id}").json()
        report = {
            "workflow_id": workflow_id,
            "scenario_id": approved["scenario_id"],
            "steps": [started["status"], confirmed["status"], approved["status"], run["status"]],
            "run": run,
            "campaign": detail.get("campaign"),
        }
        if run["status"] == "COMPLETED":
            report["next_candidate"] = post(f"/api/v1/workflows/{workflow_id}/next-candidate", {
                "creator": "demo_creator", "strategy": "feedback",
            })
        report_path = root / "report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"report_path": str(report_path), "steps": report["steps"],
                          "summary": run.get("summary"), "error": run.get("error")}, ensure_ascii=False, indent=2))
        if run["status"] != "COMPLETED":
            raise SystemExit(1)
    finally:
        client.close()


if __name__ == "__main__":
    main()
