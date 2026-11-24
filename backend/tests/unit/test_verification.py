from datetime import date

from app.inventory.store import alert_eligible
from app.models.domain import CandidateStrength, MatchStatus, Outcome, ReviewStatus, RuleKind, RuleSpec, UserFacts
from app.verification.evaluate import verify
from app.verification.rules import evaluate_rule

REVIEWED = ReviewStatus.MANUALLY_REVIEWED


def rule(kind, value, *, group="g1", required=True, review=REVIEWED, complete=True, operator="in", rule_id=None):
    return RuleSpec(
        rule_id=rule_id or f"{group}-{kind.value}",
        group_id=group,
        kind=kind,
        operator=operator,
        value=value,
        required=required,
        review_status=review,
        source_excerpt="excerpt",
        source_url="https://www.cpsc.gov/Recalls/example",
        coverage_complete=complete,
    )


ANKER_RULES = [
    rule(RuleKind.MODEL_IN, {"models": ["A1263"]}),
    rule(RuleKind.EXTERNAL_CHECK_REQUIRED, {"field": "serial", "url": "https://www.anker.com/product-recalls"}),
]


def test_anker_model_alone_needs_serial_verification():
    result = verify(ANKER_RULES, UserFacts(model="A1263"), strength=CandidateStrength.STRICT_EXACT)
    assert result.status == MatchStatus.NEEDS_VERIFICATION
    assert "serial_verification" in result.missing_fields
    model_row = next(r for r in result.evidence if r.field == "model")
    assert model_row.outcome == Outcome.TRUE


def test_anker_with_serial_still_needs_manufacturer_verification():
    result = verify(
        ANKER_RULES, UserFacts(model="A1263", serial="AK123456789"), strength=CandidateStrength.STRICT_EXACT
    )
    assert result.status == MatchStatus.NEEDS_VERIFICATION
    serial_row = next(r for r in result.evidence if r.field == "serial_verification")
    assert serial_row.user_value == "•••••••6789"


def test_confirmed_different_model_conflicts_with_reviewed_rule():
    result = verify(ANKER_RULES, UserFacts(model="A1266"), strength=CandidateStrength.STRONG_SEMANTIC)
    assert result.status == MatchStatus.IDENTIFIER_CONFLICT


def test_missing_model_is_unknown_not_conflict():
    result = verify(ANKER_RULES, UserFacts(), strength=CandidateStrength.STRONG_SEMANTIC)
    assert result.status == MatchStatus.NEEDS_VERIFICATION
    assert "model" in result.missing_fields


def test_near_identical_model_is_not_treated_as_exact():
    row = evaluate_rule(rule(RuleKind.MODEL_IN, {"models": ["A1263"]}), UserFacts(model="A-1263"))
    assert row.outcome == Outcome.UNKNOWN
    assert "separators" in row.reason


def test_unreviewed_rule_never_decides():
    unreviewed = rule(RuleKind.MODEL_IN, {"models": ["A1263"]}, review=ReviewStatus.UNREVIEWED, complete=False)
    assert evaluate_rule(unreviewed, UserFacts(model="A1263")).outcome == Outcome.UNKNOWN
    assert evaluate_rule(unreviewed, UserFacts(model="ZZZ9")).outcome == Outcome.UNKNOWN
    result = verify([unreviewed], UserFacts(model="ZZZ9"), strength=CandidateStrength.STRONG_SEMANTIC)
    assert result.status == MatchStatus.NEEDS_VERIFICATION


def test_suggested_unconfirmed_model_is_never_decisive():
    row = evaluate_rule(rule(RuleKind.MODEL_IN, {"models": ["A1263"]}), UserFacts(model="A1263", model_confirmed=False))
    assert row.outcome == Outcome.UNKNOWN


def test_all_true_complete_group_is_criteria_matched():
    rules = [rule(RuleKind.MODEL_IN, {"models": ["FB503"]})]
    result = verify(rules, UserFacts(model="fb503"), strength=CandidateStrength.STRICT_EXACT)
    assert result.status == MatchStatus.CRITERIA_MATCHED


