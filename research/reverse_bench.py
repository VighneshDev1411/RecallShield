import argparse
import asyncio
import json
import random
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import select

from app.config import DENSE_DIMENSION, get_settings
from app.container import build_container
from app.db.models import Recall, RecallProduct
from app.embeddings.encoders import SparseVector
from app.embeddings.text import build_inventory_text
from app.indexing.collections import DENSE, RECALL_PRODUCTS, SPARSE
from app.ingestion.normalize import gtin_key, model_key
from app.inventory.store import alert_eligible
from app.models.domain import CandidateStrength, UserFacts
from app.retrieval.fusion import ChannelHit, weighted_rrf
from app.retrieval.hydrate import HydratedProduct, hydrate_products
from app.retrieval.planner import Strategy
from app.retrieval.service import SearchQuery
from app.verification.evaluate import verify
from research.common import RunDirectory, load_config, stable_hash
from research.evaluate import load_dataset
from research.metrics import latency_summary
from research.report import render_generic

REVERSE_WEIGHTS = {"dense": 0.6, "sparse": 0.4}


@dataclass
class SyntheticItem:
    item_id: str
    user_id: str
    name: str
    description: str
    brand: str | None
    model: str | None
    opt_in: bool
    role: str
    target_product_id: str | None

    @property
    def model_strict(self) -> str | None:
        key = model_key(self.model) if self.model else None
        return key.strict if key else None

    @property
    def model_relaxed(self) -> str | None:
        key = model_key(self.model) if self.model else None
        return key.relaxed if key else None


