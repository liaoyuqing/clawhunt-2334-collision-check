"""Mobile-number hashing.

Raw mobile numbers are never stored: only sha256(salt + ":" + digits) is kept,
so a database dump cannot be used to recover contact numbers.

hashes_for() returns one digest per configured salt, so a rotation window can
match rows written under the previous salt while still writing the new one.
"""

from __future__ import annotations

import hashlib

from app.normalize import normalize_mobile


def hash_mobile(raw: str, salt: str) -> str:
    digits = normalize_mobile(raw)
    digest = hashlib.sha256(f"{salt}:{digits}".encode("utf-8")).hexdigest()
    return digest


def hashes_for(raw: str, salts: tuple[str, ...]) -> list[str]:
    """One digest per salt, newest first; duplicates are dropped."""
    seen: list[str] = []
    for salt in salts:
        digest = hash_mobile(raw, salt)
        if digest not in seen:
            seen.append(digest)
    return seen
