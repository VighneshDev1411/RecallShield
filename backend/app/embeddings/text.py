import re
from collections.abc import Iterable

from app.ingestion.normalize import clean_text

BOILERPLATE_MARKERS = (
    "do not throw",
    "household hazardous waste",
    "hhw",
    "municipal",
    "used battery recycling",
    "curbside",
    "contact it ahead of time",
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
NOTICE_DESCRIPTION_CHAR_LIMIT = 1500


def relevant_notice_description(description: str) -> str:
    sentences = SENTENCE_SPLIT.split(clean_text(description))
    kept = [s for s in sentences if not any(marker in s.casefold() for marker in BOILERPLATE_MARKERS)]
    text = " ".join(kept)
    if len(text) > NOTICE_DESCRIPTION_CHAR_LIMIT:
        text = text[:NOTICE_DESCRIPTION_CHAR_LIMIT].rsplit(" ", 1)[0]
    return text


def build_product_text(
    *,
    name: str,
    brand: str | None,
    model_aliases: Iterable[str],
    category: str | None,
    product_description: str,
    notice_title: str,
    notice_description: str,
) -> str:
    parts: list[str] = [clean_text(name)]
    if brand:
        parts.append(f"Brand: {clean_text(brand)}")
    aliases = sorted({clean_text(alias) for alias in model_aliases if clean_text(alias)})
    if aliases:
        parts.append("Models: " + ", ".join(aliases[:40]))
    if category:
        parts.append(f"Category: {clean_text(category)}")
    if product_description:
        parts.append(clean_text(product_description))
    if notice_title and clean_text(notice_title) != parts[0]:
        parts.append(clean_text(notice_title))
    notice = relevant_notice_description(notice_description)
    if notice:
        parts.append(notice)
    return ". ".join(part.rstrip(".") for part in parts if part)


def build_inventory_text(
    *, name: str, brand: str | None, model: str | None, category: str | None, description: str
) -> str:
    parts = [clean_text(name)]
    if brand:
        parts.append(f"Brand: {clean_text(brand)}")
    if model:
        parts.append(f"Models: {clean_text(model)}")
    if category:
        parts.append(f"Category: {clean_text(category)}")
    if description:
        parts.append(clean_text(description))
    return ". ".join(part.rstrip(".") for part in parts if part)
