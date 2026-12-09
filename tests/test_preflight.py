"""preflight_db.py exit-code contract.

The script is the deployment gate: exit 0 means the database is inside the
supported environment matrix, exit 2 means it is not. These tests pin that
contract without needing a live server: they exercise the pure decision logic
and the constants, plus one subprocess run with an unusable DSN.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "preflight_db.py"

sys.path.insert(0, str(ROOT / "scripts"))

import preflight_db  # noqa: E402


def test_exit_codes_are_distinct_and_documented():
    assert preflight_db.EXIT_OK == 0
    assert preflight_db.EXIT_BAD_ENVIRONMENT == 2
    assert preflight_db.EXIT_OK != preflight_db.EXIT_BAD_ENVIRONMENT


def test_environment_matrix_constants():
    # The matrix the results were measured on; changing any of these changes the
    # supported (and reproduced) environment, so pin them explicitly.
    assert preflight_db.MIN_SERVER_VERSION_NUM == 140000
    assert preflight_db.MIN_PG_TRGM_VERSION == (1, 6)
    assert preflight_db.REQUIRED_CTYPE_MARKER == "UTF-8"


def test_supported_locales_all_carry_utf8():
    # PostgreSQL spells the encoding as either "UTF-8" or "utf8" depending on
    # the platform (Debian glibc locales vs. Windows-built servers), so accept
    # both spellings but reject anything that is not a UTF-8 encoding.
    for locale in preflight_db.SUPPORTED_LOCALES:
        assert "UTF" in locale.upper().replace("-", ""), locale


def test_missing_database_url_exits_bad_environment(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit) as excinfo:
        preflight_db.main([])
    assert excinfo.value.code == preflight_db.EXIT_BAD_ENVIRONMENT


def test_unreachable_database_exits_bad_environment(monkeypatch):
    """A syntactically valid but unroutable DSN must exit 2, never traceback."""
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://<user>:<secret>@203.0.113.1:1/absent"
        "?connect_timeout=1",
    )
    completed = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(os.environ),
    )
    assert completed.returncode == preflight_db.EXIT_BAD_ENVIRONMENT
    assert "RESULT: NOT OK" in completed.stdout
