from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from app.embeddings.text import build_product_text
from app.ingestion.extraction import (
    ExtractedIdentifier,
    extract_gtin_identifiers,
    extract_model_identifiers,
    split_structured_models,
)
from app.ingestion.identity import disambiguate_keys, product_stable_key, stable_hash
from app.ingestion.normalize import clean_multiline, clean_text, gtin_key, model_key
from app.models.domain import IdentifierProvenance, IdentifierTrust, ImageAssociation

SOURCE = "cpsc"
NOTICE_HOSTS = frozenset({"cpsc.gov", "www.cpsc.gov", "saferproducts.gov", "www.saferproducts.gov"})
IMAGE_HOST_SUFFIXES = ("cpsc.gov", "saferproducts.gov")
ARRAY_FIELDS = (
    "Products",
    "Images",
    "Injuries",
    "Manufacturers",
    "Retailers",
    "Importers",
    "Distributors",
    "ManufacturerCountries",
    "ProductUPCs",
    "Hazards",
    "Remedies",
    "RemedyOptions",
    "Inconjunctions",
)


class QuarantineError(ValueError):
    pass


@dataclass(slots=True)
class ParsedIdentifier:
    kind: str
    raw_value: str
    normalized_value: str
    relaxed_value: str
    gtin14: str | None
    evidence_text: str
    provenance: IdentifierProvenance
    trust: IdentifierTrust
    association: str


@dataclass(slots=True)
class ParsedProduct:
    stable_key: str
    name: str
    description: str
    category: str | None
    category_id: str | None
    model_text: str
    units: str | None
    is_notice_fallback: bool
    identifiers: list[ParsedIdentifier] = field(default_factory=list)
    retrieval_text: str = ""


@dataclass(slots=True)
class ParsedImage:
    source_url: str
    caption: str
    position: int
    association: ImageAssociation
    product_index: int | None


@dataclass(slots=True)
class ParsedRecall:
    source: str
    source_id: str
    recall_number: str | None
    title: str
    description: str
    source_url: str | None
    recall_date: date | None
    last_publish_date: date | None
    hazard_summary: str
    remedy_summary: str
    details: dict[str, Any]
    products: list[ParsedProduct]
    images: list[ParsedImage]
    source_hash: str
    normalized: dict[str, Any]
    warnings: list[str]


def parse_iso_date(value: Any) -> date | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


def safe_notice_url(value: Any) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    parts = urlsplit(text)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in NOTICE_HOSTS:
        return None
    return text


def safe_image_url(value: Any) -> str | None:
    text = clean_text(value)
    if not text:
        return None
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(host == s or host.endswith("." + s) for s in IMAGE_HOST_SUFFIXES):
        return None
    return text


