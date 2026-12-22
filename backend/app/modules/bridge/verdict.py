"""Đánh giá run trên simulator theo tiêu chí va chạm của ego, kể cả báo cáo từ các Bridge cũ.

Bridge nào biết critical actor (metrics["critical_actor"]) thì đã tự đánh giá run theo thứ mà ego đâm phải:
giữ nguyên verdict của nó. Bridge cũ và file XOSC cũ được đánh giá theo số lần CollisionTest."""

from __future__ import annotations

import math
from typing import Any

from app.shared.infrastructure.models import RunVerdict


def collision_count(metrics: dict[str, Any]) -> float | None:
    tests = [item for item in (metrics.get("criteria") or []) if isinstance(item, dict)
             and item.get("name") == "CollisionTest"]
    if not tests:
        return None
    try:
        counts = [float(item["actual"]) for item in tests]
    except (KeyError, TypeError, ValueError):
        return None
    if any(not math.isfinite(count) or count < 0 for count in counts):
        return None
    return sum(counts)


def collision_verdict(verdict: RunVerdict, metrics: dict[str, Any]) -> RunVerdict:
    """Giữ lỗi thực thi và phán quyết của Bridge; nếu không, CollisionTest (khi có) quyết định Pass/Fail."""
    if verdict in (RunVerdict.ERROR, RunVerdict.INVALID) or metrics.get("critical_actor"):
        return verdict
    collisions = collision_count(metrics)
    if collisions is None:
        return verdict
    return RunVerdict.FAIL if collisions > 0 else RunVerdict.PASS
