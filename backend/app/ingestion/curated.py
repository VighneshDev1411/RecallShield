from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from app.ingestion.normalize import clean_text, gtin_key, model_key, normalize_brand
from app.models.domain import RuleKind

if TYPE_CHECKING:
    from app.ingestion.parser import ParsedRecall

SUPPORTED_KINDS = frozenset(kind.value for kind in RuleKind)


class CuratedFixtureError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CuratedIdentifier:
    kind: str
    raw_value: str
    normalized_value: str
    relaxed_value: str
    gtin14: str | None
    evidence: str


@dataclass(frozen=True, slots=True)
class CuratedRule:
    kind: str
    operator: str
    value: dict[str, Any]
    required: bool
    excerpt: str


@dataclass(frozen=True, slots=True)
class CuratedGroup:
    group_id: str
    rules: tuple[CuratedRule, ...]


@dataclass(frozen=True, slots=True)
class CuratedProduct:
    match_index: int | None
    match_name_contains: str | None
    coverage_complete: bool
    identifiers: tuple[CuratedIdentifier, ...]
    groups: tuple[CuratedGroup, ...]


@dataclass(frozen=True, slots=True)
class CuratedNotice:
    source_id: str
    recall_number: str | None
    brand: str | None
    brand_excerpt: str | None
    products: tuple[CuratedProduct, ...]
    content_hash: str
    review_note: str

    def product_for(self, index: int, name: str) -> CuratedProduct | None:
        for product in self.products:
            if product.match_index is not None and product.match_index == index:
                return product
            if product.match_name_contains and product.match_name_contains.casefold() in name.casefold():
                return product
        return None

    def validate_against(self, record: ParsedRecall) -> None:
        haystack = searchable_source_text(record.normalized)
        excerpts: list[str] = []
        if self.brand_excerpt:
            excerpts.append(self.brand_excerpt)
        for product in self.products:
            excerpts.extend(identifier.evidence for identifier in product.identifiers)
            excerpts.extend(rule.excerpt for group in product.groups for rule in group.rules)
        missing = [excerpt for excerpt in excerpts if clean_text(excerpt).casefold() not in haystack]
        if missing:
            raise CuratedFixtureError(
                f"Curated excerpts for {self.source_id} are not present in the source record: {missing[:3]}"
            )
        if self.recall_number and record.recall_number and self.recall_number != record.recall_number:
            raise CuratedFixtureError(f"Curated recall number mismatch for {self.source_id}")


def searchable_source_text(normalized: dict[str, Any]) -> str:
    pieces: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            pieces.append(value)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)

    walk(normalized)
    return clean_text(" \n ".join(pieces)).casefold()


def parse_identifier(raw: dict[str, Any]) -> CuratedIdentifier:
    kind = raw["kind"]
    value = str(raw["value"])
    evidence = str(raw["evidence"])
    if kind == "model":
        key = model_key(value)
        if key is None:
            raise CuratedFixtureError(f"Invalid curated model {value!r}")
        return CuratedIdentifier("model", value, key.strict, key.relaxed, None, evidence)
    if kind == "gtin":
        gtin = gtin_key(value)
        return CuratedIdentifier("gtin", value, gtin.digits, gtin.digits, gtin.gtin14, evidence)
    raise CuratedFixtureError(f"Unsupported curated identifier kind {kind!r}")


