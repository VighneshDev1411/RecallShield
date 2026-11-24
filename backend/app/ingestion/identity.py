import hashlib
import uuid
from typing import Any

import orjson

RECALLSHIELD_NAMESPACE = uuid.UUID("6f1c2a4e-3d1b-5f7a-9c2e-8b4d0e6a1f37")


def recall_uuid(source: str, source_id: str | None, recall_number: str | None) -> uuid.UUID:
    if source_id:
        return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{source}:recall:{source_id}")
    if recall_number:
        return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{source}:recall-number:{recall_number}")
    raise ValueError("A recall requires a source ID or recall number")


def product_uuid(recall_id: uuid.UUID, stable_key: str) -> uuid.UUID:
    return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{recall_id}:product:{stable_key}")


def image_uuid(recall_id: uuid.UUID, source_url: str) -> uuid.UUID:
    return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{recall_id}:image:{source_url}")


def identifier_uuid(product_id: uuid.UUID, kind: str, normalized_value: str) -> uuid.UUID:
    return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{product_id}:identifier:{kind}:{normalized_value}")


def rule_uuid(product_id: uuid.UUID, group_id: str, kind: str, ordinal: int, origin: str) -> uuid.UUID:
    return uuid.uuid5(RECALLSHIELD_NAMESPACE, f"{product_id}:rule:{origin}:{group_id}:{kind}:{ordinal}")


def stable_json_bytes(payload: Any) -> bytes:
    return orjson.dumps(payload, option=orjson.OPT_SORT_KEYS | orjson.OPT_NON_STR_KEYS)


def stable_hash(payload: Any) -> str:
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def product_stable_key(name: str, model_text: str, product_type: str, category_id: str) -> str:
    basis = "\x1f".join(part.casefold() for part in (name, model_text, product_type, category_id))
    return hashlib.sha256(basis.encode()).hexdigest()[:24]


def disambiguate_keys(base_keys: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for key in base_keys:
        count = seen.get(key, 0)
        seen[key] = count + 1
        result.append(key if count == 0 else f"{key}-{count}")
    return result
