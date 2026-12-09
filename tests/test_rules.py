"""AC1: the four matching rules and the three suggestions.

Similarity numbers quoted in the comments are the values PostgreSQL 16.16 +
pg_trgm 1.6 returns for the normalized strings (verified with similarity()).
"""

from __future__ import annotations

import uuid

import pytest
from datetime import timedelta

from app.normalize import normalize_company_name
from app.rules import SUBSTRING_MAX_NAME_LEN
from tests.support import NOW, add_lead, add_user, detect
from tests.conftest import requires_database

pytestmark = requires_database

USCC_A = "DEM9133010MA2AB1X2"
USCC_B = "DEM9133010MA2AB1Y3"

# 30 characters, one character differs -> pg_trgm similarity 0.8788 (>= 0.85).
LONG_NAME = "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公司"
LONG_NAME_TYPO = "杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公可"
# 30 vs 31 characters, similarity 0.8529 (>= 0.85), no containment.
LONG_NAME_CITY = "杭州市云启智造科技发展集团有限公司未来科技城智能装备制造分公司"
# 21 characters, one character differs -> similarity 0.8333 (< 0.85).
NEAR_MISS = "杭州云启智造科技发展集团有限公司余杭分公司"
NEAR_MISS_TYPO = "杭州云启智造科技发展集团有限公司余杭分公可"

# ---------------------------------------------------------------- rule 1
def test_rule1_uscc_exact_is_strong(session, org_id, actor):
    rep = add_user(session, org_id, "顾问甲")
    lead = add_lead(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        uscc=USCC_A,
        owner=rep,
        stage="following",
        registered_at=NOW - timedelta(days=12),
    )
    result = detect(
        session, org_id,
        company_name="与线索名称完全无关的虚构企业有限公司",
        uscc=USCC_A,
        actor=actor,
    )
    assert result.is_collision is True
    assert result.level == "strong"
    assert result.matched_rules == ["uscc_exact"]
    assert result.matched_lead_id == lead.id
    assert result.matched_owner_type == "other_rep"
    assert result.matched_stage == "following"
    assert result.matched_registered_at == lead.registered_at
    assert result.suggestion == "block"

def test_rule1_uscc_is_case_and_separator_insensitive(session, org_id, actor):
    rep = add_user(session, org_id, "顾问乙")
    add_lead(session, org_id, company_name="苏州金诚供应链管理服务有限公司", uscc=USCC_B, owner=rep)
    result = detect(
        session, org_id,
        company_name="苏州金诚供应链管理服务有限公司",
        uscc="dem9133010ma2ab1y3",
        actor=actor,
    )
    assert result.level == "strong"
    assert result.matched_rules == ["uscc_exact"]

def test_rule1_uscc_mismatch_is_not_a_collision(session, org_id, actor):
    add_lead(session, org_id, company_name="宁波恒达新材料科技股份有限公司", uscc=USCC_A)
    result = detect(
        session, org_id,
        company_name="完全不同的另一家虚构企业有限公司",
        uscc=USCC_B,
        actor=actor,
    )
    assert result.is_collision is False
    assert result.level == "none"
    assert result.matched_lead_id is None
    assert result.suggestion is None

# ---------------------------------------------------------------- rule 2
def test_rule2_mobile_hash_exact_is_strong(session, org_id, actor):
    rep = add_user(session, org_id, "顾问丙")
    lead = add_lead(
        session, org_id,
        company_name="温州瑞达机械制造有限公司",
        mobile="13800001",
        owner=rep,
    )
    result = detect(
        session, org_id,
        company_name="温州瑞达机械制造有限公司",
        mobile="1380 0001",
        actor=actor,
    )
    assert result.level == "strong"
    assert result.matched_rules == ["mobile_hash_exact"]
    assert result.matched_lead_id == lead.id

def test_rule2_mobile_different_is_not_a_collision(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="温州瑞达机械制造有限公司",
        mobile="13800001",
    )
    result = detect(
        session, org_id,
        company_name="另一家虚构的机械企业有限公司",
        mobile="13900099",
        actor=actor,
    )
    assert result.level == "none"

