"""Seeds the 100000-row synthetic dataset used by the performance test."""

from __future__ import annotations

import os
import uuid

from sqlalchemy import text

from app.demo_data import LEAD_COLUMNS, copy_rows, demo_lead_rows, demo_user_rows
from tests.support import NOW

PERF_ROW_COUNT = 100_000


def analyze_leads(engine) -> None:
    """VACUUM ANALYZE after the bulk load.

    COPY leaves the table without planner statistics (and with a large GIN
    pending list), which makes PostgreSQL prefer a sequential scan over the
    trigram index. A production table of this size has statistics, so the
    benchmark fixture builds them too and measures the real query plan.
    """
    autocommit = engine.execution_options(isolation_level="AUTOCOMMIT")
    with autocommit.connect() as connection:
        connection.execute(text("VACUUM (ANALYZE) public.leads"))


def seed_perf_dataset(engine, count: int = PERF_ROW_COUNT) -> dict:
    """Return {org_id, sample_names, count} after a COPY of `count` leads."""
    org_id = uuid.uuid4()
    salt = os.environ["PHONE_HASH_SALT"]

    users = demo_user_rows(org_id, 20)
    raw = engine.raw_connection()
    try:
        driver = raw.driver_connection
        copy_rows(driver, "users", "id, org_id, display_name", users)
        site_ids = [uuid.uuid4() for _ in range(3)]
        owner_ids = [row[0] for row in users]
        rows = demo_lead_rows(
            org_id, site_ids, owner_ids, count, salt, now=NOW,
        )
        copy_rows(driver, "leads", LEAD_COLUMNS, rows)
    finally:
        raw.close()

    analyze_leads(engine)

    with engine.connect() as connection:
        total = connection.execute(
            text("SELECT count(*) FROM leads WHERE org_id = :org"),
            {"org": org_id},
        ).scalar_one()
        sample_names = [
            row[0]
            for row in connection.execute(
                text(
                    "SELECT company_name FROM leads WHERE org_id = :org "
                    "AND deleted_at IS NULL ORDER BY registered_at LIMIT 200"
                ),
                {"org": org_id},
            )
        ]
    return {
        "org_id": org_id,
        "count": int(total),
        "sample_names": sample_names,
    }

