"""Delete the test cases of a behaviour the Agent no longer generates, with what hangs off them.

    python -m app.purge_behaviour --behaviour rear_approach            # dry run: in ra những gì sẽ bị xóa
    python -m app.purge_behaviour --behaviour rear_approach --apply    # xóa, trong một transaction

Behaviour của một case là scenario_input.test_spec.test_scenario.behaviour (case plan của planner). Bị xóa cùng mỗi
case: run job và kết quả của nó (kèm artifact), suite item, decision, liên kết tag, search document và artifact XOSC.
Generation đã được chấp nhận thành một trong các case này vẫn giữ dòng, nhưng mất liên kết. Audit log và
builder session là lịch sử nên được giữ; suite run giữ dòng và bộ đếm.
"""
from __future__ import annotations

import argparse
import asyncio
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infrastructure.db import SessionFactory
from app.shared.infrastructure.models import (
    Artifact,
    RunJob,
    RunResult,
    RunResultArtifact,
    ScenarioGeneration,
    TestCase,
    TestSuiteItem,
)


async def collect(session: AsyncSession, behaviour: str) -> dict[str, Any]:
    """Những gì sẽ bị xóa: id theo từng bảng và (id, project, title) của các case."""
    path = TestCase.scenario_input["test_spec"]["test_scenario"]["behaviour"].astext
    cases = (await session.execute(
        select(TestCase.id, TestCase.project_id, TestCase.title, TestCase.xosc_artifact_id).where(path == behaviour)
        .order_by(TestCase.id))).all()
    ids = [row.id for row in cases]
    results = (await session.scalars(select(RunResult.id).where(RunResult.test_case_id.in_(ids)))).all()
    run_artifacts = (await session.scalars(
        select(RunResultArtifact.artifact_id).where(RunResultArtifact.run_result_id.in_(results)))).all()
    artifacts = {row.xosc_artifact_id for row in cases if row.xosc_artifact_id} | set(run_artifacts)
    # Artifact mà case hoặc run khác còn trỏ tới thì được giữ.
    kept = set((await session.scalars(select(TestCase.xosc_artifact_id).where(
        TestCase.xosc_artifact_id.in_(artifacts), TestCase.id.not_in(ids)))).all())
    kept |= set((await session.scalars(select(RunResultArtifact.artifact_id).where(
        RunResultArtifact.artifact_id.in_(artifacts), RunResultArtifact.run_result_id.not_in(results)))).all())
    return {
        "cases": [(row.id, row.project_id, row.title) for row in cases],
        "run_jobs": (await session.scalars(select(RunJob.id).where(RunJob.test_case_id.in_(ids)))).all(),
        "run_results": results,
        "suite_items": (await session.execute(
            select(TestSuiteItem.suite_id, TestSuiteItem.test_case_id).where(TestSuiteItem.test_case_id.in_(ids)))).all(),
        "generations_unlinked": (await session.scalars(
            select(ScenarioGeneration.id).where(ScenarioGeneration.accepted_test_case_id.in_(ids)))).all(),
        "artifacts": sorted(artifacts - kept),
    }


async def purge(session: AsyncSession, found: dict[str, Any]) -> None:
    ids = [case[0] for case in found["cases"]]
    await session.execute(update(ScenarioGeneration).where(ScenarioGeneration.accepted_test_case_id.in_(ids))
                          .values(accepted_test_case_id=None))
    await session.execute(delete(TestSuiteItem).where(TestSuiteItem.test_case_id.in_(ids)))
    # Kết quả (và liên kết artifact của nó) bị xóa theo job (ON DELETE CASCADE); kết quả không tồn tại lâu hơn job.
    await session.execute(delete(RunResult).where(RunResult.test_case_id.in_(ids)))
    await session.execute(delete(RunJob).where(RunJob.test_case_id.in_(ids)))
    # Decision, liên kết tag và search document bị xóa dây chuyền theo case.
    await session.execute(delete(TestCase).where(TestCase.id.in_(ids)))
    await session.execute(delete(Artifact).where(Artifact.id.in_(found["artifacts"])))


async def run(behaviour: str, apply: bool) -> dict[str, Any]:
    async with SessionFactory() as session:
        found = await collect(session, behaviour)
        report(behaviour, found, apply)
        if apply and found["cases"]:
            await purge(session, found)
            await session.commit()
            print("Deleted.")
        return found


def report(behaviour: str, found: dict[str, Any], apply: bool) -> None:
    print(f"{'APPLY' if apply else 'DRY RUN'}: test cases with behaviour={behaviour}: {len(found['cases'])}")
    for case_id, project_id, title in found["cases"]:
        print(f"  case {case_id} · project {project_id} · {title}")
    print(f"run jobs: {len(found['run_jobs'])} · run results: {len(found['run_results'])} · "
          f"suite items: {len(found['suite_items'])} · artifacts: {len(found['artifacts'])} · "
          f"generations unlinked: {len(found['generations_unlinked'])}")
    if not apply:
        print("Nothing deleted. Run again with --apply to delete.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--behaviour", required=True)
    parser.add_argument("--apply", action="store_true", help="delete (default: dry run)")
    args = parser.parse_args()
    asyncio.run(run(args.behaviour, args.apply))


if __name__ == "__main__":
    main()
