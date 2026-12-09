"""HTTP contract of the detection endpoint."""

from __future__ import annotations

import pytest

from fastapi.testclient import TestClient

from app.main import app
from tests.support import add_lead, add_user
from tests.conftest import requires_database

pytestmark = requires_database

USCC_DEMO = "DEM9133010MA2AB1X2"

def _client() -> TestClient:
    return TestClient(app)

def test_healthz():
    response = _client().get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_detect_returns_strong_collision(session, org_id):
    rep = add_user(session, org_id, "顾问甲")
    lead = add_lead(session, org_id, company_name="宁波恒达新材料科技股份有限公司", uscc=USCC_DEMO, owner=rep)
    response = _client().post(
        f"/api/v1/organizations/{org_id}/collision-checks",
        json={"company_name": "宁波恒达新材料科技股份有限公司", "uscc": USCC_DEMO},
        headers={"X-Actor-User-Id": "00000000-0000-4000-8000-000000000001"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["level"] == "strong"
    assert body["suggestion"] == "block"
    assert body["matched_lead_id"] == str(lead.id)
    assert body["matched_owner_type"] == "other_rep"

def test_detect_returns_none_for_unknown_org(session):
    response = _client().post(
        "/api/v1/organizations/00000000-0000-4000-8000-0000000000ff/collision-checks",
        json={"company_name": "某个不存在的虚构企业有限公司"},
    )
    assert response.status_code == 200
    assert response.json()["level"] == "none"

def test_rejects_company_name_without_usable_characters():
    response = _client().post(
        "/api/v1/organizations/00000000-0000-4000-8000-0000000000ff/collision-checks",
        json={"company_name": "···---  "},
    )
    assert response.status_code == 422

def test_rejects_bad_actor_header():
    response = _client().post(
        "/api/v1/organizations/00000000-0000-4000-8000-0000000000ff/collision-checks",
        json={"company_name": "某个不存在的虚构企业有限公司"},
        headers={"X-Actor-User-Id": "not-a-uuid"},
    )
    assert response.status_code == 400