def test_incomplete_coverage_prevents_criteria_matched_and_conflict():
    rules = [rule(RuleKind.MODEL_IN, {"models": ["FB503"]}, complete=False)]
    assert verify(rules, UserFacts(model="FB503"), strength=CandidateStrength.STRICT_EXACT).status == (
        MatchStatus.NEEDS_VERIFICATION
    )
    assert verify(rules, UserFacts(model="X1"), strength=CandidateStrength.STRICT_EXACT).status == (
        MatchStatus.NEEDS_VERIFICATION
    )


def test_or_groups_any_true_group_matches():
    rules = [
        rule(RuleKind.GTIN_IN, {"gtin14": ["00850023783271"]}, group="upc"),
        rule(RuleKind.MODEL_IN, {"models": ["MINI505"]}, group="sku"),
    ]
    result = verify(rules, UserFacts(model="MINI505"), strength=CandidateStrength.STRICT_EXACT)
    assert result.status == MatchStatus.CRITERIA_MATCHED
    assert result.group_outcomes == {"sku": Outcome.TRUE, "upc": Outcome.UNKNOWN}


def test_conflict_requires_every_group_false():
    rules = [
        rule(RuleKind.MODEL_IN, {"models": ["JX050"]}, group="jx050"),
        rule(RuleKind.MODEL_IN, {"models": ["JX075"]}, group="jx075"),
    ]
    assert verify(rules, UserFacts(model="JX100"), strength=CandidateStrength.STRONG_SEMANTIC).status == (
        MatchStatus.IDENTIFIER_CONFLICT
    )


def test_serial_range_endpoints_are_inclusive():
    serial_rule = rule(RuleKind.SERIAL_RANGE_NUMERIC, {"prefix": "ET-", "start": 200, "end": 600, "digits": 6})
    assert evaluate_rule(serial_rule, UserFacts(serial="ET-000200")).outcome == Outcome.TRUE
    assert evaluate_rule(serial_rule, UserFacts(serial="ET-000600")).outcome == Outcome.TRUE
    assert evaluate_rule(serial_rule, UserFacts(serial="ET-000601")).outcome == Outcome.FALSE
    assert evaluate_rule(serial_rule, UserFacts(serial="ET-000199")).outcome == Outcome.FALSE


def test_serial_range_uses_numeric_not_lexicographic_comparison():
    serial_rule = rule(RuleKind.SERIAL_RANGE_NUMERIC, {"prefix": "V", "start": 21306297, "end": 22311517, "digits": 8})
    assert evaluate_rule(serial_rule, UserFacts(serial="V21999999")).outcome == Outcome.TRUE
    assert evaluate_rule(serial_rule, UserFacts(serial="V3")).outcome == Outcome.UNKNOWN


def test_serial_with_different_prefix_is_false_and_wrong_format_unknown():
    serial_rule = rule(RuleKind.SERIAL_RANGE_NUMERIC, {"prefix": "LTA", "start": 50000, "end": 145000, "digits": 7})
    assert evaluate_rule(serial_rule, UserFacts(serial="LTB0060000")).outcome == Outcome.FALSE
    assert evaluate_rule(serial_rule, UserFacts(serial="LTA60000X")).outcome == Outcome.UNKNOWN
    assert evaluate_rule(serial_rule, UserFacts(serial="LTA60000")).outcome == Outcome.UNKNOWN


def test_missing_serial_stays_unknown():
    serial_rule = rule(RuleKind.SERIAL_PREFIX, {"prefixes": ["21H05"]})
    result = verify(
        [rule(RuleKind.MODEL_IN, {"models": ["TRACKER4"]}), serial_rule],
        UserFacts(model="Tracker4"),
        strength=CandidateStrength.STRICT_EXACT,
    )
    assert result.status == MatchStatus.NEEDS_VERIFICATION
    assert "serial" in result.missing_fields


def test_purchase_date_cannot_prove_manufacture_date():
    manufacture = rule(RuleKind.MANUFACTURE_DATE_RANGE, {"start": "2025-07-01", "end": "2025-08-31"})
    assert evaluate_rule(manufacture, UserFacts(purchase_date=date(2025, 9, 15))).outcome == Outcome.UNKNOWN


