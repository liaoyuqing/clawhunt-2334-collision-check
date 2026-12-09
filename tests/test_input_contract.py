"""The input contract of the detection service and the closed reason set.

Two properties are checked here:

* a malformed request is refused with 422 *before* any SQL is issued, and
* the reason in the response body is always one of the known identifiers.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.collision import CollisionCandidate, detect_collision
from app.main import app
from app.rules import REASON_CODES
from app.validation import CandidateError
from tests.support import add_lead, add_user
from tests.conftest import requires_database

pytestmark = requires_database

ORG = uuid.UUID("00000000-0000-4000-8000-0000000000ff")
VALID_USCC = "DEM9133010MA2AB1X2"

class _StatementCounter:
    """Counts the SQL statements an engine sends while it is active."""

    def __init__(self, engine):
        self.engine = engine
        self.statements = 0

    def __enter__(self) -> "_StatementCounter":
        event.listen(self.engine, "before_cursor_execute", self._count)
        return self

    def __exit__(self, *exc) -> bool:
        event.remove(self.engine, "before_cursor_execute", self._count)
        return False

    def _count(self, conn, cursor, statement, parameters, context, executemany):
        self.statements += 1

def _client() -> TestClient:
    return TestClient(app)

def test_service_layer_rejects_malformed_candidate(session, engine):
    """The matcher refuses a malformed candidate without querying the database."""
    counter = _StatementCounter(engine)
    with counter:
        with pytest.raises(CandidateError):
            detect_collision(session, ORG, CollisionCandidate(company_name=""))
        with pytest.raises(CandidateError):
            detect_collision(session, ORG, CollisionCandidate(company_name="某个虚构企业有限公司", uscc="DEM9133010MA2AB1X"))
        with pytest.raises(CandidateError):
            detect_collision(session, ORG, CollisionCandidate(company_name="某个虚构企业有限公司", contact_mobile="1380000a"))
    assert counter.statements == 0

def test_service_layer_rejects_negative_org_id(session, engine):
    counter = _StatementCounter(engine)
    with counter:
        with pytest.raises(CandidateError):
            detect_collision(session, -1, CollisionCandidate(company_name="某个虚构企业有限公司"))
        with pytest.raises(CandidateError):
            detect_collision(session, None, CollisionCandidate(company_name="某个虚构企业有限公司"))
    assert counter.statements == 0

@pytest.mark.parametrize(
    "payload",
    [
        {"company_name": ""},
        {"company_name": "   "},
        {"company_name": "某个虚构企业有限公司", "uscc": "DEM9133010MA2AB1X"},
        {"company_name": "某个虚构企业有限公司", "uscc": "DEM9133010MA2AB1X22"},
        {"company_name": "某个虚构企业有限公司", "uscc": "DEM9133010MA2AB1XIO"},
        {"company_name": "某个虚构企业有限公司", "contact_mobile": "1380000a"},
        {"company_name": "某个虚构企业有限公司", "contact_mobile": "12345"},
        {"company_name": "某个虚构企业有限公司", "contact_mobile_hash": "not-a-hash"},
    ],
)
def test_http_layer_rejects_malformed_payload(payload):
    response = _client().post(
        f"/api/v1/organizations/{ORG}/collision-checks",
        json=payload,
    )
    assert response.status_code == 422

def test_http_layer_rejects_non_uuid_org_id():
    response = _client().post(
        "/api/v1/organizations/-1/collision-checks",
        json={"company_name": "某个虚构企业有限公司"},
    )
    assert response.status_code == 422

def test_reason_is_always_one_of_the_known_codes(session, org_id, actor):
    """Whatever the outcome, the reason is an identifier from the closed set."""
    outcomes = []

    rep = add_user(session, org_id, "顾问甲")
    add_lead(session, org_id, company_name="宁波恒达新材料科技股份有限公司", uscc=VALID_USCC, owner=rep)
    outcomes.append(detect_collision(
        session, org_id,
        CollisionCandidate(company_name="宁波恒达新材料科技股份有限公司", uscc=VALID_USCC),
    ))
    outcomes.append(detect_collision(
        session, org_id,
        CollisionCandidate(company_name="完全不存在的虚构企业名称有限公司"),
    ))
    outcomes.append(detect_collision(
        session, org_id,
        CollisionCandidate(company_name="杭州星河智造科技有限公司"),
    ))

    for result in outcomes:
        assert result.reason in REASON_CODES
        assert isinstance(result.reason, str)
        assert result.reason.strip() == result.reason

def test_http_reason_is_one_of_the_known_codes(session, org_id):
    response = _client().post(
        f"/api/v1/organizations/{org_id}/collision-checks",
        json={"company_name": "某个不存在的虚构企业有限公司"},
    )
    assert response.status_code == 200
    assert response.json()["reason"] in REASON_CODES
