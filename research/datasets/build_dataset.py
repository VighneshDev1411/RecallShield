import argparse
import asyncio
import json
import random
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import yaml
from sqlalchemy import select

from app.config import get_settings
from app.db.models import Recall, RecallIdentifier, RecallImage, RecallProduct, RecallRule
from app.db.session import Database
from app.ingestion.normalize import clean_text, gtin_key, model_key
from app.ingestion.parser import QuarantineError, parse_cpsc_record
from app.ingestion.snapshot import SnapshotStore
from research.common import ROOT, atomic_write_json, atomic_write_text, file_hash, load_config, stable_hash

DATASET_DIR = ROOT / "research" / "datasets"
STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "with",
    "for",
    "in",
    "on",
    "to",
    "by",
    "is",
    "are",
    "was",
    "were",
    "this",
    "that",
    "recall",
    "recalled",
    "recalls",
    "involves",
    "model",
    "models",
    "number",
    "numbers",
    "sold",
}
APPEARANCE_HINTS = (
    "color",
    "colour",
    "black",
    "white",
    "blue",
    "red",
    "green",
    "pink",
    "gray",
    "grey",
    "yellow",
    "silver",
    "orange",
    "purple",
    "brown",
    "measure",
    "inches",
    "shaped",
    "printed",
    "plastic",
    "metal",
    "wood",
)
CORPORATE = re.compile(
    r"\b(inc|llc|ltd|limited|co|corp|corporation|company|of|dba|d/b/a|the|group|international|usa|us)\b"
)


@dataclass
class ProductRecord:
    product_id: str
    recall_id: str
    source_id: str
    name: str
    description: str
    category: str | None
    title: str
    notice_description: str
    family: str
    brand: str | None
    curated: bool
    models: list[tuple[str, str, str]] = field(default_factory=list)
    gtins: list[str] = field(default_factory=list)
    images: list[dict[str, Any]] = field(default_factory=list)


def family_key(details: dict[str, Any], source_id: str) -> str:
    manufacturers = details.get("manufacturers") or details.get("importers") or []
    if not manufacturers:
        return f"notice:{source_id}"
    name = manufacturers[0].split(",")[0].casefold()
    name = CORPORATE.sub(" ", re.sub(r"[^a-z0-9 ]", " ", name))
    tokens = [t for t in name.split() if len(t) > 1][:3]
    return "firm:" + "-".join(tokens) if tokens else f"notice:{source_id}"


def strip_identifiers(text: str, record: ProductRecord) -> str:
    result = text
    for raw, _, _ in record.models:
        result = re.sub(re.escape(raw), " ", result, flags=re.IGNORECASE)
    result = re.sub(r"\((?:[^)]*model[^)]*)\)", " ", result, flags=re.IGNORECASE)
    result = re.sub(r"\bmodel(?:\s+numbers?)?\b", " ", result, flags=re.IGNORECASE)
    return clean_text(result)


def vague_description(record: ProductRecord, rng: random.Random) -> str | None:
    sentences = re.split(r"(?<=[.!?])\s+", record.notice_description)
    candidates = [s for s in sentences[1:6] if any(h in s.casefold() for h in APPEARANCE_HINTS) and len(s.split()) >= 6]
    if not candidates:
        return None
    sentence = strip_identifiers(rng.choice(candidates), record)
    words = [w.strip(".,;:()\"'") for w in sentence.split()]
    words = [w for w in words if w and w.casefold() not in STOPWORDS and not any(ch.isdigit() for ch in w)]
    category = (record.category or "").casefold()
    head = [w.casefold() for w in record.name.split() if w.isalpha()][-2:]
    phrase = " ".join(words[:9] + head + ([category] if category and category not in head else [])).casefold()
    return phrase if len(phrase.split()) >= 4 else None


def misspell(text: str, rng: random.Random) -> str:
    words = text.split()
    editable = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha()]
    for index in rng.sample(editable, min(2, len(editable))):
        word = list(words[index])
        position = rng.randrange(1, len(word) - 1)
        operation = rng.choice(("swap", "drop", "double"))
        if operation == "swap":
            word[position], word[position + 1 if position + 1 < len(word) else position - 1] = (
                word[position + 1 if position + 1 < len(word) else position - 1],
                word[position],
            )
        elif operation == "drop":
            del word[position]
        else:
            word.insert(position, word[position])
        words[index] = "".join(word)
    return " ".join(words)


def name_without_ids(record: ProductRecord) -> str:
    return strip_identifiers(record.name, record).casefold()


