"""Test harness: a real PostgreSQL 16 database, migrated with Alembic.

The suite never creates tables with metadata.create_all - it runs the same
migration the deployment runs, so the pg_trgm extension and the GIN index are
part of what is being tested.

Every test works inside its own org_id, so tests stay isolated without
truncating the 100000-row performance dataset.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parents[1]

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if not TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL is required, for example "
        "postgresql+psycopg://user:password@host:port/dbname"
    )

os.environ.setdefault("DATABASE_URL", TEST_DATABASE_URL)
os.environ.setdefault("PHONE_HASH_SALT", "pytest-salt-2334")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401  (register the tables on Base.metadata)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DATABASE_URL, future=True)
    with eng.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))

    os.environ["ALEMBIC_DATABASE_URL"] = TEST_DATABASE_URL
    config = Config(str(BASE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BASE_DIR / "alembic"))
    command.upgrade(config, "head")

    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        db.rollback()
        db.close()


@pytest.fixture()
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture()
def actor(session, org_id):
    from tests.support import add_user

    return add_user(session, org_id, "本人顾问")


@pytest.fixture(scope="session")
def perf_dataset(engine):
    from tests.perf_data import seed_perf_dataset

    return seed_perf_dataset(engine)

