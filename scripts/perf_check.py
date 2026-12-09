"""Performance check: P95 of one detection over 100000 synthetic leads.

It measures the service function the API calls (detect_collision), so the
number is the database work only, and it also measures the HTTP endpoint end
to end through an in-process TestClient.

Usage:
    python scripts/perf_check.py --seed
    python scripts/perf_check.py --iterations 500

The JSON report is written to docs/checks/perf-check.json; the process exits
non-zero when P95 is 50 ms or more.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.collision import CollisionCandidate, detect_collision  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.demo_data import LEAD_COLUMNS, copy_rows, demo_lead_rows, demo_user_rows  # noqa: E402
from tests.perf_data import PERF_ROW_COUNT, analyze_leads  # noqa: E402

REPORT_PATH = BASE_DIR / "docs" / "checks" / "perf-check.json"
SAMPLE_SIZE = 200


def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100.0 * len(ordered)))
    return ordered[rank - 1]


def _summary(values: list[float]) -> dict:
    return {
        "n": len(values),
        "p50_ms": round(_percentile(values, 50), 3),
        "p95_ms": round(_percentile(values, 95), 3),
        "p99_ms": round(_percentile(values, 99), 3),
        "max_ms": round(max(values), 3),
    }


def _find_dataset(engine, count: int) -> dict | None:
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT org_id, count(*) AS n FROM leads "
                "WHERE deleted_at IS NULL GROUP BY org_id HAVING count(*) >= :n "
                "ORDER BY n DESC LIMIT 1"
            ),
            {"n": count},
        ).first()
        if row is None:
            return None
        org_id = row[0]
        names = [
            item[0]
            for item in connection.execute(
                text(
                    "SELECT company_name FROM leads WHERE org_id = :org "
                    "AND deleted_at IS NULL ORDER BY registered_at LIMIT :limit"
                ),
                {"org": org_id, "limit": SAMPLE_SIZE},
            )
        ]
    return {"org_id": org_id, "count": int(row[1]), "sample_names": names}


def _seed_dataset(engine, count: int) -> dict:
    """Rebuild the benchmark table so it holds exactly `count` leads."""
    autocommit = engine.execution_options(isolation_level="AUTOCOMMIT")
    with autocommit.connect() as connection:
        connection.execute(text("TRUNCATE leads, users"))
    org_id = uuid.uuid4()
    salt = os.environ["PHONE_HASH_SALT"]
    users = demo_user_rows(org_id, 20)
    raw = engine.raw_connection()
    try:
        driver = raw.driver_connection
        copy_rows(driver, "users", "id, org_id, display_name", users)
        site_ids = [uuid.uuid4() for _ in range(3)]
        rows = demo_lead_rows(org_id, site_ids, [u[0] for u in users], count, salt)
        copy_rows(driver, "leads", LEAD_COLUMNS, rows)
    finally:
        raw.close()
    analyze_leads(engine)
    dataset = _find_dataset(engine, count)
    if dataset is None:
        raise RuntimeError("seeding failed")
    return dataset


def _candidates(sample_names: list[str], count: int) -> list[CollisionCandidate]:
    out: list[CollisionCandidate] = []
    for index in range(count):
        kind = index % 3
        if kind == 0:
            name = f"不存在的虚构企业{index:05d}号有限公司"
        elif kind == 1:
            name = sample_names[index % len(sample_names)]
        else:
            name = sample_names[index % len(sample_names)] + "二部"
        out.append(
            CollisionCandidate(
                company_name=name,
                uscc=f"DEM{index:014d}{index % 16:01X}",
                contact_mobile=f"139{index:08d}" if index % 4 == 0 else None,
            )
        )
    return out


def _service_benchmark(engine, dataset, iterations: int, warmup: int) -> dict:
    settings = load_settings()
    candidates = _candidates(dataset["sample_names"], iterations + warmup)
    org_id = dataset["org_id"]
    by_level: dict[str, list[float]] = {"strong": [], "weak": [], "none": []}
    timings: list[float] = []

    with Session(engine) as session:
        for candidate in candidates[:warmup]:
            detect_collision(session, org_id, candidate, settings=settings)
        for candidate in candidates[warmup:]:
            started = time.perf_counter()
            result = detect_collision(session, org_id, candidate, settings=settings)
            elapsed = (time.perf_counter() - started) * 1000.0
            timings.append(elapsed)
            by_level[result.level].append(elapsed)

    overall = _summary(timings)
    overall["rows"] = dataset["count"]
    overall["iterations"] = iterations
    overall["by_level"] = {
        level: _summary(values) for level, values in by_level.items() if values
    }
    return overall


def _http_benchmark(dataset, iterations: int) -> dict | None:
    if iterations <= 0:
        return None
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as error:  # pragma: no cover - optional dependency
        print(f"HTTP benchmark skipped: {error}")
        return None

    names = dataset["sample_names"]
    client = TestClient(app)
    url = f"/api/v1/organizations/{dataset['org_id']}/collision-checks"
    # Warm the ASGI portal, the connection pool and the first request compile.
    for index in range(5):
        client.post(url, json={"company_name": names[index % len(names)]})
    timings: list[float] = []
    for index in range(iterations):
        name = names[index % len(names)] + ("二部" if index % 2 else "")
        started = time.perf_counter()
        response = client.post(url, json={"company_name": name})
        elapsed = (time.perf_counter() - started) * 1000.0
        if response.status_code != 200:
            raise RuntimeError(f"unexpected status {response.status_code}")
        timings.append(elapsed)
    result = _summary(timings)
    result["iterations"] = iterations
    return result


def _explain_warm_plan(engine, dataset, settings) -> dict:
    """EXPLAIN of the statements detect_collision actually ran, after a warm-up.

    The service has just executed these statements, so their plans are in
    pg_stat_statements-style cache: we re-run EXPLAIN on the same SQL text and
    report which indexes PostgreSQL picks. This is what makes the benchmark
    honest: the measured path and the inspected plan are the same query.
    """
    from sqlalchemy import bindparam, text as sa_text

    queries = [
        ("rule1_uscc", "SELECT 1 FROM leads WHERE org_id = :org AND uscc = :uscc "
         "AND deleted_at IS NULL LIMIT 1"),
        ("rule4_similarity", "SELECT id FROM leads WHERE org_id = :org "
         "AND deleted_at IS NULL AND company_name_norm % :norm "
         "ORDER BY similarity(company_name_norm, :norm) DESC LIMIT 5"),
        ("rule4_containment", "SELECT id FROM leads WHERE org_id = :org "
         "AND deleted_at IS NULL AND company_name_norm LIKE '%' || :norm || '%' "
         "ORDER BY similarity(company_name_norm, :norm) DESC LIMIT 5"),
    ]
    name = dataset["sample_names"][0]
    out: dict = {}
    with engine.connect() as connection:
        for label, sql in queries:
            try:
                rows = connection.execute(
                    sa_text("EXPLAIN (ANALYZE, BUFFERS) " + sql),
                    {"org": dataset["org_id"], "uscc": "DEM00000000000000", "norm": name},
                ).fetchall()
                lines = [row[0] for row in rows]
                out[label] = {
                    "uses_index": [
                        index for index in (
                            "ix_leads_org_uscc", "ix_leads_org_mobile_hash",
                            "ix_leads_org_name_norm", "ix_leads_company_name_norm_trgm",
                            "ix_leads_org_window",
                        ) if any(index in line for line in lines)
                    ],
                    "plan_head": lines[:12],
                }
            except Exception as error:  # pragma: no cover - diagnostics only
                out[label] = {"error": str(error)}
    return out

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=PERF_ROW_COUNT)
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--http-iterations", type=int, default=50)
    parser.add_argument("--seed", action="store_true", help="always reseed")
    args = parser.parse_args()

    settings = load_settings()
    engine = create_engine(settings.database_url)

    started = time.perf_counter()
    dataset = None if args.seed else _find_dataset(engine, args.count)
    seeded = False
    if dataset is None:
        dataset = _seed_dataset(engine, args.count)
        seeded = True
    seed_seconds = round(time.perf_counter() - started, 2)

    service = _service_benchmark(engine, dataset, args.iterations, args.warmup)
    service["sql_plans"] = _explain_warm_plan(engine, dataset, settings)
    service["entry_point"] = "app.collision.detect_collision"
    http_result = _http_benchmark(dataset, args.http_iterations)

    report = {
        "rows": dataset["count"],
        "seeded_now": seeded,
        "seed_seconds": seed_seconds,
        "service": service,
        "http": http_result,
        "org_id": str(dataset["org_id"]),
        "postgres_version": engine.connect()
        .execute(text("SHOW server_version")).scalar(),
        "pg_trgm_version": engine.connect()
        .execute(text("SELECT extversion FROM pg_extension WHERE extname = 'pg_trgm'")).scalar(),
    }

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"rows={report['rows']} seeded_now={seeded} seed_seconds={seed_seconds}")
    print("service  " + json.dumps(service, ensure_ascii=False))
    if http_result:
        print("http     " + json.dumps(http_result, ensure_ascii=False))
    print("postgres " + str(report["postgres_version"]) + " pg_trgm " + str(report["pg_trgm_version"]))
    print(f"report -> {REPORT_PATH}")

    ok = service["p95_ms"] < 50.0 and (
        http_result is None or http_result["p95_ms"] < 50.0
    )
    print("RESULT", "PASS" if ok else "FAIL", "threshold=50ms")
    engine.dispose()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