# ---------------------------------------------------------------- rule 3
def test_rule3_name_norm_exact_is_strong(session, org_id, actor):
    lead = add_lead(
        session, org_id,
        company_name="杭州星河智造科技有限公司",
        is_public_pool=True,
    )
    result = detect(
        session, org_id,
        company_name="杭州 星河智造·科技有限公司",
        actor=actor,
    )
    assert result.level == "strong"
    assert result.matched_rules == ["company_name_norm_exact"]
    assert result.matched_lead_id == lead.id

def test_rule3_same_name_in_another_org_is_not_a_collision(session, org_id, actor):
    other_org = uuid.uuid4()
    add_lead(session, other_org, company_name="杭州星河智造科技有限公司")
    result = detect(
        session, org_id,
        company_name="杭州星河智造科技有限公司",
        actor=actor,
    )
    assert result.level == "none"

# ---------------------------------------------------------------- rule 4
@pytest.mark.needs_cjk_trigrams
def test_rule4_similarity_at_or_above_085_is_weak(session, org_id, actor):
    lead = add_lead(
        session, org_id,
        company_name=LONG_NAME,
        owner=add_user(session, org_id, "顾问丁"),
    )
    result = detect(session, org_id, company_name=LONG_NAME_TYPO, actor=actor)
    assert result.level == "weak"
    assert result.matched_lead_id == lead.id
    assert "company_name_similarity" in result.matched_rules
    assert result.similarity is not None and result.similarity >= 0.85
    assert result.suggestion == "confirm_duplicate"

def test_rule4_similarity_below_085_is_not_a_collision(session, org_id, actor):
    add_lead(session, org_id, company_name=NEAR_MISS)
    result = detect(session, org_id, company_name=NEAR_MISS_TYPO, actor=actor)
    assert result.level == "none"
    assert result.similarity is None

def test_rule4_candidate_contains_stored_name_is_weak(session, org_id, actor):
    lead = add_lead(
        session, org_id,
        company_name="杭州云启智造科技发展集团有限公司余杭分公司",
        is_public_pool=True,
    )
    result = detect(
        session, org_id,
        company_name="杭州云启智造科技发展集团有限公司余杭分公司二部",
        actor=actor,
    )
    assert result.level == "weak"
    assert result.matched_lead_id == lead.id
    assert "company_name_containment" in result.matched_rules

@pytest.mark.needs_cjk_trigrams
def test_rule4_containment_only_below_similarity_is_weak(session, org_id, actor):
    """Containment alone (similarity far below 0.85) must still be a weak hit.

    The candidate is the stored 12-character name plus a long suffix, so the two
    names are plainly each other's substring while trigram similarity stays well
    under the threshold. This is the case that a threshold-only reading of rule 4
    would wrongly report as none.
    """
    stored = "杭州云启智造科技有限公司"
    candidate = "杭州云启智造科技有限公司余杭仓前街道智能制造分公司"
    lead = add_lead(session, org_id, company_name=stored, is_public_pool=True)
    result = detect(session, org_id, company_name=candidate, actor=actor)

    assert result.level == "weak", "expected weak, got %r (similarity=%r)" % (
        result.level,
        result.similarity,
    )
    assert result.matched_lead_id == lead.id
    assert "company_name_containment" in result.matched_rules
    assert result.similarity is not None and result.similarity < 0.85, (
        "the pair must stay below the 0.85 threshold for this to exercise the "
        "containment branch, measured similarity=%r" % (result.similarity,)
    )

def test_rule4_long_candidate_uses_like_fallback(session, org_id, actor):
    """A candidate longer than 64 characters must still find a stored name inside it.

    Above SUBSTRING_MAX_NAME_LEN the all-substrings rewrite is skipped, so this
    can only be found by the literal(candidate).contains(stored) fallback branch.
    """
    stored = "宁波恒达新材料科技股份有限公司"
    candidate = (
        stored
        + "北仑区临港工业园第二期高端装备制造与智能物流仓储联合运营中心"
        + "长江三角洲区域一体化协同发展示范区配套供应链管理服务事业部"
    )
    lead = add_lead(session, org_id, company_name=stored, is_public_pool=True)
    result = detect(session, org_id, company_name=candidate, actor=actor)

    assert len(normalize_company_name(candidate)) > SUBSTRING_MAX_NAME_LEN
    assert result.level == "weak", "expected weak, got %r" % (result.level,)
    assert result.matched_lead_id == lead.id
    assert "company_name_containment" in result.matched_rules

