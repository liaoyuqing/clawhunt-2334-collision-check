"""AC4: a lost lead closed more than 90 days ago no longer blocks a report."""

from __future__ import annotations

import pytest

import uuid
from datetime import timedelta

from tests.support import NOW, add_lead, detect
from tests.conftest import requires_database

pytestmark = requires_database

USCC_DEMO = "DEM9133010MA2AB1X2"
COMPANY = "常州恒信装饰工程有限公司新北分公司"

def test_lost_closed_91_days_ago_is_excluded(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name=COMPANY,
        uscc=USCC_DEMO,
        stage="lost",
        lost_closed_at=NOW - timedelta(days=91),
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.is_collision is False
    assert result.level == "none"
    assert result.suggestion is None

def test_lost_closed_10_days_ago_still_blocks(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name=COMPANY,
        uscc=USCC_DEMO,
        stage="lost",
        lost_closed_at=NOW - timedelta(days=10),
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "strong"
    assert result.matched_stage == "lost"

def test_lost_closed_exactly_90_days_ago_still_blocks(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name=COMPANY,
        uscc=USCC_DEMO,
        stage="lost",
        lost_closed_at=NOW - timedelta(days=90),
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "strong"

def test_lost_without_close_time_still_blocks(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name=COMPANY,
        uscc=USCC_DEMO,
        stage="lost",
        lost_closed_at=None,
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "strong"

def test_expired_lost_lead_does_not_shadow_a_live_lead(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        uscc=USCC_DEMO,
        stage="lost",
        lost_closed_at=NOW - timedelta(days=200),
    )
    live = add_lead(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        uscc=USCC_DEMO,
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "strong"
    assert result.matched_lead_id == live.id

def test_soft_deleted_lead_is_excluded(session, org_id, actor):
    add_lead(
        session, org_id,
        company_name=COMPANY,
        uscc=USCC_DEMO,
        deleted_at=NOW - timedelta(days=1),
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "none"

def test_lead_of_another_org_is_excluded(session, org_id, actor):
    add_lead(
        session, uuid.uuid4(),
        company_name=COMPANY,
        uscc=USCC_DEMO,
    )
    result = detect(session, org_id, company_name=COMPANY, uscc=USCC_DEMO, actor=actor)
    assert result.level == "none"

