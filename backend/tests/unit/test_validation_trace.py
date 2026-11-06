from __future__ import annotations

import base64
import gzip
import json

from app.modules.generation.validation_trace import read_case_trace, store_validation_trace, trace_artifact_id, unpack_trace
from app.shared.infrastructure.models import Artifact, ArtifactKind
from app.shared.infrastructure.models import TestCase as CaseRow

TRACE = {"schema": "trace.v1", "map_name": "Town03", "hz": 20, "actors": {}, "frames": [{"t": 0.0, "a": []}], "events": []}


def packed(value: object) -> str:
    return base64.b64encode(gzip.compress(json.dumps(value).encode())).decode()


class FakeSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, item: object) -> None:
        self.added.append(item)


def test_unpacks_a_trace_v1_and_ignores_anything_else() -> None:
    assert unpack_trace(packed(TRACE))[1] == TRACE
    assert unpack_trace(packed({"schema": "other", "frames": []})) is None
    assert unpack_trace("not base64 !!") is None
    assert unpack_trace(base64.b64encode(b"not gzip").decode()) is None


def test_the_stored_trace_is_tied_to_the_xosc_it_recorded() -> None:
    session = FakeSession()
    artifact = store_validation_trace(session, 6, 2, packed(TRACE), "a" * 64)
    assert session.added == [artifact] and artifact.kind == ArtifactKind.TRACE
    assert artifact.metadata_["source"] == "validation" and artifact.metadata_["frames"] == 1
    assert store_validation_trace(FakeSession(), 6, 2, "broken", "a" * 64) is None

    artifact.id = 41
    case = CaseRow(project_id=6, xosc_sha256="a" * 64, scenario_input={"validation": {"carla": {"trace_artifact_id": 41}}})
    assert trace_artifact_id(case) == 41
    assert read_case_trace(artifact, case) == TRACE
    # Edited case (another XOSC) or another project: no preview.
    assert read_case_trace(artifact, CaseRow(project_id=6, xosc_sha256="b" * 64)) is None
    assert read_case_trace(artifact, CaseRow(project_id=7, xosc_sha256="a" * 64)) is None
    assert trace_artifact_id(CaseRow(scenario_input={"validation": {"carla": None}})) is None


def test_other_artifacts_are_not_previews() -> None:
    xosc = Artifact(project_id=6, kind=ArtifactKind.XOSC, content=b"", metadata_={"xosc_sha256": "a" * 64})
    assert read_case_trace(xosc, CaseRow(project_id=6, xosc_sha256="a" * 64)) is None
