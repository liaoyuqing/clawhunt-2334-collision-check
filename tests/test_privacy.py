"""AC2: the response must never expose another rep name or user_id."""

from __future__ import annotations

import json
import uuid

import pytest

from fastapi.testclient import TestClient

from app.main import app
from tests.support import add_lead, add_user, detect
from tests.conftest import requires_database

pytestmark = requires_database

USCC_DEMO = "DEM9133010MA2AB1X2"

FORBIDDEN_KEYS = {
    "owner_user_id", "owner_id", "owner_name", "created_by", "created_by_name",
    "user_id", "rep_name", "staff_id", "sales_rep_id",
}

def _all_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _all_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _all_keys(item)

def test_strong_hit_hides_other_rep_identity(session, org_id, actor):
    rep = add_user(session, org_id, "王小明")
    add_lead(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        uscc=USCC_DEMO,
        owner=rep,
        stage="following",
    )
    result = detect(
        session, org_id,
        company_name="宁波恒达新材料科技股份有限公司",
        uscc=USCC_DEMO,
        actor=actor,
    )
    assert result.matched_owner_type == "other_rep"
    payload = result.model_dump(mode="json")
    text = json.dumps(payload, ensure_ascii=False)
    assert str(rep.id) not in text
    assert "王小明" not in text
    assert set(_all_keys(payload)).isdisjoint(FORBIDDEN_KEYS)

@pytest.mark.needs_cjk_trigrams
def test_weak_hit_hides_other_rep_identity(session, org_id, actor):
    rep = add_user(session, org_id, "李四")
    add_lead(
        session, org_id,
        company_name="杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公司",
        owner=rep,
    )
    result = detect(
        session, org_id,
        company_name="杭州云启智造科技发展集团有限公司未来科技城智能装备制造分公可",
        actor=actor,
    )
    assert result.level == "weak"
    text = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
    assert str(rep.id) not in text
    assert "李四" not in text
    assert set(_all_keys(result.model_dump(mode="json"))).isdisjoint(FORBIDDEN_KEYS)

def test_api_response_hides_other_rep_identity(session, org_id, actor):
    rep = add_user(session, org_id, "赵六")
    add_lead(
        session, org_id,
        company_name="绍兴正能供应链管理有限公司",
        uscc=USCC_DEMO,
        owner=rep,
    )
    client = TestClient(app)
    response = client.post(
        f"/api/v1/organizations/{org_id}/collision-checks",
        json={
            "company_name": "绍兴正能供应链管理有限公司",
            "uscc": USCC_DEMO,
        },
        headers={"X-Actor-User-Id": str(actor.id)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["matched_owner_type"] == "other_rep"
    assert body["suggestion"] == "block"
    assert str(rep.id) not in response.text
    assert "赵六" not in response.text
    assert set(_all_keys(body)).isdisjoint(FORBIDDEN_KEYS)

def test_owner_type_is_a_bucket_not_an_identity(session, org_id, actor):
    rep = add_user(session, org_id, "孙七")
    add_lead(session, org_id, company_name="温州瑞达机械制造有限公司", owner=rep)
    result = detect(
        session, org_id,
        company_name="温州瑞达机械制造有限公司",
        actor=actor,
    )
    assert result.matched_owner_type in {"self", "other_rep", "public_pool"}
    assert uuid.UUID(str(result.matched_lead_id))

