"""Runtime-mode filters (docs/07-bridge-va-chay-kich-ban.md) compile to the SQL the lists rely on."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.modules.runtime.scope import case_in_mode, effective, run_in_mode, snapshot_in_mode
from app.modules.runtime.service import unfinished_shared_runs
from app.shared.infrastructure.models import CarlaCatalogSnapshot, RuntimeMode
from app.shared.infrastructure.models import TestCase as Case
from app.shared.infrastructure.models import TestSuiteRun as SuiteRun


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_a_project_that_has_not_chosen_filters_like_own() -> None:
    assert effective(None) is RuntimeMode.OWN
    assert sql(select(Case.id).where(case_in_mode(None))) == sql(select(Case.id).where(case_in_mode(RuntimeMode.OWN)))


def test_shared_cases_are_those_generated_on_the_shared_machines_maps() -> None:
    shared = sql(select(Case.id).where(case_in_mode(RuntimeMode.SHARED)))
    assert "bridges.is_shared IS true" in shared and "'DEFAULT'" in shared
    own = sql(select(Case.id).where(case_in_mode(RuntimeMode.OWN)))
    # Hand-written cases (no CARLA data) belong to OWN.
    assert "test_cases.catalog_snapshot_id IS NULL OR" in own and "test_cases.catalog_snapshot_id NOT IN" in own


def test_own_snapshots_are_the_projects_and_shared_ones_are_global() -> None:
    own = sql(select(CarlaCatalogSnapshot.id).where(snapshot_in_mode(7, RuntimeMode.OWN)))
    assert "carla_catalog_snapshots.project_id = 7" in own and "'DEFAULT'" not in own
    shared = sql(select(CarlaCatalogSnapshot.id).where(snapshot_in_mode(7, RuntimeMode.SHARED)))
    assert "project_id = 7" not in shared and "bridges.is_shared IS true" in shared


def test_runs_follow_their_target_and_legacy_bridge_runs_count_as_own() -> None:
    assert "test_suite_runs.target = 'SHARED'" in sql(select(SuiteRun.id).where(run_in_mode(RuntimeMode.SHARED)))
    own = sql(select(SuiteRun.id).where(run_in_mode(RuntimeMode.OWN)))
    assert "test_suite_runs.target IS NULL AND test_suite_runs.bridge_connection_id IS NOT NULL" in own


def test_the_shared_queue_is_oldest_first() -> None:
    queue = sql(unfinished_shared_runs())
    assert "test_suite_runs.target = 'SHARED'" in queue and queue.rstrip().endswith("ORDER BY test_suite_runs.id")
