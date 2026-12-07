"""Mobile-number hashing.

Raw mobile numbers are never stored: only sha256(salt + ":" + digits) is kept,
so a database dump cannot be used to recover contact numbers.
"""

from __future__ import annotations

import hashlib

from app.normalize import normalize_mobile


def hash_mobile(raw: str, salt: str) -> str:
    digits = normalize_mobile(raw)
    digest = hashlib.sha256(f"{salt}:{digits}".encode("utf-8")).hexdigest()
    return digest

