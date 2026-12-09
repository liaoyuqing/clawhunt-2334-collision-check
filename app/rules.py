"""Fixed matching rules and thresholds (spec section 本单范围).

Every number below is a fixed business constant from the order requirement:
it is deliberately hard-coded instead of being read from the environment,
so a deployment cannot silently diverge from the accepted scoring rules.
"""

from __future__ import annotations

# Rule 4: normalized company-name similarity -> weak match.
SIMILARITY_THRESHOLD = 0.85

# Rule 4 second branch: mutual containment, shorter side must have >= N chars.
MIN_CONTAINMENT_CHARS = 4

# Above this candidate length the all-substrings equality rewrite is skipped;
# the "stored name inside candidate" direction then uses a LIKE fallback.
SUBSTRING_MAX_NAME_LEN = 64

# A lead in stage 'lost' that was closed more than N days ago is not matched
# (the company may be reported again).
LOST_REOPEN_DAYS = 90

# Rule codes used in matched_rules / reason.
RULE_USCC_EXACT = "uscc_exact"
RULE_MOBILE_EXACT = "mobile_hash_exact"
RULE_NAME_EXACT = "company_name_norm_exact"
RULE_NAME_SIMILARITY = "company_name_similarity"
RULE_NAME_CONTAINMENT = "company_name_containment"

LEVEL_STRONG = "strong"
LEVEL_WEAK = "weak"
LEVEL_NONE = "none"

OWNER_SELF = "self"
OWNER_OTHER_REP = "other_rep"
OWNER_PUBLIC_POOL = "public_pool"

SUGGEST_BLOCK = "block"
SUGGEST_CLAIM_FROM_POOL = "claim_from_pool"
SUGGEST_CONFIRM_DUPLICATE = "confirm_duplicate"

# The reason code is a closed set: the response body may only carry one of
# these identifiers, never free text assembled from user input.
REASON_USCC_EXACT = "uscc_exact"
REASON_MOBILE_EXACT = "mobile_hash_exact"
REASON_NAME_EXACT = "company_name_norm_exact"
REASON_NAME_SIMILARITY = "name_similarity"
REASON_NAME_CONTAINMENT = "name_containment"
REASON_NO_MATCH = "no_match"

REASON_CODES = (
    REASON_USCC_EXACT,
    REASON_MOBILE_EXACT,
    REASON_NAME_EXACT,
    REASON_NAME_SIMILARITY,
    REASON_NAME_CONTAINMENT,
    REASON_NO_MATCH,
)

# Wording for each rule code.  The API body carries the identifier only;
# this table is the single place where the Chinese wording is defined.
RULE_TEXT = {
    RULE_USCC_EXACT: "统一社会信用代码完全一致",
    RULE_MOBILE_EXACT: "联系手机号哈希一致",
    RULE_NAME_EXACT: "归一化企业名完全相同",
    RULE_NAME_SIMILARITY: "归一化企业名相似度达到阈值",
    RULE_NAME_CONTAINMENT: "归一化企业名互相包含且较短者不少于 4 个字",
}

