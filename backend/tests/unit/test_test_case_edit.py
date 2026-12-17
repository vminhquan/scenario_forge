"""In-place edit of a test case: a null field keeps its value, an empty description clears it."""

from __future__ import annotations

from app.modules.identity.dependencies import Principal
from app.modules.testcase import schemas, service
from app.shared.infrastructure import models
from app.shared.infrastructure.models import DangerLevel, ResponsibilityCode, RoleCode

EDITOR = Principal(id=1, email="a@b.c", project_id=1, role=RoleCode.MEMBER,
                   responsibilities=frozenset({ResponsibilityCode.TESTCASE_CREATE}), is_project_owner=False)


def case() -> models.TestCase:
    return models.TestCase(id=7, project_id=1, case_key="TC-000007", title="Tạt đầu", description="Mô tả cũ",
                    status=models.TestCaseStatus.APPROVED, map_code="Town01", ego_vehicle_code="vehicle.audi.a2",
                    adversary_type="motorcycle", environment_code="ClearNoon", danger_level=DangerLevel.HIGH,
                    scenario_input={}, revision=1, tags=[], locked_at=None)


async def edit(monkeypatch, target: models.TestCase, **changes) -> bool:
    async def nothing(*_args, **_kwargs) -> None:
        return None
    monkeypatch.setattr(service, "index_keyword_document", nothing)
    monkeypatch.setattr(service, "record_audit", nothing)
    return await service.edit_test_case(None, target, schemas.TestCaseUpdate(expected_revision=1, **changes), EDITOR)


async def test_an_empty_description_clears_it(monkeypatch) -> None:
    target = case()
    assert await edit(monkeypatch, target, description="") is True
    assert target.description is None and target.status is models.TestCaseStatus.PENDING and target.revision == 2


async def test_a_null_description_keeps_it(monkeypatch) -> None:
    target = case()
    assert await edit(monkeypatch, target, description=None) is False
    assert target.description == "Mô tả cũ" and target.revision == 1
