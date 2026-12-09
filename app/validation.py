"""Explicit input validation for a detection request.

Every check in this module runs *before* the first SQL statement is issued:
a malformed request is rejected without touching the database.  The rules
are fixed constants, deliberately not read from the environment, so a
deployment cannot loosen them by accident.

Rejected input raises CandidateError, which the HTTP layer turns into 422.
"""

from __future__ import annotations

import re
import uuid

# A unified social credit code is exactly 18 characters.  The alphabet is
# the one of GB 32100: digits plus letters, without I, O, S, V and Z.
USCC_PATTERN = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{18}$")
# Separators that the documented rule-1 normalization removes before matching.
USCC_SEPARATORS = re.compile(r"[^0-9A-Z]+")
# A phone number: optional leading plus, then digits only.
MOBILE_PATTERN = re.compile(r"^\+?\d{6,20}$")
# Characters a phone number may contain: digits, a leading plus and the
# usual separators.  A letter is never acceptable.
MOBILE_ALLOWED = re.compile(r"^[+0-9][0-9 ()-]{4,31}$")
MOBILE_NON_DIGIT = re.compile(r"\D+")

COMPANY_NAME_MIN = 1
COMPANY_NAME_MAX = 200
MOBILE_DIGITS_MIN = 6
MOBILE_DIGITS_MAX = 20


class CandidateError(ValueError):
    """Raised when a detection request does not satisfy the input contract."""


def validate_org_id(org_id: object) -> uuid.UUID:
    """Accept only a real UUID; reject negative numbers, None and free text."""
    if isinstance(org_id, uuid.UUID):
        return org_id
    if not isinstance(org_id, str):
        raise CandidateError("org_id must be a UUID string")
    try:
        return uuid.UUID(org_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise CandidateError("org_id must be a UUID string") from exc


def validate_uscc(raw: object) -> str:
    """Normalize like the matcher does, then require exactly 18 valid chars."""
    if not isinstance(raw, str):
        raise CandidateError("uscc must be a string")
    normalized = USCC_SEPARATORS.sub("", raw.upper())
    if not USCC_PATTERN.match(normalized):
        raise CandidateError(
            "uscc must normalize to 18 characters of 0-9 and A-HJ-NPQRTUWXY"
        )
    return normalized


def validate_mobile(raw: object) -> str:
    """Require a digit-only phone number; letters and empty input are refused."""
    if not isinstance(raw, str):
        raise CandidateError("contact_mobile must be a string")
    if not MOBILE_ALLOWED.match(raw):
        raise CandidateError(
            "contact_mobile must be 6 to 20 digits with an optional leading +"
        )
    digits = MOBILE_NON_DIGIT.sub("", raw)
    if not MOBILE_DIGITS_MIN <= len(digits) <= MOBILE_DIGITS_MAX:
        raise CandidateError(
            "contact_mobile must hold %d to %d digits"
            % (MOBILE_DIGITS_MIN, MOBILE_DIGITS_MAX)
        )
    return digits


def validate_candidate(candidate: object) -> None:
    """Check every field of a candidate before the matcher touches the DB."""
    if candidate is None or not hasattr(candidate, "company_name"):
        raise CandidateError("candidate is required")

    name = candidate.company_name
    if not isinstance(name, str):
        raise CandidateError("company_name must be a string")
    if not COMPANY_NAME_MIN <= len(name) <= COMPANY_NAME_MAX:
        raise CandidateError(
            "company_name must be between %d and %d characters"
            % (COMPANY_NAME_MIN, COMPANY_NAME_MAX)
        )

    uscc = getattr(candidate, "uscc", None)
    if uscc is not None:
        validate_uscc(uscc)

    mobile = getattr(candidate, "contact_mobile", None)
    if mobile is not None:
        validate_mobile(mobile)

    mobile_hash = getattr(candidate, "contact_mobile_hash", None)
    if mobile_hash is not None:
        if not isinstance(mobile_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", mobile_hash):
            raise CandidateError("contact_mobile_hash must be 64 lowercase hex characters")
