"""Offline rule check: the four matching rules, no database, no third-party packages.

This script exists so the matching logic can be verified on any machine with a
plain Python 3.11 interpreter - no PostgreSQL, no pg_trgm, no pip install. It
covers the decision core only:

  (1) uscc identical          -> strong
  (2) mobile hash identical   -> strong
  (3) normalized name exact   -> strong
  (4) similarity >= 0.85  OR  mutual containment with a short side >= 4 chars -> weak

The containment predicate is imported from app.containment and the thresholds
from app.rules, i.e. the SAME code the live engine uses, so the two can never
drift apart. pg_trgm's similarity() is emulated below with the exact definition
pg_trgm uses (shared trigrams over total trigrams, padded with 2 spaces on both
sides), so branch (a) is checked without the extension.

What this script does NOT cover: the SQL query layer, the 90-day lost window,
row ownership and the HTTP surface. Those need a live PostgreSQL 16 and are
covered by pytest (see README section 1).

Exit code: 0 when every case passes, 1 otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow "python scripts/check_rules_offline.py" from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.containment import (  # noqa: E402
    containment_hit,
    containment_needs_like_fallback,
)
from app.normalize import normalize_company_name, normalize_uscc  # noqa: E402
from app.rules import (  # noqa: E402
    MIN_CONTAINMENT_CHARS,
    SIMILARITY_THRESHOLD,
)

PASS = "PASS"
FAIL = "FAIL"


def trigrams(value: str) -> set[str]:
    """pg_trgm trigram extraction: two leading pads, one trailing pad, windows of 3.

    Verified against PostgreSQL 16 + pg_trgm 1.6: a 30-character Chinese name
    yields 31 trigrams and the similarity of the pair used in the parity check
    below is exactly 0.8787879. Using two trailing spaces instead would give
    32 trigrams and a wrong 0.8285714.
    """
    padded = "  " + value + " "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def pg_trgm_similarity(left: str, right: str) -> float:
    """Mirror of pg_trgm's similarity(): shared trigrams / union of trigrams."""
    a, b = trigrams(left), trigrams(right)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def decide(
    *,
    uscc: str | None,
    stored_uscc: str | None,
    mobile_hash: str | None,
    stored_mobile_hash: str | None,
    name: str,
    stored_name: str,
) -> tuple[str, list[str], float | None]:
    """The decision core of detect_collision, in rule order, without SQL."""
    if uscc and stored_uscc and uscc == stored_uscc:
        return "strong", ["uscc_exact"], 1.0
    if mobile_hash and stored_mobile_hash and mobile_hash == stored_mobile_hash:
        return "strong", ["mobile_hash_exact"], 1.0

    norm = normalize_company_name(name)
    stored = normalize_company_name(stored_name)
    if norm and norm == stored:
        return "strong", ["company_name_norm_exact"], 1.0

    score = pg_trgm_similarity(stored, norm)
    if score >= SIMILARITY_THRESHOLD or containment_hit(norm, stored):
        rules = []
        if score >= SIMILARITY_THRESHOLD:
            rules.append("company_name_similarity")
        if containment_hit(norm, stored):
            rules.append("company_name_containment")
        return "weak", rules, score

    return "none", [], score


# ----------------------------------------------------------------- fixtures
LOW_SIM_STORED = "杭州云启智造科技有限公司"
LOW_SIM_CANDIDATE = "杭州云启智造科技有限公司余杭仓前街道智能制造分公司"

LONG_STORED = "宁波恒达新材料科技股份有限公司"
# Normalizes to more than SUBSTRING_MAX_NAME_LEN (64) characters, so branch (c)
# (the all-substrings rewrite) is skipped and branch (d) (the LIKE fallback)
# is the only branch that can find the stored name inside it.
LONG_CANDIDATE = (
    "宁波恒达新材料科技股份有限公司"
    + "北仑区临港工业园第二期高端装备制造与智能物流仓储联合运营中心"
    + "长江三角洲区域一体化协同发展示范区配套供应链管理服务事业部"
)

UU = "DEM9133010MA2AB1X2"
UU_OTHER = "DEM9133010MA2AB1Y3"
MOBILE_HASH = "a" * 64
MOBILE_HASH_OTHER = "b" * 64