async def load_products(database: Database, curated_ids: set[str]) -> list[ProductRecord]:
    async with database.session() as session:
        rows = (
            await session.execute(
                select(RecallProduct, Recall)
                .join(Recall, Recall.id == RecallProduct.recall_id)
                .where(RecallProduct.active.is_(True))
            )
        ).all()
        identifiers = (await session.execute(select(RecallIdentifier))).scalars().all()
        images = (
            (
                await session.execute(
                    select(RecallImage)
                    .where(RecallImage.active.is_(True), RecallImage.fetch_status == "fetched")
                    .order_by(RecallImage.position)
                )
            )
            .scalars()
            .all()
        )
    by_product: dict[str, ProductRecord] = {}
    by_recall: dict[str, ProductRecord] = {}
    for product, recall in rows:
        record = ProductRecord(
            product_id=str(product.id),
            recall_id=str(recall.id),
            source_id=recall.source_id,
            name=product.name,
            description=product.description,
            category=product.category,
            title=recall.title,
            notice_description=recall.description,
            family=family_key(recall.details, recall.source_id),
            brand=product.brand,
            curated=recall.source_id in curated_ids,
        )
        by_product[record.product_id] = record
        by_recall[record.recall_id] = record
    for identifier in identifiers:
        record = by_product.get(str(identifier.product_id))
        if record is None:
            continue
        if identifier.kind == "model":
            record.models.append((identifier.raw_value, identifier.normalized_value, identifier.provenance))
        elif identifier.kind == "gtin" and identifier.gtin14:
            record.gtins.append(identifier.raw_value)
    for image in images:
        record = by_recall.get(str(image.recall_id))
        if record is not None:
            record.images.append(
                {
                    "image_id": str(image.id),
                    "local_ref": image.local_ref,
                    "sha256": image.sha256,
                    "position": image.position,
                }
            )
    return sorted(by_product.values(), key=lambda r: r.source_id)


def assign_splits(families: list[str], seed: int, ratios: tuple[float, float, float]) -> dict[str, str]:
    ordered = sorted(set(families))
    random.Random(seed).shuffle(ordered)
    total = len(ordered)
    train_end = round(total * ratios[0])
    validation_end = train_end + round(total * ratios[1])
    split: dict[str, str] = {}
    for index, family in enumerate(ordered):
        split[family] = "train" if index < train_end else "validation" if index < validation_end else "test"
    return split


