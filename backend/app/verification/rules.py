import re
from collections.abc import Callable
from datetime import date

from app.ingestion.normalize import gtin_key, mask_serial, model_key, normalize_brand, normalize_serial
from app.models.domain import DECISIVE_REVIEW_STATUSES, EvidenceRow, Outcome, RuleKind, RuleSpec, UserFacts

UNREVIEWED_REASON = "Rule was extracted automatically and has not been reviewed; verify against the official notice"


def evidence(rule: RuleSpec, field: str, outcome: Outcome, reason: str, user_value: str | None) -> EvidenceRow:
    return EvidenceRow(
        field=field,
        outcome=outcome,
        reason=reason,
        user_value=user_value,
        source_criterion=describe_criterion(rule),
        rule_id=rule.rule_id,
        group_id=rule.group_id,
        review_status=rule.review_status.value,
        source_excerpt=rule.source_excerpt,
        action_url=rule.value.get("url") if rule.kind == RuleKind.EXTERNAL_CHECK_REQUIRED else None,
    )


def describe_criterion(rule: RuleSpec) -> str:
    value = rule.value
    match rule.kind:
        case RuleKind.MODEL_IN:
            label = "Model starts with " if rule.operator == "prefix" else "Model in "
            return label + ", ".join(value.get("models", [])[:12])
        case RuleKind.BRAND_IN:
            return "Brand in " + ", ".join(value.get("brands", []))
        case RuleKind.GTIN_IN:
            return "UPC/GTIN in " + ", ".join(value.get("digits", value.get("gtin14", []))[:12])
        case RuleKind.SERIAL_EXACT:
            return f"Serial is one of {len(value.get('serials', []))} listed values"
        case RuleKind.SERIAL_PREFIX:
            return "Serial starts with " + ", ".join(value.get("prefixes", []))
        case RuleKind.SERIAL_RANGE_NUMERIC:
            prefix = value.get("prefix", "")
            return f"Serial {prefix}{value.get('start')} through {prefix}{value.get('end')}"
        case RuleKind.SALE_DATE_RANGE:
            return f"Sold {value.get('start') or 'any time'} to {value.get('end') or 'any time'}"
        case RuleKind.MANUFACTURE_DATE_RANGE:
            return f"Manufactured {value.get('start') or 'any time'} to {value.get('end') or 'any time'}"
        case RuleKind.REGION_IN:
            return "Sold in " + ", ".join(value.get("regions", []))
        case RuleKind.EXTERNAL_CHECK_REQUIRED:
            return value.get("instructions") or "Manufacturer verification required"
    return rule.kind.value


