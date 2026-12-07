"""Normalization helpers shared by write paths (import) and the matcher.

company_name_norm keeps every CJK character and every ASCII letter/digit,
drops whitespace, punctuation and brackets, and is case folded. The legal
entity suffix (有限公司 / 股份有限公司 ...) is intentionally NOT stripped:
two names that only differ by their suffix stay distinct for rule 3 and are
left to rule 4 (similarity / containment), which keeps false positives down.
"""

from __future__ import annotations

import re
import unicodedata

# Anything that is not 0-9, a-z or a CJK ideograph is dropped.
_NOISE = re.compile(r"[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+")
_NON_DIGIT = re.compile(r"\D+")


def normalize_company_name(name: str) -> str:
    """NFKC -> casefold -> strip punctuation/space -> lower-case alnum + CJK."""
    if not isinstance(name, str):
        raise TypeError("company_name must be a string")
    folded = unicodedata.normalize("NFKC", name).casefold()
    return _NOISE.sub("", folded)


def normalize_uscc(raw: str) -> str:
    """Unify a unified social credit code: NFKC, upper case, no spaces/dashes."""
    folded = unicodedata.normalize("NFKC", raw).strip().upper()
    return re.sub(r"[^0-9A-Z]+", "", folded)


def normalize_mobile(raw: str) -> str:
    """Keep digits only; a usable mobile number needs at least 6 digits."""
    digits = _NON_DIGIT.sub("", unicodedata.normalize("NFKC", raw))
    if len(digits) < 6:
        raise ValueError("contact_mobile must contain at least 6 digits")
    return digits

