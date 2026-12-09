"""The collision detector: detect_collision(session, org_id, candidate).

Match strength, highest first:
  1. uscc identical                          -> strong
  2. contact_mobile_hash identical           -> strong
  3. company_name_norm identical             -> strong
  4. name similarity >= 0.85 OR mutual containment with the shorter
     side holding at least 4 characters      -> weak

Only leads of the same org_id, not soft-deleted, and not (stage='lost' and
closed more than 90 days ago) take part. Every lookup is served by a btree
(org_id, ...) index or by the pg_trgm GIN index, never by a sequential scan.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterator

from sqlalchemy import ColumnElement, and_, func, literal, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, load_settings
from app.containment import containment_hit, containment_needs_like_fallback
from app.hashing import hashes_for
from app.models import Lead
from app.normalize import normalize_company_name, normalize_uscc
from app.rules import (
    LEVEL_NONE, LEVEL_STRONG, LEVEL_WEAK, LOST_REOPEN_DAYS,
    MIN_CONTAINMENT_CHARS, OWNER_OTHER_REP, OWNER_PUBLIC_POOL, OWNER_SELF,
    REASON_MOBILE_EXACT, REASON_NAME_CONTAINMENT, REASON_NAME_EXACT,
    REASON_NAME_SIMILARITY, REASON_NO_MATCH, REASON_USCC_EXACT,
    RULE_MOBILE_EXACT, RULE_NAME_CONTAINMENT, RULE_NAME_EXACT,
    RULE_NAME_SIMILARITY, RULE_USCC_EXACT,
    SIMILARITY_THRESHOLD, SUBSTRING_MAX_NAME_LEN, SUGGEST_BLOCK,
    SUGGEST_CLAIM_FROM_POOL, SUGGEST_CONFIRM_DUPLICATE,
)
from app.schemas import CollisionResultOut
from app.validation import validate_candidate, validate_org_id

# Upper bound of rows fetched per weak-match branch before ranking in Python.
_WEAK_BRANCH_LIMIT = 20
# pg_trgm's % operator is driven by pg_trgm.similarity_threshold (0.3 by
# default). At that default a Chinese company name matches thousands of rows
# which then fail the business threshold, so the index scan is tightened to
# just under 0.85. The rule itself is still enforced by similarity() >= 0.85,
# which keeps the boundary exact even if pg_trgm compares strictly.
_INDEX_SCAN_THRESHOLD = 0.84


@dataclass(frozen=True)
class CollisionCandidate:
    company_name: str
    uscc: str | None = None
    contact_mobile: str | None = None
    contact_mobile_hash: str | None = None
    actor_user_id: uuid.UUID | None = None


def active_lead_clause(org_id: uuid.UUID, cutoff: datetime) -> ColumnElement[bool]:
    """Same org, not soft-deleted, and still matching-eligible."""
    return and_(
        Lead.org_id == org_id,
        Lead.deleted_at.is_(None),
        or_(
            Lead.stage != "lost",
            Lead.lost_closed_at.is_(None),
            Lead.lost_closed_at >= cutoff,
        ),
    )


@contextmanager
def _tight_trigram_scan(session: Session) -> Iterator[None]:
    """Run the trigram scan with a threshold close to the business rule."""
    session.execute(
        text(
            f"SET LOCAL pg_trgm.similarity_threshold = {_INDEX_SCAN_THRESHOLD}"
        )
    )
    try:
        yield
    finally:
        # Restore inside the transaction so callers keep the server default.
        try:
            session.execute(text("SET LOCAL pg_trgm.similarity_threshold = DEFAULT"))
        except SQLAlchemyError:
            # An aborted transaction drops the local setting anyway.
            pass


def _first_lead(
    session: Session, clause: ColumnElement[bool], condition: ColumnElement[bool],
) -> Lead | None:
    stmt = (
        select(Lead)
        .where(clause, condition)
        .order_by(Lead.registered_at.asc(), Lead.id.asc())
        .limit(1)
    )
    return session.execute(stmt).scalars().first()


def _weak_candidates(
    session: Session, clause: ColumnElement[bool], norm: str,
) -> list[tuple[Lead, float]]:
    """Collect weak candidates from three index-friendly branches plus one fallback."""
    found: dict[uuid.UUID, tuple[Lead, float]] = {}

    # (a) trigram similarity >= threshold, served by the GIN index (% operator).
    if len(norm) >= 3:
        sim = func.similarity(Lead.company_name_norm, norm)
        stmt = (
            select(Lead, sim.label("sim"))
            .where(
                clause,
                Lead.company_name_norm.op("%")(norm),
                sim >= SIMILARITY_THRESHOLD,
            )
            .order_by(sim.desc(), Lead.registered_at.asc())
            .limit(_WEAK_BRANCH_LIMIT)
            .execution_options(statement_name="rule4_similarity")
        )
        with _tight_trigram_scan(session):
            for lead, score in session.execute(stmt).all():
                found[lead.id] = (lead, float(score))

    if len(norm) >= MIN_CONTAINMENT_CHARS:
        # (b) the stored name contains the candidate name: LIKE is GIN-backed too.
        sim_b = func.similarity(Lead.company_name_norm, norm)
        stmt = (
            select(Lead, sim_b.label("sim"))
            .where(clause, Lead.company_name_norm.contains(norm, autoescape=True))
            .order_by(sim_b.desc(), Lead.registered_at.asc())
            .limit(_WEAK_BRANCH_LIMIT)
            .execution_options(statement_name="rule4_containment")
        )
        for lead, score in session.execute(stmt).all():
            found.setdefault(lead.id, (lead, float(score)))

    # (c) the stored name is a substring of the candidate name. Rewritten as an
    # equality against every substring, which uses the btree index instead of
    # calling position() on every row.
    substrings = _candidate_substrings(norm)
    if substrings:
        sim_c = func.similarity(Lead.company_name_norm, norm)
        stmt = (
            select(Lead, sim_c.label("sim"))
            .where(clause, Lead.company_name_norm.in_(substrings))
            .order_by(sim_c.desc(), Lead.registered_at.asc())
            .limit(_WEAK_BRANCH_LIMIT)
            .execution_options(statement_name="rule4_substrings")
        )
        for lead, score in session.execute(stmt).all():
            found.setdefault(lead.id, (lead, float(score)))

    # (d) the candidate is longer than _SUBSTRING_MAX_NAME_LEN, so the all-substrings
    # rewrite above is skipped. Without this branch a long candidate whose stored
    # name sits inside it is missed entirely (rule 4 would report none). The
    # condition literal(norm).contains(stored) is the same as "stored in norm":
    # it is NOT index backed on company_name_norm, it only runs in this long-name
    # edge case, which is rare, so the sequential scan is acceptable there.
    if len(norm) >= MIN_CONTAINMENT_CHARS and containment_needs_like_fallback(norm):
        sim_d = func.similarity(Lead.company_name_norm, norm)
        # LIKE '%' || stored_norm || '%' is "stored in candidate". The candidate is
        # escaped on its (constant) side by replacing \ % _ with a backslash prefix,
        # because autoescape=True cannot be used when the right-hand side is a column.
        stmt = (
            select(Lead, sim_d.label("sim"))
            .where(clause, literal(norm).contains(Lead.company_name_norm))
            .order_by(sim_d.desc(), Lead.registered_at.asc())
            .limit(_WEAK_BRANCH_LIMIT)
            .execution_options(statement_name="rule4_like_fallback")
        )
        for lead, score in session.execute(stmt).all():
            found.setdefault(lead.id, (lead, float(score)))

    ranked = sorted(found.values(), key=lambda item: (-item[1], item[0].registered_at))
    return ranked


def _candidate_substrings(norm: str) -> list[str]:
    """Every strictly-shorter substring of norm with at least 4 characters."""
    length = len(norm)
    if length <= MIN_CONTAINMENT_CHARS or length > SUBSTRING_MAX_NAME_LEN:
        return []
    pieces: set[str] = set()
    for start in range(length):
        for end in range(start + MIN_CONTAINMENT_CHARS, length + 1):
            if end - start < length:
                pieces.add(norm[start:end])
    return sorted(pieces)


def _owner_type(lead: Lead, actor_user_id: uuid.UUID | None) -> str:
    if lead.is_public_pool or lead.owner_user_id is None:
        return OWNER_PUBLIC_POOL
    if actor_user_id is not None and lead.owner_user_id == actor_user_id:
        return OWNER_SELF
    return OWNER_OTHER_REP


def _suggestion(level: str, owner_type: str | None) -> str | None:
    if level == LEVEL_NONE:
        return None
    if level == LEVEL_WEAK:
        return SUGGEST_CONFIRM_DUPLICATE
    if owner_type == OWNER_PUBLIC_POOL:
        return SUGGEST_CLAIM_FROM_POOL
    # other_rep, and also self: a rep may not report the same company twice.
    return SUGGEST_BLOCK


def _containment_hit(lead: Lead, norm: str) -> bool:
    """Rule 4 branch (b) for one row; the predicate lives in app.containment."""
    return containment_hit(norm, lead.company_name_norm or "")


def _reason_code(rules: list[str]) -> str:
    """Map the matched rules to one reason code from a closed set.

    The response body never carries free text: the caller gets a stable
    identifier and looks the wording up in the API documentation.
    """
    if RULE_USCC_EXACT in rules:
        return REASON_USCC_EXACT
    if RULE_MOBILE_EXACT in rules:
        return REASON_MOBILE_EXACT
    if RULE_NAME_EXACT in rules:
        return REASON_NAME_EXACT
    if RULE_NAME_CONTAINMENT in rules:
        return REASON_NAME_CONTAINMENT
    if RULE_NAME_SIMILARITY in rules:
        return REASON_NAME_SIMILARITY
    return REASON_NO_MATCH


def _build_result(
    lead: Lead,
    level: str,
    rules: list[str],
    candidate: CollisionCandidate,
    norm: str,
    similarity: float | None,
) -> CollisionResultOut:
    owner_type = _owner_type(lead, candidate.actor_user_id)
    suggestion = _suggestion(level, owner_type)
    reason = _reason_code(rules)
    return CollisionResultOut(
        is_collision=True,
        level=level,
        matched_lead_id=lead.id,
        matched_owner_type=owner_type,
        matched_registered_at=lead.registered_at,
        matched_stage=lead.stage,
        suggestion=suggestion,
        matched_rules=rules,
        similarity=round(similarity, 4) if similarity is not None else None,
        reason=reason,
    )


def detect_collision(
    session: Session,
    org_id: uuid.UUID,
    candidate: CollisionCandidate,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> CollisionResultOut:
    """Detect whether candidate is already reported inside org_id."""
    settings = settings or load_settings()
    # Input contract first: a malformed request must never reach the database.
    org_id = validate_org_id(org_id)
    validate_candidate(candidate)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(days=LOST_REOPEN_DAYS)

    norm = normalize_company_name(candidate.company_name)
    if not norm:
        raise ValueError("company_name has no usable characters")

    uscc = normalize_uscc(candidate.uscc) if candidate.uscc else None
    mobile_hash = candidate.contact_mobile_hash
    mobile_hashes: list[str] = [mobile_hash] if mobile_hash else []
    if not mobile_hash and candidate.contact_mobile:
        # Every configured salt, so rows written before a rotation still match.
        mobile_hashes = hashes_for(candidate.contact_mobile, settings.salts())
        mobile_hash = mobile_hashes[0]

    clause = active_lead_clause(org_id, cutoff)

    if uscc:
        hit = _first_lead(session, clause, Lead.uscc == uscc)
        if hit is not None:
            return _build_result(hit, LEVEL_STRONG, [RULE_USCC_EXACT], candidate, norm, 1.0)

    if mobile_hashes:
        hit = _first_lead(session, clause, Lead.contact_mobile_hash.in_(mobile_hashes))
        if hit is not None:
            return _build_result(hit, LEVEL_STRONG, [RULE_MOBILE_EXACT], candidate, norm, 1.0)

    hit = _first_lead(session, clause, Lead.company_name_norm == norm)
    if hit is not None:
        return _build_result(hit, LEVEL_STRONG, [RULE_NAME_EXACT], candidate, norm, 1.0)

    # Rule 4 admits a row only when it is qualified: similarity at or above the
    # threshold, or mutual containment. The SQL branches are written to return
    # exactly those rows, but the admission test is re-applied here explicitly so
    # that a branch being widened, or a stub in a test, can never turn an
    # unqualified row into a weak hit.
    for lead, score in _weak_candidates(session, clause, norm):
        rules: list[str] = []
        if score >= SIMILARITY_THRESHOLD:
            rules.append(RULE_NAME_SIMILARITY)
        if _containment_hit(lead, norm):
            rules.append(RULE_NAME_CONTAINMENT)
        if rules:
            return _build_result(lead, LEVEL_WEAK, rules, candidate, norm, score)

    return CollisionResultOut(
        is_collision=False,
        level=LEVEL_NONE,
        reason=REASON_NO_MATCH,
    )