def model_index(products: list[ProductRecord]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    strict: dict[str, set[str]] = defaultdict(set)
    gtin: dict[str, set[str]] = defaultdict(set)
    for record in products:
        for _, normalized, _ in record.models:
            strict[normalized].add(record.product_id)
        for raw in record.gtins:
            key = gtin_key(raw)
            if key.gtin14:
                gtin[key.gtin14].add(record.product_id)
    return strict, gtin


def query_row(
    query_id: str,
    record: ProductRecord | None,
    split: str,
    query_class: str,
    modality: str,
    *,
    text: str = "",
    relevant: dict[str, int] | None = None,
    confirmed: dict[str, str] | None = None,
    photo: dict[str, Any] | None = None,
    exclude_image_ids: list[str] | None = None,
    hard_negatives: list[str] | None = None,
    label_origin: str,
    source: dict[str, Any],
    group: str | None = None,
) -> dict[str, Any]:
    return {
        "query_id": query_id,
        "product_group_id": group or (record.source_id if record else query_id),
        "family": record.family if record else None,
        "split": split,
        "query_class": query_class,
        "modality": modality,
        "query_text": text,
        "photo": photo,
        "exclude_image_ids": exclude_image_ids or [],
        "confirmed": confirmed or {},
        "relevant_product_ids": relevant or {},
        "hard_negative_ids": hard_negatives or [],
        "label_origin": label_origin,
        "review_status": "pending_manual_review",
        "source": source,
    }


def build_queries(
    products: list[ProductRecord], outside_records: list[dict[str, Any]], config: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    seed = int(config["seed"])
    rng = random.Random(seed)
    splits = assign_splits([p.family for p in products], seed, tuple(config["split_ratios"]))
    strict_models, gtin_products = model_index(products)
    curated = [p for p in products if p.curated]
    others = [p for p in products if not p.curated]
    rng.shuffle(others)
    with_models = [p for p in others if p.models][: config["groups_with_models"]]
    with_images = [p for p in others if len(p.images) >= 2 and p not in with_models][: config["groups_with_images"]]
    general = [p for p in others if p not in with_models and p not in with_images][: config["groups_general"]]
    selected = curated + with_models + with_images + general
    queries: list[dict[str, Any]] = []
    counter = 0

    def next_id(prefix: str) -> str:
        nonlocal counter
        counter += 1
        return f"{prefix}-{counter:04d}"

    for record in selected:
        split = splits[record.family]
        source = {"recall_source_id": record.source_id, "product_id": record.product_id, "title": record.title}
        relevant = {record.product_id: 2}
        description = vague_description(record, rng)
        if description:
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    split,
                    "vague_description",
                    "text",
                    text=description,
                    relevant=relevant,
                    label_origin="synthetic",
                    source=source,
                )
            )
        base_name = name_without_ids(record)
        if len(base_name.split()) >= 2 and rng.random() < config["misspelling_rate"]:
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    split,
                    "misspelling",
                    "text",
                    text=misspell(base_name, rng),
                    relevant=relevant,
                    label_origin="synthetic",
                    source=source,
                )
            )
        product_models = [m for m in record.models if m[2] in ("curated", "structured_source")] or record.models
        if product_models:
            raw, normalized, provenance = sorted(product_models)[0]
            relevant_ids = {pid: 2 for pid in strict_models.get(normalized, {record.product_id})}
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    split,
                    "exact_model",
                    "identifier",
                    confirmed={"model": raw},
                    relevant=relevant_ids,
                    label_origin="structured",
                    source={**source, "identifier_provenance": provenance},
                )
            )
            key = model_key(raw)
            if key and len(key.relaxed) >= 5:
                partial = raw[:-1]
                queries.append(
                    query_row(
                        next_id("q"),
                        record,
                        split,
                        "partial_model",
                        "identifier+text",
                        text=f"{partial} {base_name}",
                        relevant=relevant,
                        label_origin="structured",
                        source=source,
                    )
                )
        if record.gtins:
            code = sorted(record.gtins)[0]
            key = gtin_key(code)
            relevant_ids = {pid: 2 for pid in gtin_products.get(key.gtin14 or "", {record.product_id})}
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    split,
                    "upc",
                    "identifier",
                    confirmed={"upc": code},
                    relevant=relevant_ids,
                    label_origin="structured",
                    source=source,
                )
            )
        if len(record.images) >= 2:
            query_image = record.images[1]
            photo = {
                "local_ref": query_image["local_ref"],
                "sha256": query_image["sha256"],
                "image_id": query_image["image_id"],
                "kind": "alternate_official_image_same_notice",
            }
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    split,
                    "photo_only",
                    "image",
                    photo=photo,
                    exclude_image_ids=[query_image["image_id"]],
                    relevant=relevant,
                    label_origin="structured",
                    source=source,
                )
            )
            if description:
                queries.append(
                    query_row(
                        next_id("q"),
                        record,
                        split,
                        "photo_text",
                        "image+text",
                        text=description,
                        photo=photo,
                        exclude_image_ids=[query_image["image_id"]],
                        relevant=relevant,
                        label_origin="synthetic",
                        source=source,
                    )
                )
        if record.images:
            same = record.images[0]
            queries.append(
                query_row(
                    next_id("s"),
                    record,
                    split,
                    "same_image",
                    "image",
                    photo={
                        "local_ref": same["local_ref"],
                        "sha256": same["sha256"],
                        "image_id": same["image_id"],
                        "kind": "indexed_image_itself",
                    },
                    relevant=relevant,
                    label_origin="structured",
                    source=source,
                )
            )

    brand_groups: dict[str, list[ProductRecord]] = defaultdict(list)
    for record in curated:
        if record.brand:
            brand_groups[record.brand.casefold()].append(record)
    for brand, members in sorted(brand_groups.items()):
        if len(members) < 2:
            continue
        for record in members:
            models = [m for m in record.models if m[2] == "curated"]
            if not models:
                continue
            raw = sorted(models)[0][0]
            negatives = [m.product_id for m in members if m.product_id != record.product_id]
            queries.append(
                query_row(
                    next_id("q"),
                    record,
                    splits[record.family],
                    "confusing_variant",
                    "identifier+text",
                    text=f"{record.brand} {record.category or ''} power bank".strip(),
                    confirmed={"model": raw, "brand": record.brand or ""},
                    relevant={record.product_id: 2},
                    hard_negatives=negatives,
                    label_origin="structured",
                    source={"recall_source_id": record.source_id, "brand_group": brand},
                )
            )

    outside = [r for r in outside_records if r.get("Products")]
    rng.shuffle(outside)
    for raw_record in outside[: config["no_match_queries"]]:
        try:
            parsed = parse_cpsc_record(raw_record)
        except QuarantineError:
            continue
        name = clean_text(parsed.products[0].name).casefold()
        name = re.sub(r"\(.*?\)", " ", name)
        name = clean_text(re.sub(r"\b[a-z]*\d[\w-]*\b", " ", name))
        if len(name.split()) < 2:
            continue
        split = ["train", "validation", "test"][int(stable_hash(parsed.source_id)[:8], 16) % 5 % 3]
        queries.append(
            query_row(
                next_id("n"),
                None,
                split,
                "no_match",
                "text",
                text=name,
                relevant={},
                label_origin="structured",
                source={
                    "outside_corpus_recall_source_id": parsed.source_id,
                    "recall_date": str(parsed.recall_date),
                    "note": "Recall from outside the indexed date range; no labelled match in the frozen corpus",
                },
                group=f"outside:{parsed.source_id}",
            )
        )
    return queries, splits