def parse_rule_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def evaluate_model(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    if not facts.model:
        return evidence(rule, "model", Outcome.UNKNOWN, "Model not provided", None)
    key = model_key(facts.model)
    if key is None:
        return evidence(rule, "model", Outcome.UNKNOWN, "Model could not be normalized", facts.model)
    strict_values = set(rule.value.get("models", []))
    relaxed_values = {mk.relaxed for mk in (model_key(m) for m in strict_values) if mk}
    reviewed = rule.review_status in DECISIVE_REVIEW_STATUSES
    if rule.operator == "prefix":
        strict_hit = any(key.strict.startswith(value) for value in strict_values)
        relaxed_hit = any(key.relaxed.startswith(value) for value in relaxed_values)
    else:
        strict_hit = key.strict in strict_values
        relaxed_hit = key.relaxed in relaxed_values
    if strict_hit:
        if not facts.model_confirmed:
            return evidence(rule, "model", Outcome.UNKNOWN, "Model was suggested, not confirmed by you", facts.model)
        if reviewed:
            return evidence(rule, "model", Outcome.TRUE, "Confirmed model matches source criterion", facts.model)
        return evidence(
            rule, "model", Outcome.UNKNOWN, f"Model appears in notice text. {UNREVIEWED_REASON}", facts.model
        )
    if relaxed_hit:
        return evidence(
            rule,
            "model",
            Outcome.UNKNOWN,
            "Model matches only after removing separators; near-identical models are not treated as exact",
            facts.model,
        )
    if not reviewed:
        return evidence(
            rule, "model", Outcome.UNKNOWN, f"Model not in extracted list. {UNREVIEWED_REASON}", facts.model
        )
    if not facts.model_confirmed:
        return evidence(rule, "model", Outcome.UNKNOWN, "Model was suggested, not confirmed by you", facts.model)
    return evidence(rule, "model", Outcome.FALSE, "Confirmed model is not listed for this product", facts.model)


def evaluate_brand(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    brand = normalize_brand(facts.brand)
    if brand is None:
        return evidence(rule, "brand", Outcome.UNKNOWN, "Brand not provided", None)
    listed = set(rule.value.get("brands", []))
    if brand in listed:
        return evidence(rule, "brand", Outcome.TRUE, "Confirmed brand matches source criterion", facts.brand)
    if rule.review_status not in DECISIVE_REVIEW_STATUSES:
        return evidence(rule, "brand", Outcome.UNKNOWN, UNREVIEWED_REASON, facts.brand)
    return evidence(rule, "brand", Outcome.FALSE, "Confirmed brand is not listed for this product", facts.brand)


def evaluate_gtin(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    if not facts.upc:
        return evidence(rule, "upc", Outcome.UNKNOWN, "UPC not provided", None)
    key = gtin_key(facts.upc)
    if not key.valid or key.gtin14 is None:
        return evidence(rule, "upc", Outcome.UNKNOWN, "UPC is not a valid GTIN (length or check digit)", facts.upc)
    if key.gtin14 in set(rule.value.get("gtin14", [])):
        return evidence(rule, "upc", Outcome.TRUE, "UPC matches a listed code", facts.upc)
    if rule.review_status not in DECISIVE_REVIEW_STATUSES:
        return evidence(rule, "upc", Outcome.UNKNOWN, UNREVIEWED_REASON, facts.upc)
    return evidence(rule, "upc", Outcome.FALSE, "UPC is not among the listed codes", facts.upc)


def evaluate_serial(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    serial = normalize_serial(facts.serial)
    masked = mask_serial(serial)
    if serial is None:
        return evidence(rule, "serial", Outcome.UNKNOWN, "Serial number not provided", None)
    case_sensitive = bool(rule.value.get("case_sensitive", False))
    compare = serial if case_sensitive else serial.upper()
    if rule.kind == RuleKind.SERIAL_EXACT:
        listed = {s if case_sensitive else s.upper() for s in rule.value.get("serials", [])}
        hit = compare in listed
        return evidence(
            rule,
            "serial",
            Outcome.TRUE if hit else Outcome.FALSE,
            "Serial is listed" if hit else "Serial is not in the listed values",
            masked,
        )
    if rule.kind == RuleKind.SERIAL_PREFIX:
        prefixes = [p if case_sensitive else p.upper() for p in rule.value.get("prefixes", [])]
        hit = any(compare.startswith(prefix) for prefix in prefixes)
        return evidence(
            rule,
            "serial",
            Outcome.TRUE if hit else Outcome.FALSE,
            "Serial starts with a listed prefix" if hit else "Serial does not start with a listed prefix",
            masked,
        )
    prefix = str(rule.value.get("prefix", ""))
    prefix_cmp = prefix if case_sensitive else prefix.upper()
    width = rule.value.get("digits")
    start, end = int(rule.value["start"]), int(rule.value["end"])
    if not compare.startswith(prefix_cmp):
        return evidence(rule, "serial", Outcome.FALSE, "Serial prefix differs from the listed range", masked)
    remainder = compare[len(prefix_cmp) :]
    if not re.fullmatch(r"\d+", remainder) or (width is not None and len(remainder) != int(width)):
        return evidence(
            rule,
            "serial",
            Outcome.UNKNOWN,
            "Serial format differs from the listed range; cannot compare",
            masked,
        )
    number = int(remainder)
    inside = start <= number <= end
    return evidence(
        rule,
        "serial",
        Outcome.TRUE if inside else Outcome.FALSE,
        "Serial falls inside the inclusive range" if inside else "Serial falls outside the listed range",
        masked,
    )


def evaluate_sale_date(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    if facts.purchase_date is None:
        return evidence(rule, "purchase_date", Outcome.UNKNOWN, "Purchase date not provided", None)
    start, end = parse_rule_date(rule.value.get("start")), parse_rule_date(rule.value.get("end"))
    value = facts.purchase_date.isoformat()
    if (start and facts.purchase_date < start) or (end and facts.purchase_date > end):
        if rule.value.get("purchase_may_follow_sale_window") and end and facts.purchase_date > end:
            return evidence(
                rule,
                "purchase_date",
                Outcome.UNKNOWN,
                "Purchased after the sale window; may be a resale",
                value,
            )
        return evidence(rule, "purchase_date", Outcome.FALSE, "Purchase date is outside the sale window", value)
    return evidence(rule, "purchase_date", Outcome.TRUE, "Purchase date is inside the sale window", value)


def evaluate_manufacture_date(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    start = parse_rule_date(rule.value.get("start"))
    if facts.purchase_date is not None and start is not None and facts.purchase_date < start:
        return evidence(
            rule,
            "manufacture_date",
            Outcome.FALSE,
            "Purchased before the manufacture window began",
            facts.purchase_date.isoformat(),
        )
    return evidence(
        rule,
        "manufacture_date",
        Outcome.UNKNOWN,
        "Manufacture date must be checked on the product; a purchase date cannot prove it",
        facts.purchase_date.isoformat() if facts.purchase_date else None,
    )


def evaluate_region(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    if not facts.region:
        return evidence(rule, "region", Outcome.UNKNOWN, "Region not provided", None)
    regions = {r.upper() for r in rule.value.get("regions", [])}
    if facts.region.upper() in regions:
        return evidence(rule, "region", Outcome.TRUE, "Region matches the notice", facts.region)
    return evidence(rule, "region", Outcome.FALSE, "Region is outside the notice scope", facts.region)


def evaluate_external(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    field = str(rule.value.get("field", "external_verification"))
    return evidence(
        rule,
        f"{field}_verification" if field != "external_verification" else field,
        Outcome.UNKNOWN,
        "Manufacturer verification required",
        mask_serial(facts.serial) if field == "serial" else None,
    )


EVALUATORS: dict[RuleKind, Callable[[RuleSpec, UserFacts], EvidenceRow]] = {
    RuleKind.MODEL_IN: evaluate_model,
    RuleKind.BRAND_IN: evaluate_brand,
    RuleKind.GTIN_IN: evaluate_gtin,
    RuleKind.SERIAL_EXACT: evaluate_serial,
    RuleKind.SERIAL_PREFIX: evaluate_serial,
    RuleKind.SERIAL_RANGE_NUMERIC: evaluate_serial,
    RuleKind.SALE_DATE_RANGE: evaluate_sale_date,
    RuleKind.MANUFACTURE_DATE_RANGE: evaluate_manufacture_date,
    RuleKind.REGION_IN: evaluate_region,
    RuleKind.EXTERNAL_CHECK_REQUIRED: evaluate_external,
}


def evaluate_rule(rule: RuleSpec, facts: UserFacts) -> EvidenceRow:
    row = EVALUATORS[rule.kind](rule, facts)
    if row.outcome != Outcome.UNKNOWN and rule.review_status not in DECISIVE_REVIEW_STATUSES:
        return EvidenceRow(
            field=row.field,
            outcome=Outcome.UNKNOWN,
            reason=f"{row.reason}. {UNREVIEWED_REASON}",
            user_value=row.user_value,
            source_criterion=row.source_criterion,
            rule_id=row.rule_id,
            group_id=row.group_id,
            review_status=row.review_status,
            source_excerpt=row.source_excerpt,
            action_url=row.action_url,
        )
    return row
