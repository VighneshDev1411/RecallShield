import hashlib
from collections import defaultdict

from app.models.domain import (
    DECISIVE_REVIEW_STATUSES,
    CandidateStrength,
    EvidenceRow,
    MatchStatus,
    Outcome,
    RuleSpec,
    UserFacts,
    VerificationResult,
)
from app.verification.rules import evaluate_rule

MISSING_FIELD_NAMES = {
    "model": "model",
    "brand": "brand",
    "upc": "upc",
    "serial": "serial",
    "purchase_date": "purchase_date",
    "manufacture_date": "manufacture_date",
    "region": "region",
}


def evaluate_group(rules: list[RuleSpec], rows: list[EvidenceRow]) -> Outcome:
    required = [(rule, row) for rule, row in zip(rules, rows, strict=True) if rule.required]
    if not required:
        return Outcome.UNKNOWN
    if any(row.outcome == Outcome.FALSE and rule.review_status in DECISIVE_REVIEW_STATUSES for rule, row in required):
        return Outcome.FALSE
    complete = all(rule.coverage_complete for rule in rules)
    if complete and all(row.outcome == Outcome.TRUE for _, row in required):
        return Outcome.TRUE
    return Outcome.UNKNOWN


def criteria_signature(status: MatchStatus, rows: list[EvidenceRow]) -> str:
    material = "|".join(sorted(f"{row.rule_id}:{row.outcome.value}" for row in rows if row.rule_id))
    return hashlib.sha256(f"{status.value}|{material}".encode()).hexdigest()


def verify(
    rules: list[RuleSpec],
    facts: UserFacts,
    *,
    strength: CandidateStrength,
    has_source_provenance: bool = True,
) -> VerificationResult:
    groups: dict[str, list[RuleSpec]] = defaultdict(list)
    for rule in rules:
        groups[rule.group_id].append(rule)
    all_rows: list[EvidenceRow] = []
    group_outcomes: dict[str, Outcome] = {}
    for group_id in sorted(groups):
        group_rules = groups[group_id]
        rows = [evaluate_rule(rule, facts) for rule in group_rules]
        all_rows.extend(rows)
        group_outcomes[group_id] = evaluate_group(group_rules, rows)
    coverage_complete = bool(rules) and all(rule.coverage_complete for rule in rules)
    if not rules or not has_source_provenance:
        status = (
            MatchStatus.INSUFFICIENT_EVIDENCE
            if strength == CandidateStrength.WEAK_SEMANTIC
            else MatchStatus.NEEDS_VERIFICATION
        )
        reason = "No reviewed applicability rules are available for this notice"
        all_rows.append(EvidenceRow(field="rule_coverage", outcome=Outcome.UNKNOWN, reason=reason))
    elif any(outcome == Outcome.TRUE for outcome in group_outcomes.values()):
        status = MatchStatus.CRITERIA_MATCHED
    elif coverage_complete and all(outcome == Outcome.FALSE for outcome in group_outcomes.values()):
        status = MatchStatus.IDENTIFIER_CONFLICT
    elif strength == CandidateStrength.WEAK_SEMANTIC and not any(r.outcome == Outcome.TRUE for r in all_rows):
        status = MatchStatus.INSUFFICIENT_EVIDENCE
    else:
        status = MatchStatus.NEEDS_VERIFICATION
    missing: list[str] = []
    for rule, row in zip([rule for group_id in sorted(groups) for rule in groups[group_id]], all_rows, strict=False):
        if not rule.required or row.outcome != Outcome.UNKNOWN:
            continue
        if row.field.endswith("_verification"):
            missing.append(row.field)
        elif row.user_value is None and row.field in MISSING_FIELD_NAMES:
            missing.append(MISSING_FIELD_NAMES[row.field])
        elif row.field == "manufacture_date":
            missing.append("manufacture_date")
    unique_missing = tuple(dict.fromkeys(missing))
    return VerificationResult(
        status=status,
        evidence=tuple(all_rows),
        missing_fields=unique_missing,
        group_outcomes=group_outcomes,
        criteria_signature=criteria_signature(status, all_rows),
    )