def paraphrase(name: str, rng: random.Random, drop_brand: bool) -> str:
    words = [w for w in name.replace("(", " ").replace(")", " ").split() if not any(ch.isdigit() for ch in w)]
    if drop_brand and len(words) > 2:
        words = words[1:]
    rng.shuffle(words[: max(1, len(words) // 3)])
    return " ".join(words).casefold() or name.casefold()


def separator_variant(model: str) -> str:
    return f"{model[:-1]}-{model[-1]}" if len(model) > 2 and "-" not in model else model.replace("-", "")


def altered_model(model: str) -> str:
    last = model[-1]
    replacement = str((int(last) + 1) % 10) if last.isdigit() else ("X" if last != "X" else "Y")
    return model[:-1] + replacement


def build_inventory(
    size: int, targets: list[HydratedProduct], distractor_pool: list[HydratedProduct], config: dict[str, Any], seed: int
) -> list[SyntheticItem]:
    rng = random.Random(seed + size)
    items: list[SyntheticItem] = []
    users = [str(uuid.UUID(int=rng.getrandbits(128))) for _ in range(max(1, size // 5))]
    target_models = {m.normalized_value for t in targets for m in t.identifiers if m.kind == "model"}

    def new_id() -> str:
        return str(uuid.UUID(int=rng.getrandbits(128)))

    for index, target in enumerate(targets):
        models_for_target = sorted(
            {i.raw_value for i in target.identifiers if i.kind == "model" and i.association == "product"}
        )
        brand = target.product.brand or (target.product.name.split()[0] if target.product.name.split() else None)
        affected = (
            config["saturation_affected"]
            if index == 0 and config.get("saturation_affected")
            else rng.randint(1, config["max_affected_per_notice"])
        )
        variants = ["exact_model", "no_model", "separator_model"]
        for copy in range(affected):
            variant = variants[copy % len(variants)]
            if variant != "no_model" and not models_for_target:
                variant = "no_model"
            model = None
            if variant == "exact_model":
                model = rng.choice(models_for_target)
            elif variant == "separator_model":
                model = separator_variant(rng.choice(models_for_target))
            opt_in = rng.random() >= config["opt_out_rate"]
            items.append(
                SyntheticItem(
                    new_id(),
                    rng.choice(users),
                    paraphrase(target.product.name, rng, drop_brand=copy % 2 == 1),
                    "synthetic household item",
                    brand,
                    model,
                    opt_in,
                    f"affected_{variant}" if opt_in else f"affected_{variant}_opted_out",
                    str(target.product.id),
                )
            )
        if models_for_target:
            items.append(
                SyntheticItem(
                    new_id(),
                    rng.choice(users),
                    paraphrase(target.product.name, rng, False),
                    "synthetic near-miss item",
                    brand,
                    altered_model(models_for_target[0]),
                    True,
                    "near_miss_other_model",
                    str(target.product.id),
                )
            )
    while len(items) < size:
        source = rng.choice(distractor_pool)
        models = [
            i.raw_value for i in source.identifiers if i.kind == "model" and i.normalized_value not in target_models
        ]
        model = rng.choice(models) if models and rng.random() < 0.5 else None
        items.append(
            SyntheticItem(
                new_id(),
                rng.choice(users),
                paraphrase(source.product.name, rng, rng.random() < 0.5),
                "synthetic household item",
                source.product.brand,
                model,
                rng.random() >= config["opt_out_rate"],
                "distractor",
                None,
            )
        )
    return items[: max(size, len(items))]


async def index_inventory(
    client: AsyncQdrantClient, runtime: Any, name: str, items: list[SyntheticItem]
) -> dict[str, Any]:
    if await client.collection_exists(name):
        await client.delete_collection(name)
    await client.create_collection(
        name,
        vectors_config={DENSE: models.VectorParams(size=DENSE_DIMENSION, distance=models.Distance.COSINE)},
        sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100),
        optimizers_config=models.OptimizersConfigDiff(indexing_threshold=1000),
    )
    await client.create_payload_index(name, "opt_in", models.PayloadSchemaType.BOOL, wait=True)
    started = time.perf_counter()
    for start in range(0, len(items), 256):
        batch = items[start : start + 256]
        texts = [
            build_inventory_text(name=i.name, brand=i.brand, model=i.model, category=None, description=i.description)
            for i in batch
        ]
        dense = await runtime.dense_documents(texts)
        sparse = await runtime.sparse_documents(texts)
        points = []
        for item, d, s in zip(batch, dense, sparse, strict=True):
            vector: dict[str, Any] = {DENSE: d.tolist()}
            if not s.is_empty:
                vector[SPARSE] = models.SparseVector(indices=s.indices, values=s.values)
            points.append(
                models.PointStruct(
                    id=item.item_id, vector=vector, payload={"opt_in": item.opt_in, "user_id": item.user_id}
                )
            )
        await client.upsert(name, points=points, wait=True)
    encode_and_upload_s = time.perf_counter() - started
    while True:
        info = await client.get_collection(name)
        if info.status == models.CollectionStatus.GREEN and (info.indexed_vectors_count or 0) >= 0.98 * (
            info.points_count or 0
        ):
            break
        await asyncio.sleep(1)
    return {
        "collection": name,
        "points": info.points_count,
        "indexed_vectors": info.indexed_vectors_count,
        "encode_upload_s": round(encode_and_upload_s, 2),
        "ready_s": round(time.perf_counter() - started, 2),
    }


def exact_union(product: HydratedProduct, items: list[SyntheticItem]) -> dict[str, str]:
    strict = {i.normalized_value for i in product.identifiers if i.kind == "model"}
    relaxed = {i.relaxed_value for i in product.identifiers if i.kind == "model"}
    gtins = {i.gtin14 for i in product.identifiers if i.kind == "gtin" and i.gtin14}
    found: dict[str, str] = {}
    for item in items:
        if not item.opt_in:
            continue
        if item.model_strict and item.model_strict in strict:
            found[item.item_id] = "strict"
        elif item.model_relaxed and item.model_relaxed in relaxed:
            found[item.item_id] = "relaxed"
        elif item.model and gtin_key(item.model).gtin14 in gtins:
            found[item.item_id] = "strict"
    return found


async def channel_candidates(
    client: AsyncQdrantClient,
    collection: str,
    dense: np.ndarray,
    sparse: SparseVector | None,
    budget: int,
    *,
    exact: bool,
) -> tuple[dict[str, list[ChannelHit]], int, bool]:
    opt_in = models.Filter(must=[models.FieldCondition(key="opt_in", match=models.MatchValue(value=True))])
    dense_hits = await client.query_points(
        collection,
        query=dense.tolist(),
        using=DENSE,
        limit=budget,
        query_filter=opt_in,
        search_params=models.SearchParams(exact=exact, hnsw_ef=max(64, budget)),
    )
    hits = {"dense": [ChannelHit(str(p.id), float(p.score)) for p in dense_hits.points]}
    calls = 1
    filled = len(dense_hits.points) >= budget
    if sparse is not None and not sparse.is_empty:
        sparse_hits = await client.query_points(
            collection,
            query=models.SparseVector(indices=sparse.indices, values=sparse.values),
            using=SPARSE,
            limit=budget,
            query_filter=opt_in,
        )
        hits["sparse"] = [ChannelHit(str(p.id), float(p.score)) for p in sparse_hits.points]
        calls += 1
        filled = filled or len(sparse_hits.points) >= budget
    return hits, calls, filled


def evaluate_candidates(
    product: HydratedProduct,
    candidates: set[str],
    union: dict[str, str],
    ranks: dict[str, dict[str, int]],
    by_id: dict[str, SyntheticItem],
) -> dict[str, Any]:
    rules = product.rule_specs()
    alerts: set[str] = set()
    for item_id in candidates:
        item = by_id[item_id]
        kind = union.get(item_id)
        strength = (
            CandidateStrength.STRICT_EXACT
            if kind == "strict"
            else CandidateStrength.RELAXED_EXACT
            if kind == "relaxed"
            else (
                CandidateStrength.STRONG_SEMANTIC
                if len([r for r in ranks.get(item_id, {}).values() if r <= 20]) >= 2
                else CandidateStrength.WEAK_SEMANTIC
            )
        )
        result = verify(
            rules,
            UserFacts(brand=item.brand, model=item.model, model_confirmed=True),
            strength=strength,
            has_source_provenance=bool(product.recall.source_url),
        )
        if alert_eligible(result.status, strength, item.opt_in):
            alerts.add(item_id)
    return {"alerts": alerts}


async def run(config: dict[str, Any], label: str, smoke: bool) -> str:
    settings = get_settings()
    container = build_container(settings)
    client = container.qdrant
    run_dir = RunDirectory("reverse", label)
    created: list[str] = []
    try:
        await container.runtime.load_all_async(("dense", "sparse"))
        queries, _, dataset_manifest = load_dataset(config["dataset"])
        seed = config["seed"]
        held_out_sources = sorted(
            {q["source"].get("recall_source_id") for q in queries if q["split"] in ("test", "validation")} - {None}
        )
        async with container.database.session() as session:
            rows = (
                await session.execute(
                    select(RecallProduct.id, Recall.source_id)
                    .join(Recall, Recall.id == RecallProduct.recall_id)
                    .where(RecallProduct.active.is_(True))
                )
            ).all()
            all_ids = [r[0] for r in rows]
            hydrated = await hydrate_products(session, all_ids)
        by_source = {h.recall.source_id: h for h in hydrated.values()}
        with_models = [
            by_source[s]
            for s in held_out_sources
            if s in by_source and any(i.kind == "model" for i in by_source[s].identifiers)
        ]
        curated_first = sorted(
            with_models, key=lambda h: (not any(r.provenance == "curated" for r in h.rules), h.recall.source_id)
        )
        targets = curated_first[: config["withheld_notices"] if not smoke else 4]
        target_ids = {str(t.product.id) for t in targets}
        distractors = [h for h in hydrated.values() if str(h.product.id) not in target_ids]
        sizes = config["inventory_sizes"] if not smoke else [300]
        budgets = config["budgets"] if not smoke else [10, 50]
        product_vectors: dict[str, dict[str, Any]] = {}
        records = await client.retrieve(RECALL_PRODUCTS, ids=[str(t.product.id) for t in targets], with_vectors=True)
        for record in records:
            vector = record.vector if isinstance(record.vector, dict) else {}
            sparse = vector.get(SPARSE)
            product_vectors[str(record.id)] = {
                "dense": np.asarray(vector[DENSE], dtype=np.float32),
                "sparse": SparseVector(list(sparse.indices), list(sparse.values)) if sparse is not None else None,
            }
        rows_out: list[dict[str, Any]] = []
        per_notice: list[dict[str, Any]] = []
        inventories: list[dict[str, Any]] = []
        forward_rows: list[dict[str, Any]] = []
        suffix = uuid.uuid4().hex[:6]
        for size in sizes:
            items = build_inventory(size, targets, distractors, config, seed)
            by_id = {i.item_id: i for i in items}
            name = f"bench_rev_{suffix}_{size}"
            created.append(name)
            index_info = await index_inventory(client, container.runtime, name, items)
            role_counts: dict[str, int] = defaultdict(int)
            for item in items:
                role_counts[item.role] += 1
            inventories.append({"size": len(items), **index_info, "roles": dict(role_counts)})
            for mode in ("ann", "audit"):
                for budget in budgets:
                    coverage_values, latency_values, fidelity_values = [], [], []
                    alert_tp = alert_fp = affected_total = affected_exact_total = calls_total = 0
                    saturated_count = budget_filled_count = 0
                    for target in targets:
                        pid = str(target.product.id)
                        affected = {
                            i.item_id
                            for i in items
                            if i.target_product_id == pid and i.role.startswith("affected") and i.opt_in
                        }
                        affected_exact = {i for i in affected if by_id[i].role == "affected_exact_model"}
                        started = time.perf_counter()
                        vectors = product_vectors[pid]
                        hits, calls, budget_filled = await channel_candidates(
                            client, name, vectors["dense"], vectors["sparse"], budget, exact=mode == "audit"
                        )
                        union = exact_union(target, items)
                        fused = weighted_rrf(hits, REVERSE_WEIGHTS)
                        candidates = set(fused) | set(union)
                        ranks = {k: v.channel_ranks for k, v in fused.items()}
                        outcome = evaluate_candidates(target, candidates, union, ranks, by_id)
                        elapsed = (time.perf_counter() - started) * 1000
                        if mode == "ann":
                            exact_hits, _, _ = await channel_candidates(
                                client, name, vectors["dense"], vectors["sparse"], budget, exact=True
                            )
                            reference = set(weighted_rrf(exact_hits, REVERSE_WEIGHTS)) | set(union)
                            if reference:
                                fidelity_values.append(len(candidates & reference) / len(reference))
                        latency_values.append(elapsed)
                        calls_total += calls
                        saturated = len(affected) > budget
                        saturated_count += int(saturated)
                        budget_filled_count += int(budget_filled)
                        if affected:
                            coverage_values.append(len(candidates & affected) / len(affected))
                        alert_tp += len(outcome["alerts"] & affected)
                        alert_fp += len(outcome["alerts"] - affected)
                        affected_total += len(affected)
                        affected_exact_total += len(affected_exact)
                        if budget == budgets[-1]:
                            per_notice.append(
                                {
                                    "inventory_size": len(items),
                                    "mode": mode,
                                    "budget": budget,
                                    "recall_source_id": target.recall.source_id,
                                    "affected_eligible": len(affected),
                                    "found": len(candidates & affected),
                                    "candidates": len(candidates),
                                    "alerts": len(outcome["alerts"]),
                                    "saturated": saturated,
                                    "budget_filled": budget_filled,
                                }
                            )
                    lat = latency_summary(latency_values)
                    rows_out.append(
                        {
                            "inventory_size": len(items),
                            "mode": mode,
                            "budget": budget,
                            "notices": len(targets),
                            "coverage": round(float(np.mean(coverage_values)), 4) if coverage_values else None,
                            "ann_fidelity_vs_exact": round(float(np.mean(fidelity_values)), 4)
                            if fidelity_values
                            else None,
                            "alert_precision": round(alert_tp / (alert_tp + alert_fp), 4)
                            if alert_tp + alert_fp
                            else None,
                            "alert_recall_all_affected": round(alert_tp / affected_total, 4)
                            if affected_total
                            else None,
                            "alert_recall_exact_model_affected": round(alert_tp / affected_exact_total, 4)
                            if affected_exact_total
                            else None,
                            "false_alerts": alert_fp,
                            "saturated_notices": saturated_count,
                            "budget_filled_notices": budget_filled_count,
                            "qdrant_calls": calls_total,
                            "p50_ms": lat.p50 if lat else None,
                            "p95_ms": lat.p95 if lat else None,
                            "notices_per_s": round(len(targets) / (sum(latency_values) / 1000), 2)
                            if latency_values
                            else None,
                        }
                    )
            sample_rng = random.Random(seed)
            affected_items = [i for i in items if i.role.startswith("affected") and i.opt_in]
            sample = sample_rng.sample(
                affected_items, min(len(affected_items), config["forward_sample"] if not smoke else 10)
            )
            forward_latencies, forward_hits = [], 0
            for item in sample:
                started = time.perf_counter()
                outcome = await container.search.search(
                    SearchQuery(
                        query_text=f"{item.name} {item.description}",
                        brand=item.brand,
                        model=item.model,
                        top_k=10,
                        strategy=Strategy.ADAPTIVE_FULL,
                    )
                )
                forward_latencies.append((time.perf_counter() - started) * 1000)
                forward_hits += int(item.target_product_id in outcome.product_ids())
            lat = latency_summary(forward_latencies)
            forward_rows.append(
                {
                    "inventory_size": len(items),
                    "sampled_affected_items": len(sample),
                    "forward_recall_at_10": round(forward_hits / len(sample), 4) if sample else None,
                    "forward_mean_ms": lat.mean if lat else None,
                    "extrapolated_full_inventory_s": round((lat.mean if lat else 0) * len(items) / 1000, 1),
                    "note": "Forward cost is extrapolated from the sampled per-item latency; one query per item.",
                }
            )
            await client.delete_collection(name)
        aggregate = {
            "schema_version": 1,
            "run_type": "reverse",
            "withheld_notices": [
                {
                    "recall_source_id": t.recall.source_id,
                    "curated_rules": any(r.provenance == "curated" for r in t.rules),
                }
                for t in targets
            ],
            "inventories": inventories,
            "reverse": rows_out,
            "forward_comparison": forward_rows,
            "per_notice_at_max_budget": per_notice,
            "notes": [
                "Inventories are synthetic and seeded; affected items are labelled by construction.",
                "Alert policy: strict identifier evidence plus CRITERIA_MATCHED or NEEDS_VERIFICATION, opted-in only.",
                "No-model affected items cannot alert under the uncalibrated policy; see alert_recall_all_affected.",
                "Audit mode is exact vector search at the same budget plus the identifier union.",
                "The first withheld notice receives many affected copies to test candidate saturation.",
                "saturated_notices counts notices whose opted-in affected items exceed the per-channel budget.",
                "budget_filled_notices counts notices where a channel returned a full budget of candidates.",
            ],
            "headline": {"max_budget": budgets[-1], "rows": len(rows_out)},
        }
        render_plots(run_dir, aggregate)
        run_dir.write_json("config.json", {**config, "label": label, "smoke": smoke})
        run_dir.write_json("aggregate.json", aggregate)
        run_dir.write_jsonl("per_query.jsonl", per_notice)
        run_dir.write_jsonl("queries.jsonl", aggregate["withheld_notices"])
        run_dir.write_jsonl("failures.jsonl", [])
        render_generic(run_dir.path, aggregate, "Reverse matching benchmark")
        run_dir.manifest(
            "partial" if smoke else "completed",
            protocol="reverse-v1",
            label=label,
            seed=seed,
            smoke=smoke,
            dataset_hash=dataset_manifest["dataset_hash"],
            source_snapshot_hash=dataset_manifest["corpus_snapshot_hash"],
            corpus_fingerprint=stable_hash(sorted(by_source)),
            inventory_sizes=sizes,
            budgets=budgets,
        )
    except BaseException as error:
        run_dir.manifest("failed", label=label, error=f"{type(error).__name__}: {error}")
        raise
    finally:
        for name in created:
            if await client.collection_exists(name):
                await client.delete_collection(name)
        await container.close()
    return str(run_dir.path)


def render_plots(run_dir: RunDirectory, aggregate: dict[str, Any]) -> None:
    rows = aggregate["reverse"]
    notices = len(aggregate["withheld_notices"])
    fig, ax = plt.subplots(figsize=(7, 4))
    for size in sorted({r["inventory_size"] for r in rows}):
        for mode, style in (("ann", "-o"), ("audit", "--s")):
            series = [r for r in rows if r["inventory_size"] == size and r["mode"] == mode]
            ax.plot(
                [r["budget"] for r in series], [r["coverage"] for r in series], style, label=f"{mode}, {size} items"
            )
    ax.set_xlabel("Candidate budget per channel")
    ax.set_ylabel("Coverage of labelled affected items")
    ax.set_title(f"Reverse matching coverage (n={notices} withheld notices)")
    ax.set_ylim(0, 1.05)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(run_dir.plot_path("reverse_coverage_vs_budget.png"), dpi=140)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 4))
    for size in sorted({r["inventory_size"] for r in rows}):
        series = [r for r in rows if r["inventory_size"] == size and r["mode"] == "ann"]
        ax.plot([r["p95_ms"] for r in series], [r["coverage"] for r in series], "-o", label=f"ANN, {size} items")
        for r in series:
            ax.annotate(
                str(r["budget"]), (r["p95_ms"], r["coverage"]), textcoords="offset points", xytext=(3, 3), fontsize=7
            )
    ax.set_xlabel("p95 latency per notice (ms)")
    ax.set_ylabel("Coverage")
    ax.set_title(f"Coverage vs latency (n={notices} notices)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(run_dir.plot_path("reverse_coverage_vs_latency.png"), dpi=140)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="research/configs/reverse_bench.yaml")
    parser.add_argument("--label", default="full")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    print(json.dumps({"run_dir": asyncio.run(run(load_config(args.config), args.label, args.smoke))}))


if __name__ == "__main__":
    main()