def eligibility_cases(
    products: list[ProductRecord], rules: list[RecallRule], splits: dict[str, str]
) -> list[dict[str, Any]]:
    by_product: dict[str, list[RecallRule]] = defaultdict(list)
    for rule in rules:
        if rule.provenance == "curated" and rule.active:
            by_product[str(rule.product_id)].append(rule)
    cases: list[dict[str, Any]] = []
    for record in products:
        product_rules = by_product.get(record.product_id)
        if not product_rules:
            continue
        groups: dict[str, list[RecallRule]] = defaultdict(list)
        for rule in product_rules:
            groups[rule.group_id].append(rule)
        complete = all(rule.coverage_complete for rule in product_rules)
        group_id, group = sorted(groups.items())[0]
        facts: dict[str, Any] = {}
        decidable = True
        for rule in group:
            if not rule.required:
                continue
            value = rule.value_json
            if rule.kind == "model_in":
                facts["model"] = value["models"][0]
            elif rule.kind == "gtin_in" and value.get("gtin14"):
                facts["upc"] = value["gtin14"][0][-12:]
            elif rule.kind == "serial_range_numeric":
                width = int(value.get("digits") or len(str(value["end"])))
                facts["serial"] = f"{value.get('prefix', '')}{str(value['start']).zfill(width)}"
            elif rule.kind == "serial_prefix":
                facts["serial"] = f"{value['prefixes'][0]}000001"
            elif rule.kind == "region_in":
                facts["region"] = value["regions"][0]
            elif rule.kind == "sale_date_range":
                facts["purchase_date"] = value.get("start") or value.get("end")
            else:
                decidable = False
            if rule.kind == "gtin_in" and not value.get("gtin14"):
                decidable = False
        split = splits[record.family]
        base = {
            "product_id": record.product_id,
            "recall_source_id": record.source_id,
            "split": split,
            "label_origin": "derived_from_curated_rules",
            "review_status": "pending_manual_review",
        }
        expected_full = "CRITERIA_MATCHED" if decidable and complete else "NEEDS_VERIFICATION"
        cases.append(
            {
                **base,
                "case_id": f"e-{record.source_id}-satisfies-{group_id}",
                "facts": facts,
                "expected_status": expected_full,
                "rationale": "All required criteria of one group supplied"
                if expected_full == "CRITERIA_MATCHED"
                else "Group contains an external, manufacture-date or undecidable criterion, or coverage is incomplete",
            }
        )
        cases.append(
            {
                **base,
                "case_id": f"e-{record.source_id}-no-facts",
                "facts": {},
                "expected_status": "NEEDS_VERIFICATION",
                "rationale": "No identifying facts supplied; plausible candidate only",
            }
        )
        all_groups_have_model = all(any(r.kind == "model_in" and r.required for r in g) for g in groups.values())
        if all_groups_have_model:
            cases.append(
                {
                    **base,
                    "case_id": f"e-{record.source_id}-wrong-model",
                    "facts": {"model": "ZZ99999"},
                    "expected_status": "IDENTIFIER_CONFLICT" if complete else "NEEDS_VERIFICATION",
                    "rationale": "Confirmed model is not listed in any group"
                    + ("" if complete else "; coverage incomplete"),
                }
            )
            if "model" in facts:
                near = facts["model"][:-1] + "-" + facts["model"][-1:] if len(facts["model"]) > 2 else facts["model"]
                cases.append(
                    {
                        **base,
                        "case_id": f"e-{record.source_id}-separator-variant",
                        "facts": {**facts, "model": near},
                        "expected_status": "NEEDS_VERIFICATION",
                        "rationale": "Model differs only by a separator; must not be treated as exact",
                    }
                )
        serial_rule = next((r for r in group if r.kind == "serial_range_numeric"), None)
        if serial_rule is not None:
            value = serial_rule.value_json
            width = int(value.get("digits") or len(str(value["end"])))
            outside_serial = f"{value.get('prefix', '')}{str(int(value['end']) + 1).zfill(width)}"
            single_group = len(groups) == 1
            cases.append(
                {
                    **base,
                    "case_id": f"e-{record.source_id}-serial-just-outside",
                    "facts": {**facts, "serial": outside_serial},
                    "expected_status": "IDENTIFIER_CONFLICT" if complete and single_group else "NEEDS_VERIFICATION",
                    "rationale": "Serial one past the inclusive range end",
                }
            )
            facts_missing_serial = {k: v for k, v in facts.items() if k != "serial"}
            cases.append(
                {
                    **base,
                    "case_id": f"e-{record.source_id}-missing-serial",
                    "facts": facts_missing_serial,
                    "expected_status": "NEEDS_VERIFICATION",
                    "rationale": "Serial required but not supplied",
                }
            )
    return cases


