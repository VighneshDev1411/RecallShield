import re
from dataclasses import dataclass

from app.ingestion.normalize import clean_text, gtin_key, model_key

TOKEN = r"[\"“”']?(?=[A-Za-z0-9\-./]*\d)[A-Za-z0-9][A-Za-z0-9\-./]{0,28}[A-Za-z0-9][\"“”']?"
SEPARATOR = r"\s*(?:,|;|/|\band\b|\bor\b|&|\bthrough\b|\bto\b)\s*(?:and\s+|or\s+)?"
MODEL_CONTEXT = re.compile(
    r"\b(?P<label>model|item|sku|style|part|catalog|product|article|reference)"
    r"(?:\s*(?:numbers?|nos?\.?|#|codes?|names?\s+and\s+numbers?|names?))?"
    r"s?\s*(?:\((?:[^)]{0,40})\)\s*)?(?:is|are|include|includes|including|:|-)?\s*"
    rf"(?P<tokens>{TOKEN}(?:{SEPARATOR}{TOKEN}){{0,60}})",
    re.IGNORECASE,
)
UPC_CONTEXT = re.compile(
    r"\b(?:UPC|EAN|GTIN|barcode)(?:\s*(?:codes?|numbers?|nos?\.?|#))?s?\s*(?:is|are|:)?\s*"
    r"(?P<codes>\d[\d \-]{6,20}\d(?:\s*(?:,|;|\band\b|\bor\b)\s*\d[\d \-]{6,20}\d){0,80})",
    re.IGNORECASE,
)
SPLIT_TOKENS = re.compile(SEPARATOR, re.IGNORECASE)
SPLIT_CODES = re.compile(r"\s*(?:,|;|\band\b|\bor\b)\s*", re.IGNORECASE)
YEAR_LIKE = re.compile(r"^(?:19|20)\d{2}$")
DATE_LIKE = re.compile(r"^\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}$")
QUOTES = "\"“”'"


@dataclass(frozen=True, slots=True)
class ExtractedIdentifier:
    kind: str
    raw_value: str
    normalized_value: str
    relaxed_value: str
    gtin14: str | None
    evidence_text: str
    label: str


def evidence_window(text: str, start: int, end: int, radius: int = 90) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    prefix = "…" if left > 0 else ""
    suffix = "…" if right < len(text) else ""
    return f"{prefix}{text[left:right].strip()}{suffix}"


def plausible_model_token(token: str) -> bool:
    if len(token) < 2 or len(token) > 30:
        return False
    if not any(char.isdigit() for char in token):
        return False
    if YEAR_LIKE.match(token) or DATE_LIKE.match(token):
        return False
    if token.isdigit() and len(token) <= 2:
        return False
    return not token.endswith(("-", ".", "/"))


def extract_model_identifiers(text: str) -> list[ExtractedIdentifier]:
    cleaned = clean_text(text)
    found: dict[str, ExtractedIdentifier] = {}
    for match in MODEL_CONTEXT.finditer(cleaned):
        label = match.group("label").lower()
        for piece in SPLIT_TOKENS.split(match.group("tokens")):
            token = piece.strip().strip(QUOTES).rstrip(".,;:")
            if not plausible_model_token(token):
                continue
            key = model_key(token)
            if key is None or key.strict in found:
                continue
            found[key.strict] = ExtractedIdentifier(
                kind="model",
                raw_value=token,
                normalized_value=key.strict,
                relaxed_value=key.relaxed,
                gtin14=None,
                evidence_text=evidence_window(cleaned, match.start(), match.end()),
                label=label,
            )
    return list(found.values())


def extract_gtin_identifiers(text: str) -> list[ExtractedIdentifier]:
    cleaned = clean_text(text)
    found: dict[str, ExtractedIdentifier] = {}
    for match in UPC_CONTEXT.finditer(cleaned):
        for piece in SPLIT_CODES.split(match.group("codes")):
            key = gtin_key(piece)
            if not key.digits.isdigit() or len(key.digits) < 8:
                continue
            if key.digits in found:
                continue
            found[key.digits] = ExtractedIdentifier(
                kind="gtin",
                raw_value=piece.strip(),
                normalized_value=key.digits,
                relaxed_value=key.digits,
                gtin14=key.gtin14,
                evidence_text=evidence_window(cleaned, match.start(), match.end()),
                label="upc",
            )
    return list(found.values())


def split_structured_models(model_field: str) -> list[str]:
    cleaned = clean_text(model_field)
    if not cleaned:
        return []
    parts = re.split(r"\s*(?:,|;|\n|\band\b)\s*", cleaned)
    return [part.strip().strip(QUOTES) for part in parts if part.strip().strip(QUOTES)]