def normalize_array(record: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = record.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise QuarantineError(f"Field {key} must be an array or null")
    return [item for item in value if isinstance(item, dict)]


def names(items: list[dict[str, Any]], key: str = "Name") -> list[str]:
    return [clean_multiline(item.get(key)) for item in items if clean_multiline(item.get(key))]


def normalized_record(record: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in sorted(record.items()):
        if isinstance(value, str):
            result[key] = clean_multiline(value)
        elif isinstance(value, list):
            result[key] = [
                {k: clean_multiline(v) if isinstance(v, str) else v for k, v in sorted(item.items())}
                if isinstance(item, dict)
                else item
                for item in value
            ]
        else:
            result[key] = value
    return result


def identifier_from_extraction(
    extracted: ExtractedIdentifier, association: str, trust: IdentifierTrust
) -> ParsedIdentifier:
    return ParsedIdentifier(
        kind=extracted.kind,
        raw_value=extracted.raw_value,
        normalized_value=extracted.normalized_value,
        relaxed_value=extracted.relaxed_value,
        gtin14=extracted.gtin14,
        evidence_text=extracted.evidence_text,
        provenance=IdentifierProvenance.PROSE_EXTRACTION,
        trust=trust,
        association=association,
    )


def merge_identifiers(identifiers: list[ParsedIdentifier]) -> list[ParsedIdentifier]:
    rank = {
        IdentifierProvenance.CURATED: 0,
        IdentifierProvenance.STRUCTURED_SOURCE: 1,
        IdentifierProvenance.PROSE_EXTRACTION: 2,
    }
    best: dict[tuple[str, str], ParsedIdentifier] = {}
    for identifier in identifiers:
        key = (identifier.kind, identifier.normalized_value)
        current = best.get(key)
        if current is None or rank[identifier.provenance] < rank[current.provenance]:
            best[key] = identifier
    return sorted(best.values(), key=lambda item: (item.kind, item.normalized_value))


def match_image_to_product(caption: str, products: list[ParsedProduct]) -> int | None:
    folded = caption.casefold()
    hits: set[int] = set()
    for index, product in enumerate(products):
        for identifier in product.identifiers:
            if identifier.kind == "model" and identifier.association == "product":
                token = identifier.raw_value.casefold()
                if len(token) >= 3 and token in folded:
                    hits.add(index)
    return hits.pop() if len(hits) == 1 else None


def parse_cpsc_record(record: dict[str, Any]) -> ParsedRecall:
    if not isinstance(record, dict):
        raise QuarantineError("Record is not an object")
    source_id = clean_text(str(record.get("RecallID") or ""))
    recall_number = clean_text(str(record.get("RecallNumber") or "")) or None
    if not source_id and not recall_number:
        raise QuarantineError("Missing RecallID and RecallNumber")
    title = clean_text(record.get("Title"))
    if not title:
        raise QuarantineError("Missing Title")
    arrays = {key: normalize_array(record, key) for key in ARRAY_FIELDS}
    warnings: list[str] = []
    source_url = safe_notice_url(record.get("URL"))
    if record.get("URL") and source_url is None:
        warnings.append("notice_url_rejected")
    if not record.get("URL"):
        warnings.append("notice_url_missing")
    description = clean_text(record.get("Description"))
    single_product = len(arrays["Products"]) <= 1

    notice_models = extract_model_identifiers(description)
    notice_gtins = extract_gtin_identifiers(description)
    structured_gtins: list[ParsedIdentifier] = []
    for upc in arrays["ProductUPCs"]:
        raw = clean_text(upc.get("UPC"))
        if not raw:
            continue
        key = gtin_key(raw)
        structured_gtins.append(
            ParsedIdentifier(
                kind="gtin",
                raw_value=raw,
                normalized_value=key.digits,
                relaxed_value=key.digits,
                gtin14=key.gtin14,
                evidence_text=f"ProductUPCs: {raw}",
                provenance=IdentifierProvenance.STRUCTURED_SOURCE,
                trust=IdentifierTrust.STRUCTURED if single_product else IdentifierTrust.AMBIGUOUS,
                association="product" if single_product else "notice",
            )
        )

    source_products = arrays["Products"] or [{}]
    products: list[ParsedProduct] = []
    base_keys: list[str] = []
    for raw_product in source_products:
        is_fallback = not arrays["Products"]
        name = clean_text(raw_product.get("Name")) or title
        product_description = clean_text(raw_product.get("Description"))
        model_text = clean_text(raw_product.get("Model"))
        product_type = clean_text(raw_product.get("Type"))
        category_id = clean_text(raw_product.get("CategoryID"))
        base_keys.append(product_stable_key(name, model_text, product_type, category_id))
        identifiers: list[ParsedIdentifier] = []
        for raw_model in split_structured_models(model_text):
            structured_key = model_key(raw_model)
            if structured_key is None:
                continue
            identifiers.append(
                ParsedIdentifier(
                    kind="model",
                    raw_value=raw_model,
                    normalized_value=structured_key.strict,
                    relaxed_value=structured_key.relaxed,
                    gtin14=None,
                    evidence_text=f"Products.Model: {model_text}",
                    provenance=IdentifierProvenance.STRUCTURED_SOURCE,
                    trust=IdentifierTrust.STRUCTURED,
                    association="product",
                )
            )
        for extracted in extract_model_identifiers(f"{name}. {product_description}"):
            identifiers.append(identifier_from_extraction(extracted, "product", IdentifierTrust.UNREVIEWED))
        notice_association = "product" if single_product else "notice"
        notice_trust = IdentifierTrust.UNREVIEWED if single_product else IdentifierTrust.AMBIGUOUS
        for extracted in notice_models:
            identifiers.append(identifier_from_extraction(extracted, notice_association, notice_trust))
        for extracted in notice_gtins:
            identifiers.append(identifier_from_extraction(extracted, notice_association, notice_trust))
        identifiers.extend(structured_gtins)
        products.append(
            ParsedProduct(
                stable_key="",
                name=name,
                description=product_description,
                category=product_type or None,
                category_id=category_id or None,
                model_text=model_text,
                units=clean_text(raw_product.get("NumberOfUnits")) or None,
                is_notice_fallback=is_fallback,
                identifiers=merge_identifiers(identifiers),
            )
        )
        if is_fallback:
            warnings.append("products_missing_notice_fallback")

    for product, stable_key in zip(products, disambiguate_keys(base_keys), strict=True):
        product.stable_key = stable_key
        product.retrieval_text = build_product_text(
            name=product.name,
            brand=None,
            model_aliases=[
                i.raw_value for i in product.identifiers if i.kind == "model" and i.association == "product"
            ],
            category=product.category,
            product_description=product.description,
            notice_title=title,
            notice_description=description,
        )

    images: list[ParsedImage] = []
    seen_urls: set[str] = set()
    for position, raw_image in enumerate(arrays["Images"]):
        url = safe_image_url(raw_image.get("URL"))
        if url is None:
            if raw_image.get("URL"):
                warnings.append("image_url_rejected")
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        caption = clean_text(raw_image.get("Caption"))
        product_index = match_image_to_product(caption, products) if len(products) > 1 else 0
        if len(products) > 1 and product_index is not None:
            association = ImageAssociation.PRODUCT_EXACT
        elif len(products) == 1:
            association = (
                ImageAssociation.PRODUCT_EXACT
                if match_image_to_product(caption, products) == 0
                else ImageAssociation.NOTICE_SHARED
            )
        else:
            association = ImageAssociation.NOTICE_SHARED
        images.append(
            ParsedImage(
                source_url=url,
                caption=caption,
                position=position,
                association=association,
                product_index=product_index,
            )
        )

    normalized = normalized_record(record)
    details: dict[str, Any] = {
        "consumer_contact": clean_multiline(record.get("ConsumerContact")),
        "hazards": names(arrays["Hazards"]),
        "remedies": names(arrays["Remedies"]),
        "remedy_options": names(arrays["RemedyOptions"], "Option"),
        "injuries": names(arrays["Injuries"]),
        "manufacturers": names(arrays["Manufacturers"]),
        "importers": names(arrays["Importers"]),
        "distributors": names(arrays["Distributors"]),
        "retailers": names(arrays["Retailers"]),
        "manufacturer_countries": names(arrays["ManufacturerCountries"], "Country"),
        "sold_at_label": clean_text(record.get("SoldAtLabel")) or None,
        "warnings": sorted(set(warnings)),
    }
    return ParsedRecall(
        source=SOURCE,
        source_id=source_id,
        recall_number=recall_number,
        title=title,
        description=description,
        source_url=source_url,
        recall_date=parse_iso_date(record.get("RecallDate")),
        last_publish_date=parse_iso_date(record.get("LastPublishDate")),
        hazard_summary=" ".join(details["hazards"])[:2000],
        remedy_summary=" ".join(details["remedies"])[:2000],
        details=details,
        products=products,
        images=images,
        source_hash=stable_hash(normalized),
        normalized=normalized,
        warnings=sorted(set(warnings)),
    )