CASES = [
    # (name, kind, uscc, stored_uscc, mh, stored_mh, candidate_name, stored_name,
    #  expected_level, expected_rules)
    (
        "rule1 uscc identical -> strong",
        "strong", UU, UU, None, None, "任意企业", "别的企业", "strong", ["uscc_exact"],
    ),
    (
        "rule1 uscc different with similar name -> no false strong",
        "strong", UU, UU_OTHER, None, None, "杭州甲科技有限公司", "杭州甲科技有限责任公司",
        "none", [],
    ),
    (
        "rule2 mobile hash identical -> strong",
        "strong", None, None, MOBILE_HASH, MOBILE_HASH, "任意企业", "别的企业",
        "strong", ["mobile_hash_exact"],
    ),
    (
        "rule2 mobile hash different -> not strong",
        "strong", None, None, MOBILE_HASH, MOBILE_HASH_OTHER, "任意企业", "别的企业",
        "none", [],
    ),
    (
        "rule3 normalized name exact -> strong",
        "strong", None, None, None, None, "杭州云启智造科技有限公司", "杭州云启智造科技有限公司 ",
        "strong", ["company_name_norm_exact"],
    ),
    (
        "rule4 similarity >= 0.85 -> weak",
        "strong", None, None, None, None,
        "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公可",
        "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公司",
        "weak", ["company_name_similarity"],
    ),
    (
        "rule4 containment only, similarity < 0.85 -> weak",
        "strong", None, None, None, None, LOW_SIM_CANDIDATE, LOW_SIM_STORED,
        "weak", ["company_name_containment"],
    ),
    (
        "rule4 long candidate (> 64) containing stored name -> weak",
        "strong", None, None, None, None, LONG_CANDIDATE, LONG_STORED,
        "weak", ["company_name_containment"],
    ),
    (
        "rule4 stored contains short candidate -> weak",
        "strong", None, None, None, None, "宁波恒达新材料科技股份有限公司",
        "宁波恒达新材料科技股份有限公司北仑分公司", "weak", ["company_name_containment"],
    ),
    (
        "rule4 shorter side under 4 chars -> none",
        "strong", None, None, None, None, "云启智", "杭州云启智造科技有限公司", "none", [],
    ),
    (
        "rule4 unrelated names -> none",
        "strong", None, None, None, None, "上海蓝湾信息技术有限公司", "宁波恒达新材料科技股份有限公司",
        "none", [],
    ),
]


def describe(case) -> str:
    candidate, stored = case[6], case[7]
    return (
        f"candidate={candidate[:18]}{'…' if len(candidate) > 18 else ''} "
        f"stored={stored[:18]}{'…' if len(stored) > 18 else ''}"
    )


def run() -> int:
    width = max(len(case[0]) for case in CASES)
    failures = 0
    for case in CASES:
        label, _kind, uscc, stored_uscc, mh, stored_mh, cand, stored, want_level, want_rules = case
        level, rules, score = decide(
            uscc=uscc,
            stored_uscc=stored_uscc,
            mobile_hash=mh,
            stored_mobile_hash=stored_mh,
            name=cand,
            stored_name=stored,
        )
        ok = level == want_level and rules == want_rules
        if not ok:
            failures += 1
        shown = "-" if score is None else f"{score:.4f}"
        print(
            f"{PASS if ok else FAIL}  {label.ljust(width)}  "
            f"level={level.ljust(6)} sim={shown}  rules={','.join(rules) or '-'}"
        )
        if not ok:
            print(f"       expected level={want_level} rules={want_rules}; case: {describe(case)}")

    # The emulated similarity must agree with the values measured on PostgreSQL 16
    # with pg_trgm 1.6 on a C.UTF-8 database (see docs/checks/locale-c-utf8.log).
    reference = (
        "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公可",
        "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公司",
        0.8787879,
    )
    got = pg_trgm_similarity(reference[0], reference[1])
    ok = abs(got - reference[2]) < 1e-6
    if not ok:
        failures += 1
    print(f"{PASS if ok else FAIL}  pg_trgm similarity parity".ljust(width + 26)
          + f"  emulated={got:.7f} postgres={reference[2]:.7f}")

    # The long-candidate branch must actually be the one under test for case 8.
    long_norm = normalize_company_name(LONG_CANDIDATE)
    ok = containment_needs_like_fallback(long_norm)
    if not ok:
        failures += 1
    print(f"{PASS if ok else FAIL}  like-fallback engaged for long candidate".ljust(width + 26)
          + f"  len(norm)={len(long_norm)}")

    print()
    print(f"cases={len(CASES)} failures={failures} "
          f"threshold={SIMILARITY_THRESHOLD} min_containment={MIN_CONTAINMENT_CHARS}")
    print("RESULT: " + (PASS if failures == 0 else FAIL))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run())
