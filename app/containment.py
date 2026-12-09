"""Pure containment predicate shared by the matcher and the offline check.

Rule 4 has two branches:
  (a) trigram similarity >= SIMILARITY_THRESHOLD (pg_trgm similarity())
  (b) mutual containment: one normalized name is a substring of the other,
      and the shorter side holds at least MIN_CONTAINMENT_CHARS characters.

Branch (b) must hold in BOTH directions. When the candidate name is longer than
the stored name, the live query uses an equality rewrite over every substring of
the candidate (btree friendly). Above SUBSTRING_MAX_NAME_LEN that rewrite is
skipped, and the reverse direction has to be served by a LIKE fallback:
literal(candidate).contains(stored) - that is, stored in candidate.

This module keeps just the predicate, with no database objects, so the offline
checker (scripts/check_rules_offline.py) exercises exactly the same rule.
"""

from __future__ import annotations

from app.rules import MIN_CONTAINMENT_CHARS, SUBSTRING_MAX_NAME_LEN


def longer_side_is_candidate(norm: str, other: str) -> bool:
    """True when the candidate name is longer than the stored name."""
    return len(norm) > len(other)


def containment_hit(norm: str, other: str) -> bool:
    """Rule 4 branch (b): mutual containment with a long enough short side.

    Either side may be the longer one; the pair matches when the shorter
    normalized name is a substring of the longer one and holds at least
    MIN_CONTAINMENT_CHARS characters.
    """
    if not norm or not other:
        return False
    if min(len(norm), len(other)) < MIN_CONTAINMENT_CHARS:
        return False
    return other in norm or norm in other


def containment_needs_like_fallback(norm: str) -> bool:
    """True when the substring rewrite cannot prove branch (b) alone.

    The equality rewrite over all substrings of the candidate is only run for
    candidates up to SUBSTRING_MAX_NAME_LEN characters; longer candidates use
    the LIKE fallback for the "stored name is inside the candidate" direction.
    """
    return len(norm) > SUBSTRING_MAX_NAME_LEN
