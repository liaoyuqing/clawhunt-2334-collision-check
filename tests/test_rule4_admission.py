"""Rule 4 admission: an unqualified row can never become a weak hit.

detect_collision re-applies the rule-4 predicate to whatever _weak_candidates
returns. These tests replace the collector with a stub, so they pin the
admission logic itself rather than the SQL that usually feeds it.
"""

from __future__ import annotations

import uuid

from app import collision as collision_module
from app.collision import CollisionCandidate, detect_collision
from app.rules import LEVEL_NONE, LEVEL_WEAK, REASON_NO_MATCH, RULE_NAME_CONTAINMENT
from tests.conftest import requires_database
from tests.support import add_lead, add_user

pytestmark = requires_database


def test_unqualified_candidate_from_collector_is_rejected(session, org_id, monkeypatch):
    """A row with similarity 0.42 and no containment must not be a weak hit."""
    rep = add_user(session, org_id, "本人顾问")
    # The stored name is unrelated to the candidate below, so rules 1-3 miss too.
    add_lead(session, org_id, company_name="宁波恒达新材料科技股份有限公司", owner=rep)

    class _FakeLead:
        id = uuid.uuid4()
        company_name_norm = ""
        registered_at = None

    # similarity 0.42 is below the 0.85 threshold, and the normalized names do
    # not contain one another, so this candidate is not qualified for rule 4.
    monkeypatch.setattr(collision_module, "_weak_candidates", lambda *a, **k: [(_FakeLead(), 0.42)])


    result = detect_collision(
        session, org_id, CollisionCandidate(company_name="上海蓝湾信息技术有限公司")
    )
    assert result.level == LEVEL_NONE
    assert result.is_collision is False
    assert result.reason == REASON_NO_MATCH


def test_low_similarity_but_containment_is_still_weak(session, org_id):
    """Real data: similarity < 0.85 but mutual containment -> weak by containment."""
    rep = add_user(session, org_id, "本人顾问")
    add_lead(session, org_id, company_name="杭州云启智造科技有限公司", owner=rep)


    result = detect_collision(
        session,
        org_id,
        CollisionCandidate(
            company_name="杭州云启智造科技有限公司余杭仓前街道智能制造分公司"
        ),
    )
    assert result.level == LEVEL_WEAK
    assert RULE_NAME_CONTAINMENT in result.matched_rules