async def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="research/configs/dataset.yaml")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    settings = get_settings()
    database = Database(settings)
    store = SnapshotStore(settings)
    curated_ids = set()
    rules_path = settings.curated_dir / "rules.yaml"
    if rules_path.exists():
        curated_ids = {str(n["source_id"]) for n in (yaml.safe_load(rules_path.read_text()) or {}).get("notices", [])}
    products = await load_products(database, curated_ids)
    outside = store.load(config["outside_snapshot_id"])
    outside_records = [item.record for item in outside.records]
    queries, splits = build_queries(products, outside_records, config)
    async with database.session() as session:
        rules = list((await session.execute(select(RecallRule))).scalars())
    cases = eligibility_cases(products, rules, splits)
    await database.dispose()
    out_dir = DATASET_DIR
    queries_path = out_dir / f"{config['name']}.jsonl"
    cases_path = out_dir / f"{config['name']}_eligibility.jsonl"
    atomic_write_text(queries_path, "".join(json.dumps(q, sort_keys=True) + "\n" for q in queries))
    atomic_write_text(cases_path, "".join(json.dumps(c, sort_keys=True) + "\n" for c in cases))
    counts: dict[str, Any] = defaultdict(lambda: defaultdict(int))
    for query in queries:
        counts["by_class"][query["query_class"]] += 1
        counts["by_split"][query["split"]] += 1
        counts["by_modality"][query["modality"]] += 1
        counts["by_label_origin"][query["label_origin"]] += 1
    groups = {q["product_group_id"] for q in queries if q["query_class"] != "no_match"}
    manifest = {
        "name": config["name"],
        "corpus_snapshot_id": config["corpus_snapshot_id"],
        "corpus_snapshot_hash": store.load(config["corpus_snapshot_id"]).manifest["snapshot_hash"],
        "outside_snapshot_id": config["outside_snapshot_id"],
        "seed": config["seed"],
        "split_ratios": config["split_ratios"],
        "split_unit": "manufacturer family (first listed manufacturer or importer, normalised)",
        "queries": len(queries),
        "recall_groups_with_positive_queries": len(groups),
        "families": len(set(splits)),
        "eligibility_cases": len(cases),
        "counts": {k: dict(v) for k, v in counts.items()},
        "queries_sha256": file_hash(queries_path),
        "eligibility_sha256": file_hash(cases_path),
        "dataset_hash": stable_hash([file_hash(queries_path), file_hash(cases_path)]),
        "limitations": [
            "Text queries are generated from notice text (synthetic) and are easier than real user queries.",
            "Photo queries use a different official image of the same notice, not an independently captured photo.",
            "Identifier queries use identifiers extracted from notice text; most extractions are unreviewed.",
            "Labels and eligibility expectations were generated programmatically and are pending manual review.",
            "No-match queries are recalls outside the indexed date range; similar products may still exist.",
        ],
    }
    atomic_write_json(out_dir / f"{config['name']}_manifest.json", manifest)
    print(
        json.dumps(
            {
                k: manifest[k]
                for k in (
                    "queries",
                    "recall_groups_with_positive_queries",
                    "eligibility_cases",
                    "counts",
                    "dataset_hash",
                )
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
