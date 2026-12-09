"""The rules, verified with no database at all.

These are the same frozen fixtures scripts/check_rules_offline.py prints as PASS
lines, wrapped as ordinary pytest cases. They import nothing beyond the standard
library and the application's pure modules, so `pytest` on a bare machine with no
TEST_DATABASE_URL still runs a real, meaningful suite instead of erroring out.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BASE_DIR / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_spec = importlib.util.spec_from_file_location(
    "check_rules_offline", SCRIPTS_DIR / "check_rules_offline.py"
)
check_rules_offline = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(check_rules_offline)


@pytest.mark.parametrize(
    "case",
    check_rules_offline.CASES,
    ids=[case[0] for case in check_rules_offline.CASES],
)
def test_rule_core_matches_frozen_fixture(case):
    """Every frozen fixture must produce exactly its expected level and rules."""
    level, rules, score = check_rules_offline.decide(
        uscc=case[2],
        stored_uscc=case[3],
        mobile_hash=case[4],
        stored_mobile_hash=case[5],
        name=case[6],
        stored_name=case[7],
    )
    assert (level, rules) == (case[8], case[9]), (
        check_rules_offline.describe(case),
        level,
        rules,
        score,
    )


def test_similarity_matches_postgres_parity_value():
    """The trigram implementation reproduces what PostgreSQL 16.16 returns."""
    candidate = "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公可"
    stored = "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公司"
    measured = check_rules_offline.pg_trgm_similarity(candidate, stored)
    assert round(measured, 7) == 0.8787879


def test_long_candidate_needs_like_fallback():
    """A candidate longer than 64 normalized chars uses the LIKE fallback."""
    from app.normalize import normalize_company_name

    norm = normalize_company_name(check_rules_offline.LONG_CANDIDATE)
    from app.rules import SUBSTRING_MAX_NAME_LEN

    assert len(norm) > SUBSTRING_MAX_NAME_LEN
    assert check_rules_offline.containment_needs_like_fallback(norm)


def test_offline_script_reports_pass():
    """The standalone script exits 0 and prints RESULT: PASS."""
    import subprocess

    completed = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "check_rules_offline.py")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "RESULT: PASS" in completed.stdout
