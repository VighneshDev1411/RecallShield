from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Any


class MatchStatus(StrEnum):
    CRITERIA_MATCHED = "CRITERIA_MATCHED"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    IDENTIFIER_CONFLICT = "IDENTIFIER_CONFLICT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Outcome(StrEnum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


class RuleKind(StrEnum):
    MODEL_IN = "model_in"
    BRAND_IN = "brand_in"
    GTIN_IN = "gtin_in"
    SERIAL_EXACT = "serial_exact"
    SERIAL_PREFIX = "serial_prefix"
    SERIAL_RANGE_NUMERIC = "serial_range_numeric"
    SALE_DATE_RANGE = "sale_date_range"
    MANUFACTURE_DATE_RANGE = "manufacture_date_range"
    REGION_IN = "region_in"
    EXTERNAL_CHECK_REQUIRED = "external_check_required"


class ReviewStatus(StrEnum):
    STRUCTURED_SOURCE = "structured_source"
    MANUALLY_REVIEWED = "manually_reviewed"
    UNREVIEWED = "unreviewed"


class ImageAssociation(StrEnum):
    PRODUCT_EXACT = "product_exact"
    NOTICE_SHARED = "notice_shared"
    UNKNOWN = "unknown"


class IdentifierKind(StrEnum):
    MODEL = "model"
    GTIN = "gtin"


class IdentifierProvenance(StrEnum):
    STRUCTURED_SOURCE = "structured_source"
    PROSE_EXTRACTION = "prose_extraction"
    CURATED = "curated"


class IdentifierTrust(StrEnum):
    STRUCTURED = "structured"
    REVIEWED = "reviewed"
    UNREVIEWED = "unreviewed"
    AMBIGUOUS = "ambiguous"


class CandidateStrength(StrEnum):
    STRICT_EXACT = "strict_exact"
    RELAXED_EXACT = "relaxed_exact"
    STRONG_SEMANTIC = "strong_semantic"
    WEAK_SEMANTIC = "weak_semantic"


DECISIVE_REVIEW_STATUSES = frozenset({ReviewStatus.STRUCTURED_SOURCE, ReviewStatus.MANUALLY_REVIEWED})


@dataclass(frozen=True, slots=True)
class RuleSpec:
    rule_id: str
    group_id: str
    kind: RuleKind
    operator: str
    value: dict[str, Any]
    required: bool
    review_status: ReviewStatus
    source_excerpt: str
    source_url: str | None
    coverage_complete: bool


@dataclass(frozen=True, slots=True)
class UserFacts:
    brand: str | None = None
    model: str | None = None
    upc: str | None = None
    serial: str | None = None
    purchase_date: date | None = None
    region: str | None = None
    model_confirmed: bool = True


@dataclass(frozen=True, slots=True)
class EvidenceRow:
    field: str
    outcome: Outcome
    reason: str
    user_value: str | None = None
    source_criterion: str | None = None
    rule_id: str | None = None
    group_id: str | None = None
    review_status: str | None = None
    source_excerpt: str | None = None
    action_url: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "outcome": self.outcome.value,
            "reason": self.reason,
            "user_value": self.user_value,
            "source_criterion": self.source_criterion,
            "rule_id": self.rule_id,
            "group_id": self.group_id,
            "review_status": self.review_status,
            "source_excerpt": self.source_excerpt,
            "action_url": self.action_url,
        }


@dataclass(frozen=True, slots=True)
class VerificationResult:
    status: MatchStatus
    evidence: tuple[EvidenceRow, ...]
    missing_fields: tuple[str, ...]
    group_outcomes: dict[str, Outcome] = field(default_factory=dict)
    criteria_signature: str = ""