def test_rule4_stored_name_contains_candidate_is_weak(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司北仑分公司",
    )
    result = detect(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        actor=actor,
    )
    assert result.level == "weak"
    assert "company_name_containment" in result.matched_rules

def test_rule4_containment_shorter_side_under_four_chars_is_not_a_collision(
    session, org_id, actor
):
    add_lead(session, org_id, company_name="杭州云启智造科技有限公司")
    result = detect(session, org_id, company_name="云启智", actor=actor)
    assert result.level == "none"

# ---------------------------------------------------------- suggestions
def test_suggestion_block_when_strong_and_other_rep(session, org_id, actor):
    rep = add_user(session, org_id, "顾问戊")
    add_lead(
        session, org_id,
        company_name="嘉兴远岚环保科技有限公司",
        mobile="13700007",
        owner=rep,
    )
    result = detect(
        session, org_id,
        company_name="嘉兴远岚环保科技有限公司",
        mobile="13700007",
        actor=actor,
    )
    assert result.matched_owner_type == "other_rep"
    assert result.suggestion == "block"

def test_suggestion_block_when_strong_and_owned_by_self(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="绍兴正能供应链管理有限公司",
        uscc=USCC_A,
        owner=actor,
    )
    result = detect(
        session, org_id,
        company_name="绍兴正能供应链管理有限公司",
        uscc=USCC_A,
        actor=actor,
    )
    assert result.matched_owner_type == "self"
    assert result.suggestion == "block"

def test_suggestion_claim_from_pool_when_strong_and_public_pool(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="台州金博机械有限公司",
        is_public_pool=True,
    )
    result = detect(session, org_id, company_name="台州金博机械有限公司", actor=actor)
    assert result.matched_owner_type == "public_pool"
    assert result.suggestion == "claim_from_pool"

def test_suggestion_claim_from_pool_for_uscc_hit_in_pool(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="合肥云启达信息科技有限公司",
        uscc=USCC_B,
        is_public_pool=True,
    )
    result = detect(
        session, org_id,
        company_name="合肥云启达信息科技有限公司",
        uscc=USCC_B,
        actor=actor,
    )
    assert result.matched_owner_type == "public_pool"
    assert result.suggestion == "claim_from_pool"

def test_suggestion_confirm_duplicate_for_weak_containment(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="常州恒信装饰工程有限公司新北分公司",
        is_public_pool=True,
    )
    result = detect(
        session, org_id,
        company_name="常州恒信装饰工程有限公司",
        actor=actor,
    )
    assert result.level == "weak"
    assert result.suggestion == "confirm_duplicate"

@pytest.mark.needs_cjk_trigrams
def test_suggestion_confirm_duplicate_for_weak_similarity(session, org_id, actor):
    add_lead(session, org_id, company_name=LONG_NAME)
    result = detect(session, org_id, company_name=LONG_NAME_TYPO, actor=actor)
    assert result.level == "weak"
    assert result.matched_rules == ["company_name_similarity"]
    assert result.suggestion == "confirm_duplicate"

def test_suggestion_confirm_duplicate_even_when_owned_by_other_rep(
    session, org_id, actor
):
    """A weak hit outranks ownership: the rep must confirm, not be blocked."""
    rep = add_user(session, org_id, "顾问己")
    add_lead(
        session, org_id,
        company_name="苏州瑞达精密机械制造有限公司吴中分公司",
        owner=rep,
    )
    result = detect(
        session, org_id,
        company_name="苏州瑞达精密机械制造有限公司吴中分公司一部",
        actor=actor,
    )
    assert result.level == "weak"
    assert result.matched_owner_type == "other_rep"
    assert result.suggestion == "confirm_duplicate"
