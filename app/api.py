"""HTTP surface: one detection endpoint plus a health probe."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.collision import CollisionCandidate, detect_collision
from app.db import get_db
from app.schemas import CollisionCandidateIn, CollisionResultOut
from app.validation import CandidateError

router = APIRouter(prefix="/api/v1", tags=["collision"])


def _actor_from_header(raw: str | None) -> uuid.UUID | None:
    """Mock auth: the real deployment reads the rep id from the JWT subject."""
    if raw is None or raw == "":
        return None
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-Actor-User-Id must be a UUID") from exc


@router.post(
    "/organizations/{org_id}/collision-checks",
    response_model=CollisionResultOut,
    status_code=status.HTTP_200_OK,
)
def create_collision_check(
    org_id: uuid.UUID,
    payload: CollisionCandidateIn,
    x_actor_user_id: str | None = Header(default=None, alias="X-Actor-User-Id"),
    session: Session = Depends(get_db),
) -> CollisionResultOut:
    actor = _actor_from_header(x_actor_user_id)
    candidate = CollisionCandidate(
        company_name=payload.company_name,
        uscc=payload.uscc,
        contact_mobile=payload.contact_mobile,
        contact_mobile_hash=payload.contact_mobile_hash,
        actor_user_id=actor,
    )
    try:
        return detect_collision(session, org_id, candidate)
    except (CandidateError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

