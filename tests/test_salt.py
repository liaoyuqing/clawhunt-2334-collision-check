"""Salt handling: a missing salt must stop the process, and a rotation must work.

These tests never touch the database: they pin the configuration contract and
the hash arithmetic that the rotation depends on.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.config import ConfigError, EXIT_CONFIG, load_settings
from app.hashing import hash_mobile, hashes_for

BASE_DIR = Path(__file__).resolve().parents[1]
DB_URL = "postgresql+psycopg://<user>:<password>@db-host:5432/db"


def test_missing_salt_is_fatal(monkeypatch):
    """No default salt: starting without PHONE_HASH_SALT raises, never guesses."""
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.delenv("PHONE_HASH_SALT", raising=False)
    with pytest.raises(ConfigError) as excinfo:
        load_settings()
    assert "PHONE_HASH_SALT" in str(excinfo.value)


def test_blank_salt_is_fatal(monkeypatch):
    """An empty or whitespace-only salt is the same failure as a missing one."""
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("PHONE_HASH_SALT", "   ")
    with pytest.raises(ConfigError):
        load_settings()


def test_service_exits_with_config_code_when_salt_is_missing():
    """Importing the service without a salt exits 78 (sysexits EX_CONFIG)."""
    env = {k: v for k, v in os.environ.items() if k != "PHONE_HASH_SALT"}
    env["DATABASE_URL"] = DB_URL
    env["PYTHONPATH"] = str(BASE_DIR)
    completed = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(BASE_DIR),
        env=env,
    )
    assert completed.returncode == EXIT_CONFIG, completed.stderr
    assert "PHONE_HASH_SALT" in completed.stderr


def test_rotation_window_matches_both_generations():
    """While the old salt is still configured, both hash generations match."""
    old_salt, new_salt = "salt-old", "salt-new"
    written_under_old = hash_mobile("13800000001", old_salt)
    written_under_new = hash_mobile("13800000001", new_salt)
    assert written_under_old != written_under_new
    assert hashes_for("13800000001", (old_salt,)) == [written_under_old]
    window = hashes_for("13800000001", (new_salt, old_salt))
    assert window == [written_under_new, written_under_old]


def test_previous_salt_equal_to_current_is_rejected(monkeypatch):
    """A no-op rotation is a configuration mistake, not a silent no-op."""
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    monkeypatch.setenv("PHONE_HASH_SALT", "same")
    monkeypatch.setenv("PHONE_HASH_SALT_PREVIOUS", "same")
    with pytest.raises(ConfigError):
        load_settings()
