"""Repo-root bootstrap: installed before any test module is imported.

app.main refuses to start without DATABASE_URL or PHONE_HASH_SALT (see
app/config.py), and tests/test_api.py imports app.main at module scope. pytest
loads this file before importing any test module, so placeholder values are set
here: that keeps `python -m pytest` working on a bare machine with no env at
all. When TEST_DATABASE_URL is set, its real value wins and the database tests
run against that server.
"""

import os

if not os.environ.get("PHONE_HASH_SALT"):
    os.environ["PHONE_HASH_SALT"] = "pytest-salt-2334"
if not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or (
        "postgresql+psycopg://<user>:<password>@db-host:5432/pytest_placeholder"
    )
