"""Small helpers shared by the test modules."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

from app.collision import CollisionCandidate, detect_collision
from app.config import Settings
from app.hashing import hash_mobile
from app.models import Lead, User
from app.normalize import normalize_company_name

# A frozen clock keeps the 90-day eligibility window deterministic.
NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)

SALT = os.environ.get("PHONE_HASH_SALT", "pytest-salt-2334")

SETTINGS = Settings(
    database_url=os.environ.get("DATABASE_URL", "unused"),
    phone_hash_salt=SALT,
)


def add_user(session, org_id: uuid.UUID, display_name: str) -> User:
    user = User(id=uuid.uuid4(), org_id=org_id, display_name=display_name)
    session.add(user)
    session.commit()
    return user


def add_lead(
    session,
    org_id: uuid.UUID,
    *,
    company_name: str,
    uscc: str | None = None,
    mobile: str | None = None,
    owner: User | None = None,
    is_public_pool: bool | None = None,
    stage: str = "new",
    registered_at: datetime | None = None,
    lost_closed_at: datetime | None = None,
    deleted_at: datetime | None = None,
    site_id: uuid.UUID | None = None,
) -> Lead:
    public = owner is None if is_public_pool is None else is_public_pool
    lead = Lead(
        id=uuid.uuid4(),
        org_id=org_id,
        site_id=site_id or uuid.uuid4(),
        company_name=company_name,
        company_name_norm=normalize_company_name(company_name),
        uscc=uscc,
        contact_mobile_hash=hash_mobile(mobile, SALT) if mobile else None,
        owner_user_id=None if public else (owner.id if owner else None),
        is_public_pool=public,
        stage=stage,
        registered_at=registered_at or (NOW - timedelta(days=30)),
        lost_closed_at=lost_closed_at,
        created_by=owner.id if owner else None,
        deleted_at=deleted_at,
    )
    session.add(lead)
    session.commit()
    return lead


def detect(
    session,
    org_id: uuid.UUID,
    *,
    company_name: str,
    uscc: str | None = None,
    mobile: str | None = None,
    actor: User | None = None,
):
    candidate = CollisionCandidate(
        company_name=company_name,
        uscc=uscc,
        contact_mobile=mobile,
        actor_user_id=actor.id if actor else None,
    )
    return detect_collision(session, org_id, candidate, now=NOW, settings=SETTINGS)