def test_purchase_before_manufacture_window_is_false():
    manufacture = rule(RuleKind.MANUFACTURE_DATE_RANGE, {"start": "2025-07-01", "end": "2025-08-31"})
    assert evaluate_rule(manufacture, UserFacts(purchase_date=date(2025, 6, 1))).outcome == Outcome.FALSE


def test_sale_window_resale_is_unknown_when_flagged():
    sale = rule(
        RuleKind.SALE_DATE_RANGE, {"start": "2020-05-01", "end": "2022-06-30", "purchase_may_follow_sale_window": True}
    )
    assert evaluate_rule(sale, UserFacts(purchase_date=date(2023, 1, 1))).outcome == Outcome.UNKNOWN
    assert evaluate_rule(sale, UserFacts(purchase_date=date(2019, 1, 1))).outcome == Outcome.FALSE
    assert evaluate_rule(sale, UserFacts(purchase_date=date(2021, 1, 1))).outcome == Outcome.TRUE


def test_invalid_upc_is_unknown_not_false():
    upc_rule = rule(RuleKind.GTIN_IN, {"gtin14": ["00840147407689"]})
    assert evaluate_rule(upc_rule, UserFacts(upc="840147407688")).outcome == Outcome.UNKNOWN
    assert evaluate_rule(upc_rule, UserFacts(upc="840147407689")).outcome == Outcome.TRUE


def test_prefix_operator_accepts_color_suffix_variants():
    prefix_rule = rule(RuleKind.MODEL_IN, {"models": ["VGIC53024B"]}, operator="prefix")
    assert evaluate_rule(prefix_rule, UserFacts(model="VGIC53024BWHLP")).outcome == Outcome.TRUE
    assert evaluate_rule(prefix_rule, UserFacts(model="VGIC5302")).outcome == Outcome.FALSE


def test_no_rules_weak_candidate_is_insufficient_evidence():
    assert verify([], UserFacts(), strength=CandidateStrength.WEAK_SEMANTIC).status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert verify([], UserFacts(), strength=CandidateStrength.STRONG_SEMANTIC).status == MatchStatus.NEEDS_VERIFICATION


def test_missing_source_provenance_is_never_matched():
    result = verify(
        [rule(RuleKind.MODEL_IN, {"models": ["FB503"]})],
        UserFacts(model="FB503"),
        strength=CandidateStrength.STRICT_EXACT,
        has_source_provenance=False,
    )
    assert result.status == MatchStatus.NEEDS_VERIFICATION


def test_optional_external_check_does_not_block_match():
    rules = [
        rule(RuleKind.SERIAL_PREFIX, {"prefixes": ["S46012302"]}),
        rule(RuleKind.EXTERNAL_CHECK_REQUIRED, {"field": "serial"}, required=False),
    ]
    result = verify(rules, UserFacts(serial="S46012302123456"), strength=CandidateStrength.STRONG_SEMANTIC)
    assert result.status == MatchStatus.CRITERIA_MATCHED


def test_criteria_signature_changes_only_with_material_outcomes():
    first = verify(ANKER_RULES, UserFacts(model="A1263"), strength=CandidateStrength.STRICT_EXACT)
    again = verify(
        ANKER_RULES, UserFacts(model="A1263", purchase_date=date(2020, 1, 1)), strength=CandidateStrength.STRICT_EXACT
    )
    changed = verify(ANKER_RULES, UserFacts(model="A1266"), strength=CandidateStrength.STRICT_EXACT)
    assert first.criteria_signature == again.criteria_signature
    assert first.criteria_signature != changed.criteria_signature


def test_alerts_require_opt_in_strict_identifier_and_alertable_status():
    assert alert_eligible(MatchStatus.NEEDS_VERIFICATION, CandidateStrength.STRICT_EXACT, True)
    assert not alert_eligible(MatchStatus.NEEDS_VERIFICATION, CandidateStrength.STRICT_EXACT, False)
    assert not alert_eligible(MatchStatus.NEEDS_VERIFICATION, CandidateStrength.STRONG_SEMANTIC, True)
    assert not alert_eligible(MatchStatus.IDENTIFIER_CONFLICT, CandidateStrength.STRICT_EXACT, True)
    assert not alert_eligible(MatchStatus.INSUFFICIENT_EVIDENCE, CandidateStrength.STRICT_EXACT, True)
