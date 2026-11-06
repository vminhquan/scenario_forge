"""trace.v1 of the CARLA validation run (no-brain ego) that agent2 got from the Bridge: the test case preview.

agent2 sends it base64(gzip(json)) with the saved scenario; it is kept as a TRACE artifact and its id goes into
result.validation.carla.trace_artifact_id, which save_generation_as_case copies into scenario_input.
"""
from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import json
import logging
import zlib
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.infrastructure.models import Artifact, ArtifactKind, TestCase

log = logging.getLogger(__name__)

# Same bound as the Bridge sends (VALIDATION_TRACE_MAX_BYTES); a trace unpacks to a few MB at most.
MAX_PACKED_BYTES = 4_000_000
MAX_UNPACKED_BYTES = 64_000_000


def unpack_trace(packed_b64: str) -> tuple[bytes, dict[str, Any]] | None:
    """(gzip bytes, trace) when `packed_b64` is a well-formed trace.v1; None otherwise (logged, never raised)."""
    try:
        packed = base64.b64decode(packed_b64, validate=True)
        if len(packed) > MAX_PACKED_BYTES:
            raise ValueError("trace too large")
        raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(packed, MAX_UNPACKED_BYTES)
        trace = json.loads(raw)
    except (binascii.Error, ValueError, zlib.error) as exc:
        log.warning("Ignoring the validation trace: %s", exc)
        return None
    if not isinstance(trace, dict) or trace.get("schema") != "trace.v1" or not isinstance(trace.get("frames"), list):
        log.warning("Ignoring the validation trace: not trace.v1")
        return None
    return packed, trace


def store_validation_trace(
    session: AsyncSession, project_id: int, created_by: int, packed_b64: str, xosc_sha256: str
) -> Artifact | None:
    unpacked = unpack_trace(packed_b64)
    if unpacked is None:
        return None
    packed, trace = unpacked
    artifact = Artifact(
        project_id=project_id, kind=ArtifactKind.TRACE, original_name=f"validation-trace-{xosc_sha256[:12]}.json.gz",
        content_type="application/gzip", content=packed, size_bytes=len(packed), sha256=hashlib.sha256(packed).hexdigest(),
        created_by=created_by,
        # xosc_sha256: the preview only stands for this exact XOSC (an edited case drops it).
        metadata_={"schema": "trace.v1", "source": "validation", "frames": len(trace["frames"]), "xosc_sha256": xosc_sha256},
    )
    session.add(artifact)
    return artifact


def trace_artifact_id(case: TestCase) -> int | None:
    carla = ((case.scenario_input or {}).get("validation") or {}).get("carla") or {}
    value = carla.get("trace_artifact_id")
    return value if isinstance(value, int) else None


def read_case_trace(artifact: Artifact | None, case: TestCase) -> dict[str, Any] | None:
    """The preview trace of `case`, or None when missing or recorded for another XOSC (the case was edited)."""
    if artifact is None or artifact.project_id != case.project_id or artifact.kind != ArtifactKind.TRACE:
        return None
    if (artifact.metadata_ or {}).get("xosc_sha256") != case.xosc_sha256:
        return None
    return json.loads(gzip.decompress(artifact.content))