def parse_rule(raw: dict[str, Any]) -> CuratedRule:
    kind = raw["kind"]
    if kind not in SUPPORTED_KINDS:
        raise CuratedFixtureError(f"Unsupported rule kind {kind!r}")
    value = dict(raw.get("value") or {})
    if kind == RuleKind.MODEL_IN.value:
        models = [model_key(str(m)) for m in value.get("models", [])]
        if not models or any(m is None for m in models):
            raise CuratedFixtureError("model_in requires valid models")
        value["models"] = sorted({m.strict for m in models if m})
    if kind == RuleKind.GTIN_IN.value:
        keys = [gtin_key(str(code)) for code in value.get("codes", [])]
        value["gtin14"] = sorted({k.gtin14 for k in keys if k.gtin14})
        value["digits"] = sorted({k.digits for k in keys})
    if kind == RuleKind.BRAND_IN.value:
        value["brands"] = sorted({b for b in (normalize_brand(str(x)) for x in value.get("brands", [])) if b})
    return CuratedRule(
        kind=kind,
        operator=str(raw.get("operator", "in")),
        value=value,
        required=bool(raw.get("required", True)),
        excerpt=str(raw["excerpt"]),
    )


class CuratedCatalog:
    def __init__(self, notices: dict[str, CuratedNotice], brand_aliases: dict[str, str]) -> None:
        self._notices = notices
        self._brand_aliases = brand_aliases

    @classmethod
    def empty(cls) -> CuratedCatalog:
        return cls({}, {})

    @classmethod
    def load(cls, directory: Path) -> CuratedCatalog:
        rules_path = directory / "rules.yaml"
        aliases_path = directory / "brand_aliases.yaml"
        brand_aliases: dict[str, str] = {}
        if aliases_path.exists():
            raw_aliases = yaml.safe_load(aliases_path.read_text()) or {}
            for canonical, variants in (raw_aliases.get("brands") or {}).items():
                canonical_norm = normalize_brand(canonical)
                if canonical_norm is None:
                    continue
                for variant in [canonical, *variants]:
                    variant_norm = normalize_brand(variant)
                    if variant_norm:
                        brand_aliases[variant_norm] = canonical_norm
        notices: dict[str, CuratedNotice] = {}
        if rules_path.exists():
            payload = yaml.safe_load(rules_path.read_text()) or {}
            for raw_notice in payload.get("notices", []):
                notice = cls._parse_notice(raw_notice, payload.get("review_note", ""))
                if notice.source_id in notices:
                    raise CuratedFixtureError(f"Duplicate curated notice {notice.source_id}")
                notices[notice.source_id] = notice
        return cls(notices, brand_aliases)

    @staticmethod
    def _parse_notice(raw: dict[str, Any], review_note: str) -> CuratedNotice:
        products = []
        for raw_product in raw.get("products", []):
            groups = tuple(
                CuratedGroup(
                    group_id=str(raw_group["group_id"]),
                    rules=tuple(parse_rule(rule) for rule in raw_group.get("rules", [])),
                )
                for raw_group in raw_product.get("groups", [])
            )
            products.append(
                CuratedProduct(
                    match_index=raw_product.get("match_index"),
                    match_name_contains=raw_product.get("match_name_contains"),
                    coverage_complete=bool(raw_product.get("coverage_complete", False)),
                    identifiers=tuple(parse_identifier(i) for i in raw_product.get("identifiers", [])),
                    groups=groups,
                )
            )
        content_hash = hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()
        return CuratedNotice(
            source_id=str(raw["source_id"]),
            recall_number=str(raw["recall_number"]) if raw.get("recall_number") else None,
            brand=raw.get("brand"),
            brand_excerpt=raw.get("brand_excerpt"),
            products=tuple(products),
            content_hash=content_hash,
            review_note=review_note,
        )

    def for_source_id(self, source_id: str) -> CuratedNotice | None:
        return self._notices.get(source_id)

    def source_ids(self) -> list[str]:
        return sorted(self._notices)

    def brand_norm(self, brand: str | None) -> str | None:
        return normalize_brand(brand, self._brand_aliases)

    @property
    def brand_aliases(self) -> dict[str, str]:
        return dict(self._brand_aliases)


def apply_curated_brand(notice: CuratedNotice | None, product: CuratedProduct | None) -> tuple[str | None, str | None]:
    if notice is None or not notice.brand:
        return None, None
    return notice.brand, "curated"
