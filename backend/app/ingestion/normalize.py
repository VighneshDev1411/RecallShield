import re
import unicodedata
from dataclasses import dataclass

WHITESPACE_RUN = re.compile(r"\s+")
MODEL_SEPARATORS = re.compile(r"[\s\-_./·–—]+")
BRAND_PUNCTUATION = re.compile(r"[^\w\s&+]")
GTIN_LENGTHS = {8: "GTIN-8", 12: "UPC-A", 13: "EAN-13", 14: "GTIN-14"}


def clean_text(value: str | None) -> str:
    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(value))
    normalized = normalized.replace(" ", " ").replace("​", "")
    return WHITESPACE_RUN.sub(" ", normalized).strip()


def clean_multiline(value: str | None) -> str:
    if value is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(value)).replace(" ", " ")
    lines = [WHITESPACE_RUN.sub(" ", line).strip() for line in normalized.splitlines()]
    return "\n".join(line for line in lines if line)


def normalize_model_strict(raw: str) -> str:
    return clean_text(raw).upper()


def normalize_model_relaxed(raw: str) -> str:
    return MODEL_SEPARATORS.sub("", normalize_model_strict(raw))


@dataclass(frozen=True, slots=True)
class ModelKey:
    raw: str
    strict: str
    relaxed: str


def model_key(raw: str) -> ModelKey | None:
    strict = normalize_model_strict(raw)
    relaxed = normalize_model_relaxed(raw)
    if not strict or not relaxed:
        return None
    return ModelKey(raw=raw, strict=strict, relaxed=relaxed)


def gtin_check_digit_valid(digits: str) -> bool:
    if not digits.isdigit() or len(digits) not in GTIN_LENGTHS:
        return False
    body, check = digits[:-1], int(digits[-1])
    total = 0
    for position, char in enumerate(reversed(body)):
        weight = 3 if position % 2 == 0 else 1
        total += int(char) * weight
    return (10 - total % 10) % 10 == check


@dataclass(frozen=True, slots=True)
class GtinKey:
    raw: str
    digits: str
    valid: bool
    gtin14: str | None
    format_name: str | None


def gtin_key(raw: str) -> GtinKey:
    digits = re.sub(r"[\s\-]", "", clean_text(raw))
    if not digits.isdigit():
        return GtinKey(raw=raw, digits=digits, valid=False, gtin14=None, format_name=None)
    format_name = GTIN_LENGTHS.get(len(digits))
    valid = format_name is not None and gtin_check_digit_valid(digits)
    return GtinKey(
        raw=raw,
        digits=digits,
        valid=valid,
        gtin14=digits.zfill(14) if valid else None,
        format_name=format_name,
    )


def normalize_brand(raw: str | None, aliases: dict[str, str] | None = None) -> str | None:
    text = clean_text(raw)
    if not text:
        return None
    folded = BRAND_PUNCTUATION.sub(" ", text.casefold())
    folded = WHITESPACE_RUN.sub(" ", folded).strip()
    if not folded:
        return None
    if aliases:
        return aliases.get(folded, folded)
    return folded


def normalize_serial(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = unicodedata.normalize("NFKC", raw).strip()
    return value or None


def mask_serial(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if len(value) <= 4:
        return "•" * len(value)
    return "•" * (len(value) - 4) + value[-4:]
