"""Request / response models. The response deliberately carries no staff identity."""

from __future__ import annotations

import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.normalize import normalize_company_name
from app.validation import validate_mobile, validate_uscc
from app.rules import (
    REASON_MOBILE_EXACT, REASON_NAME_CONTAINMENT, REASON_NAME_EXACT,
    REASON_NAME_SIMILARITY, REASON_NO_MATCH, REASON_USCC_EXACT,
)


class CollisionCandidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_name: str = Field(min_length=1, max_length=200)
    uscc: str | None = Field(default=None, max_length=32)
    contact_mobile: str | None = Field(default=None, max_length=32)
    contact_mobile_hash: str | None = Field(default=None, max_length=64, pattern="^[0-9a-f]{64}$")

    @field_validator("company_name")
    @classmethod
    def _name_has_content(cls, value: str) -> str:
        if not normalize_company_name(value):
            raise ValueError("company_name has no usable characters")
        return value

    @field_validator("uscc")
    @classmethod
    def _uscc_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        validate_uscc(value)
        return value

    @field_validator("contact_mobile")
    @classmethod
    def _mobile_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        validate_mobile(value)
        return value


class CollisionResultOut(BaseModel):
    """The only fields a caller may see.

    matched_owner_type is a coarse bucket (self / other_rep / public_pool).
    There is no owner name, no owner_user_id and no created_by in this model,
    which is what makes the privacy test meaningful.
    """

    is_collision: bool
    level: str
    matched_lead_id: uuid.UUID | None = None
    matched_owner_type: str | None = None
    matched_registered_at: datetime | None = None
    matched_stage: str | None = None
    suggestion: str | None = None
    matched_rules: list[str] = Field(default_factory=list)
    similarity: float | None = None
    # The reason is a closed set of identifiers, never free text: the caller
    # resolves the wording, so no user supplied value can end up in the body.
    reason: Literal[
        "uscc_exact",
        "mobile_hash_exact",
        "company_name_norm_exact",
        "name_similarity",
        "name_containment",
        "no_match",
    ]

