"""AC3: P95 of one detection over 100000 leads must stay under 50 ms."""

from __future__ import annotations

import json
import math
import os
import time

import pytest

from app.collision import CollisionCandidate, detect_collision
from tests.support import NOW, SETTINGS
from tests.conftest import requires_database

pytestmark = requires_database

ITERATIONS = 300
WARMUP = 30

def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100.0 * len(ordered)))
    return ordered[rank - 1]

def _candidates(sample_names: list[str], count: int) -> list[CollisionCandidate]:
    """A realistic mix: pure misses, exact names and near-duplicates."""
    out: list[CollisionCandidate] = []
    for index in range(count):
        kind = index % 3
        if kind == 0:
            name = f"不存在的虚构企业{index:04d}号有限公司"
        elif kind == 1:
            name = sample_names[index % len(sample_names)]
        else:
            name = sample_names[index % len(sample_names)] + "二部"
        out.append(
            CollisionCandidate(
                company_name=name,
                uscc=f"DEM{index:014d}{index % 16:01X}",
                actor_user_id=None,
            )
        )
    return out

@pytest.mark.perf
def test_p95_under_50ms_on_100k_leads(session, perf_dataset):
    assert perf_dataset["count"] == 100_000

    candidates = _candidates(perf_dataset["sample_names"], ITERATIONS + WARMUP)
    org_id = perf_dataset["org_id"]

    for candidate in candidates[:WARMUP]:
        detect_collision(session, org_id, candidate, now=NOW, settings=SETTINGS)

    latencies: list[float] = []
    levels = {"strong": 0, "weak": 0, "none": 0}
    by_level: dict[str, list[float]] = {"strong": [], "weak": [], "none": []}
    slow: list[tuple[float, str, str]] = []
    loop_started = time.perf_counter()
    for candidate in candidates[WARMUP:]:
        started = time.perf_counter()
        result = detect_collision(
            session, org_id, candidate, now=NOW, settings=SETTINGS,
        )
        elapsed = (time.perf_counter() - started) * 1000.0
        latencies.append(elapsed)
        levels[result.level] += 1
        by_level[result.level].append(elapsed)
        if elapsed > 100.0:
            slow.append(
                (round(time.perf_counter() - loop_started, 2), result.level,
                 candidate.company_name)
            )

    stats = {
        "rows": perf_dataset["count"],
        "iterations": len(latencies),
        "p50_ms": round(_percentile(latencies, 50), 3),
        "p95_ms": round(_percentile(latencies, 95), 3),
        "p99_ms": round(_percentile(latencies, 99), 3),
        "max_ms": round(max(latencies), 3),
        "levels": levels,
        "by_level": {
            level: {
                "n": len(values),
                "p50_ms": round(_percentile(values, 50), 3),
                "p95_ms": round(_percentile(values, 95), 3),
                "max_ms": round(max(values), 3),
            }
            for level, values in by_level.items() if values
        },
    }
    print("PERF", json.dumps(stats, ensure_ascii=False))
    print("PERF_SLOW", json.dumps(slow, ensure_ascii=False))

    target = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "docs", "checks", "perf-pytest.json",
    )
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(stats, handle, ensure_ascii=False, indent=2)

    assert levels["strong"] > 0
    assert levels["weak"] > 0
    assert levels["none"] > 0
    assert stats["p95_ms"] < 50.0

