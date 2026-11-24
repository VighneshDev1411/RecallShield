import argparse
import asyncio
import csv
import io
import json
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.config import get_settings
from app.container import Container, build_container
from app.db.models import Recall, RecallProduct
from app.embeddings.image_input import PreparedImage, prepare_image
from app.retrieval.adapter import SearchFilters
from app.retrieval.planner import DEFAULT_POLICY, PlannerPolicy, Strategy
from app.retrieval.service import Ablation, AllChannelsFailed, SearchQuery
from research.common import ROOT, RunDirectory, file_hash, load_config, stable_hash
from research.metrics import (
    bootstrap_ci,
    classification_summary,
    latency_summary,
    mean_defined,
    paired_bootstrap_difference,
    query_metrics,
)
from research.report import render_retrieval

DATASET_DIR = ROOT / "research" / "datasets"
STRATEGIES: list[tuple[str, Strategy, str]] = [
    ("B0", Strategy.EXACT_ONLY, "Exact identifier lookup"),
    ("B1", Strategy.SPARSE_ONLY, "Sparse BM25 only"),
    ("B2", Strategy.DENSE_ONLY, "Dense BGE only"),
    ("B3", Strategy.IMAGE_ONLY, "CLIP image only"),
    ("B4", Strategy.FIXED_TEXT_RRF, "Fixed dense+sparse uniform RRF"),
    ("B5", Strategy.FIXED_MULTIMODAL_RRF, "Fixed multimodal uniform RRF"),
    ("P1", Strategy.ADAPTIVE_NO_VERIFY, "Adaptive weighted RRF + exact union"),
    ("P2", Strategy.ADAPTIVE_FULL, "Adaptive + exact union + verification ranking"),
]
ABLATIONS: list[tuple[str, str, Ablation]] = [
    ("P2-no-exact", "P2 without exact identifier union", Ablation(use_exact=False)),
    ("P2-uniform-weights", "P2 with uniform channel weights", Ablation(adaptive_weights=False)),
    ("P2-no-widening", "P2 without adaptive widening", Ablation(allow_widening=False)),
    ("P2-no-verify-rank", "P2 without verification ranking (equals P1)", Ablation(verify_ranking=False)),
]
POSITIVE_CLASSES_EXCLUDED = {"no_match", "same_image"}
MAIN_METRICS = ("recall@1", "recall@5", "recall@10", "recall@20", "precision@10", "mrr@10", "ndcg@10")


def load_dataset(name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    queries = [json.loads(line) for line in (DATASET_DIR / f"{name}.jsonl").read_text().splitlines() if line]
    cases_path = DATASET_DIR / f"{name}_eligibility.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text().splitlines() if line] if cases_path.exists() else []
    manifest = json.loads((DATASET_DIR / f"{name}_manifest.json").read_text())
    return queries, cases, manifest


def supports(strategy: Strategy, query: dict[str, Any]) -> bool:
    has_identifier = bool(query["confirmed"].get("model") or query["confirmed"].get("upc"))
    has_text = bool(query["query_text"] or has_identifier or query["confirmed"].get("brand"))
    has_image = query["photo"] is not None
    if strategy == Strategy.EXACT_ONLY:
        return has_identifier
    if strategy in (Strategy.SPARSE_ONLY, Strategy.DENSE_ONLY, Strategy.FIXED_TEXT_RRF):
        return has_text
    if strategy == Strategy.IMAGE_ONLY:
        return has_image
    return has_text or has_image


async def corpus_fingerprint(container: Container) -> dict[str, Any]:
    async with container.database.session() as session:
        rows = (
            await session.execute(
                select(Recall.source_id, Recall.source_hash, Recall.revision).order_by(Recall.source_id)
            )
        ).all()
        products = (await session.execute(select(func.count()).where(RecallProduct.active.is_(True)))).scalar_one()
    return {
        "fingerprint": stable_hash([list(r) for r in rows]),
        "recalls": len(rows),
        "active_products": int(products),
        "collections": await container.collections.collection_report(),
    }


class ImageCache:
    def __init__(self, image_dir: Path) -> None:
        self._dir = image_dir
        self._cache: dict[str, PreparedImage] = {}

    def get(self, local_ref: str) -> PreparedImage:
        if local_ref not in self._cache:
            data = (self._dir / local_ref).read_bytes()
            self._cache[local_ref] = prepare_image(data, max_bytes=50_000_000, max_megapixels=50)
        return self._cache[local_ref]


def build_search_query(
    query: dict[str, Any],
    strategy: Strategy,
    images: ImageCache,
    *,
    ablation: Ablation | None = None,
    policy: PlannerPolicy = DEFAULT_POLICY,
    top_k: int = 20,
    facts: dict[str, Any] | None = None,
) -> SearchQuery:
    confirmed = {**query["confirmed"], **(facts or {})}
    image = images.get(query["photo"]["local_ref"]) if query.get("photo") else None
    purchase = confirmed.get("purchase_date")
    return SearchQuery(
        query_text=query["query_text"],
        image=image,
        brand=confirmed.get("brand") or None,
        model=confirmed.get("model") or None,
        upc=confirmed.get("upc") or None,
        serial=confirmed.get("serial") or None,
        purchase_date=date.fromisoformat(purchase) if purchase else None,
        region=confirmed.get("region") or None,
        top_k=top_k,
        strategy=strategy,
        ablation=ablation or Ablation(),
        exclude_image_ids=tuple(query.get("exclude_image_ids") or ()),
        policy=policy,
        filters=SearchFilters(),
        time_budget_ms=30_000,
    )


@dataclass
class QueryOutcome:
    query_id: str
    method: str
    repetition: int
    ranked: list[str]
    statuses: list[str]
    latency_ms: float
    db_ms: float
    partial: bool
    failed: bool
    unsupported: bool
    branch: str = ""
    widened: bool = False
    metrics: dict[str, float | None] = field(default_factory=dict)


DB_STAGES = ("exact_sql", "revision_check", "hydrate")


async def run_one(
    container: Container, query: dict[str, Any], method: str, search_query: SearchQuery | None, repetition: int
) -> QueryOutcome:
    if search_query is None:
        outcome = QueryOutcome(query["query_id"], method, repetition, [], [], 0.0, 0.0, False, False, True)
        outcome.metrics = query_metrics([], query["relevant_product_ids"])
        return outcome
    started = time.perf_counter()
    try:
        result = await container.search.search(search_query)
    except (AllChannelsFailed, Exception) as error:
        outcome = QueryOutcome(
            query["query_id"],
            method,
            repetition,
            [],
            [],
            (time.perf_counter() - started) * 1000,
            0.0,
            True,
            True,
            False,
            branch=type(error).__name__,
        )
        outcome.metrics = query_metrics([], query["relevant_product_ids"])
        return outcome
    latency = (time.perf_counter() - started) * 1000
    db_ms = sum(run.latency_ms for run in result.channels) + sum(
        result.timings_ms.get(stage, 0.0) for stage in DB_STAGES
    )
    ranked = result.product_ids()
    statuses = [r.verification.status.value if r.verification else "" for r in result.ranked]
    outcome = QueryOutcome(
        query["query_id"],
        method,
        repetition,
        ranked,
        statuses,
        latency,
        db_ms,
        result.partial,
        False,
        False,
        branch=result.plan.branch.value,
        widened=bool(result.widening.get("triggered")),
    )
    outcome.metrics = query_metrics(ranked, query["relevant_product_ids"])
    return outcome


async def run_method(
    container: Container,
    queries: list[dict[str, Any]],
    method: str,
    strategy: Strategy,
    images: ImageCache,
    *,
    ablation: Ablation | None = None,
    policy: PlannerPolicy = DEFAULT_POLICY,
    repetitions: int = 3,
    seed: int = 42,
) -> list[QueryOutcome]:
    outcomes: list[QueryOutcome] = []
    for repetition in range(repetitions):
        order = list(queries)
        random.Random(seed + repetition).shuffle(order)
        for query in order:
            search_query = (
                build_search_query(query, strategy, images, ablation=ablation, policy=policy)
                if supports(strategy, query)
                else None
            )
            outcomes.append(await run_one(container, query, method, search_query, repetition))
    return outcomes


def summarize(
    method: str, label: str, strategy: str, queries: list[dict[str, Any]], outcomes: list[QueryOutcome], subset: str
) -> dict[str, Any]:
    by_query = {q["query_id"]: q for q in queries}
    first = [o for o in outcomes if o.repetition == 0 and o.query_id in by_query]
    if subset == "supported":
        first = [o for o in first if not o.unsupported]
    metrics: dict[str, float | None] = {}
    ci: dict[str, list[float]] = {}
    for metric in MAIN_METRICS:
        metrics[metric] = mean_defined([o.metrics.get(metric) for o in first])
        grouped: dict[str, list[float]] = defaultdict(list)
        for o in first:
            value = o.metrics.get(metric)
            if value is not None:
                grouped[by_query[o.query_id]["product_group_id"]].append(value)
        interval = bootstrap_ci(grouped)
        if interval:
            ci[metric] = [round(interval[0], 4), round(interval[1], 4)]
    successful = [o.latency_ms for o in outcomes if not o.unsupported and not o.failed and o.query_id in by_query]
    db = [o.db_ms for o in outcomes if not o.unsupported and not o.failed and o.query_id in by_query]
    latency = latency_summary(successful)
    db_latency = latency_summary(db)
    attempted = [o for o in outcomes if not o.unsupported and o.query_id in by_query]
    return {
        "id": method,
        "strategy": strategy,
        "label": label,
        "subset": subset,
        "n_eligible": len(first),
        "n_unsupported": sum(1 for o in outcomes if o.repetition == 0 and o.unsupported and o.query_id in by_query),
        "n_failed": sum(1 for o in attempted if o.failed),
        "metrics": {k: (round(v, 4) if v is not None else None) for k, v in metrics.items()},
        "ci": ci,
        "latency_ms": latency.as_dict() if latency else None,
        "db_latency_ms": db_latency.as_dict() if db_latency else None,
        "qps": round(1000 / latency.mean, 2) if latency and latency.mean else None,
        "failure_rate": round(sum(1 for o in attempted if o.failed or o.partial) / len(attempted), 4)
        if attempted
        else None,
        "rankings_stable_across_repetitions": rankings_stable(outcomes),
    }


def rankings_stable(outcomes: list[QueryOutcome]) -> bool:
    by_query: dict[str, set[tuple[str, ...]]] = defaultdict(set)
    for outcome in outcomes:
        by_query[outcome.query_id].add(tuple(outcome.ranked))
    return all(len(v) == 1 for v in by_query.values())


def grouped_values(queries: list[dict[str, Any]], outcomes: list[QueryOutcome], metric: str) -> dict[str, list[float]]:
    by_query = {q["query_id"]: q for q in queries}
    grouped: dict[str, list[float]] = defaultdict(list)
    for outcome in sorted(
        (o for o in outcomes if o.repetition == 0 and o.query_id in by_query), key=lambda o: o.query_id
    ):
        value = outcome.metrics.get(metric)
        if value is not None:
            grouped[by_query[outcome.query_id]["product_group_id"]].append(value)
    return grouped


async def tune_on_validation(
    container: Container, validation: list[dict[str, Any]], images: ImageCache, candidates: list[float]
) -> tuple[PlannerPolicy, list[dict[str, Any]]]:
    text_only = [q for q in validation if q["modality"] == "text" and q["relevant_product_ids"]]
    sweep: list[dict[str, Any]] = []
    best_weight, best_score = DEFAULT_POLICY.description_dense[1], -1.0
    for weight in candidates:
        policy = replace(DEFAULT_POLICY, description_dense=(60, weight), description_sparse=(40, round(1 - weight, 4)))
        outcomes = await run_method(
            container, text_only, f"val-w{weight}", Strategy.ADAPTIVE_FULL, images, policy=policy, repetitions=1
        )
        score = mean_defined([o.metrics.get("recall@10") for o in outcomes]) or 0.0
        sweep.append(
            {
                "dense_weight": weight,
                "sparse_weight": round(1 - weight, 4),
                "validation_recall@10": round(score, 4),
                "n": len(outcomes),
            }
        )
        if score > best_score + 1e-9 or (
            abs(score - best_score) <= 1e-9 and weight == DEFAULT_POLICY.description_dense[1]
        ):
            best_weight, best_score = weight, score
    frozen = replace(
        DEFAULT_POLICY, description_dense=(60, best_weight), description_sparse=(40, round(1 - best_weight, 4))
    )
    return frozen, sweep


async def evaluate_eligibility(
    container: Container,
    cases: list[dict[str, Any]],
    queries_by_source: dict[str, dict[str, Any]],
    images: ImageCache,
    policy: PlannerPolicy,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        base_query = queries_by_source.get(case["recall_source_id"])
        text = base_query["query_text"] if base_query else ""
        query = {
            "query_id": case["case_id"],
            "query_text": text,
            "photo": None,
            "confirmed": {},
            "exclude_image_ids": [],
        }
        search_query = build_search_query(
            query, Strategy.ADAPTIVE_FULL, images, policy=policy, facts=case["facts"], top_k=30
        )
        if not (search_query.query_text or search_query.model or search_query.upc):
            search_query = replace(search_query, query_text=case["recall_source_id"])
        result = await container.search.search(search_query)
        target = next((r for r in result.ranked if r.candidate.product_id == case["product_id"]), None)
        predicted = target.verification.status.value if target and target.verification else "NOT_RETRIEVED"
        naive = (
            "CRITERIA_MATCHED"
            if target and target.candidate.exact_kind == "strict"
            else ("NEEDS_VERIFICATION" if target else "NOT_RETRIEVED")
        )
        rows.append(
            {
                "case_id": case["case_id"],
                "expected": case["expected_status"],
                "p2": predicted,
                "naive_identifier_rule": naive,
                "split": case["split"],
            }
        )
    decisive = frozenset({"CRITERIA_MATCHED", "IDENTIFIER_CONFLICT"})

    def false_decisive(key: str) -> dict[str, float | int]:
        made = [r for r in rows if r[key] in decisive]
        wrong = [r for r in made if r[key] != r["expected"]]
        return {
            "decisive_outputs": len(made),
            "false_decisive": len(wrong),
            "false_decisive_rate": round(len(wrong) / len(made), 4) if made else 0.0,
        }

    retrieved = [r for r in rows if r["p2"] != "NOT_RETRIEVED"]
    return {
        "cases": len(rows),
        "retrieved": len(retrieved),
        "p2": {
            **classification_summary([(r["expected"], r["p2"]) for r in retrieved], frozenset({"CRITERIA_MATCHED"})),
            **false_decisive("p2"),
            "abstention_rate": round(sum(1 for r in retrieved if r["p2"] == "NEEDS_VERIFICATION") / len(retrieved), 4)
            if retrieved
            else None,
        },
        "naive_identifier_rule": {
            **classification_summary(
                [(r["expected"], r["naive_identifier_rule"]) for r in retrieved], frozenset({"CRITERIA_MATCHED"})
            ),
            **false_decisive("naive_identifier_rule"),
        },
        "rows": rows,
    }


def no_match_summary(queries: list[dict[str, Any]], outcomes: list[QueryOutcome]) -> dict[str, Any]:
    ids = {q["query_id"] for q in queries if q["query_class"] == "no_match"}
    first = [o for o in outcomes if o.repetition == 0 and o.query_id in ids and not o.unsupported]
    if not first:
        return {}
    return {
        "n": len(first),
        "any_criteria_matched_in_top10": round(
            sum(1 for o in first if "CRITERIA_MATCHED" in o.statuses[:10]) / len(first), 4
        ),
        "share_results_insufficient_evidence": round(
            sum(s == "INSUFFICIENT_EVIDENCE" for o in first for s in o.statuses[:10])
            / max(1, sum(len(o.statuses[:10]) for o in first)),
            4,
        ),
        "share_results_needs_verification": round(
            sum(s == "NEEDS_VERIFICATION" for o in first for s in o.statuses[:10])
            / max(1, sum(len(o.statuses[:10]) for o in first)),
            4,
        ),
    }


def per_query_csv(queries: list[dict[str, Any]], outcomes: list[QueryOutcome]) -> str:
    by_query = {q["query_id"]: q for q in queries}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = [
        "query_id",
        "method",
        "repetition",
        "split",
        "query_class",
        "modality",
        "product_group_id",
        "unsupported",
        "failed",
        "partial",
        "branch",
        "widened",
        "latency_ms",
        "db_ms",
        *MAIN_METRICS,
        "top10_ids",
        "top10_grades",
        "top10_statuses",
    ]
    writer.writerow(columns)
    for o in outcomes:
        q = by_query.get(o.query_id, {})
        grades = [str(q.get("relevant_product_ids", {}).get(pid, 0)) for pid in o.ranked[:10]]
        writer.writerow(
            [
                o.query_id,
                o.method,
                o.repetition,
                q.get("split"),
                q.get("query_class"),
                q.get("modality"),
                q.get("product_group_id"),
                o.unsupported,
                o.failed,
                o.partial,
                o.branch,
                o.widened,
                round(o.latency_ms, 3),
                round(o.db_ms, 3),
                *[o.metrics.get(m) for m in MAIN_METRICS],
                " ".join(o.ranked[:10]),
                " ".join(grades),
                " ".join(o.statuses[:10]),
            ]
        )
    return buffer.getvalue()


async def warmup(container: Container, queries: list[dict[str, Any]], images: ImageCache, count: int) -> None:
    for query in queries[:count]:
        await container.search.search(build_search_query(query, Strategy.ADAPTIVE_FULL, images))


async def concurrency_qps(
    container: Container, queries: list[dict[str, Any]], images: ImageCache, policy: PlannerPolicy, concurrency: int
) -> dict[str, Any]:
    supported = [q for q in queries if supports(Strategy.ADAPTIVE_FULL, q)]
    semaphore = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    failures = 0

    async def one(query: dict[str, Any]) -> None:
        nonlocal failures
        async with semaphore:
            started = time.perf_counter()
            try:
                await container.search.search(build_search_query(query, Strategy.ADAPTIVE_FULL, images, policy=policy))
                latencies.append((time.perf_counter() - started) * 1000)
            except Exception:
                failures += 1

    started = time.perf_counter()
    await asyncio.gather(*(one(q) for q in supported))
    wall = time.perf_counter() - started
    summary = latency_summary(latencies)
    return {
        "concurrency": concurrency,
        "queries": len(supported),
        "wall_s": round(wall, 3),
        "qps": round(len(latencies) / wall, 2),
        "failures": failures,
        "latency_ms": summary.as_dict() if summary else None,
    }


async def run(config: dict[str, Any], label: str, smoke: bool = False) -> Path:
    settings = get_settings()
    container = build_container(settings)
    run_dir = RunDirectory("retrieval", label)
    status = "failed"
    try:
        await container.runtime.load_all_async()
        queries, cases, dataset_manifest = load_dataset(config["dataset"])
        images = ImageCache(settings.image_dir)
        split = config.get("split", "test")
        positives = [q for q in queries if q["split"] == split and q["query_class"] not in POSITIVE_CLASSES_EXCLUDED]
        no_match = [q for q in queries if q["split"] == split and q["query_class"] == "no_match"]
        same_image = [q for q in queries if q["split"] == split and q["query_class"] == "same_image"]
        validation = [
            q for q in queries if q["split"] == "validation" and q["query_class"] not in POSITIVE_CLASSES_EXCLUDED
        ]
        repetitions = int(config.get("repetitions", 3))
        if smoke:
            positives, no_match, same_image, validation = positives[:24], no_match[:6], same_image[:6], validation[:20]
            repetitions = 1
        run_dir.write_json("config.json", {**config, "label": label, "smoke": smoke})
        evaluated = positives + no_match
        run_dir.write_jsonl("queries.jsonl", evaluated + same_image)
        fingerprint = await corpus_fingerprint(container)
        await warmup(container, validation or positives, images, int(config.get("warmup_queries", 20)))
        policy, sweep = await tune_on_validation(
            container, validation, images, config.get("validation_dense_weights", [0.7])
        )
        all_outcomes: list[QueryOutcome] = []
        strategies_summary: list[dict[str, Any]] = []
        outcomes_by_method: dict[str, list[QueryOutcome]] = {}
        for method, strategy, method_label in STRATEGIES:
            outcomes = await run_method(
                container, evaluated, method, strategy, images, policy=policy, repetitions=repetitions
            )
            outcomes_by_method[method] = outcomes
            all_outcomes.extend(outcomes)
            strategies_summary.append(
                summarize(method, method_label, strategy.value, positives, outcomes, "all_queries")
            )
            strategies_summary.append(summarize(method, method_label, strategy.value, positives, outcomes, "supported"))
        by_modality: dict[str, list[dict[str, Any]]] = {}
        for modality in sorted({q["modality"] for q in positives}):
            subset = [q for q in positives if q["modality"] == modality]
            by_modality[modality] = [
                summarize(method, label_, strategy.value, subset, outcomes_by_method[method], "supported")
                for method, strategy, label_ in STRATEGIES
                if any(supports(strategy, q) for q in subset)
            ]
        by_class: dict[str, list[dict[str, Any]]] = {}
        for query_class in sorted({q["query_class"] for q in positives}):
            subset = [q for q in positives if q["query_class"] == query_class]
            by_class[query_class] = [
                {
                    k: v
                    for k, v in summarize(
                        method, label_, strategy.value, subset, outcomes_by_method[method], "supported"
                    ).items()
                    if k in ("id", "n_eligible", "metrics")
                }
                for method, strategy, label_ in STRATEGIES
                if any(supports(strategy, q) for q in subset)
            ]
        ablation_rows: list[dict[str, Any]] = []
        p2_outcomes = outcomes_by_method["P2"]
        for ablation_id, description, ablation in ABLATIONS:
            outcomes = await run_method(
                container,
                positives,
                ablation_id,
                Strategy.ADAPTIVE_FULL,
                images,
                ablation=ablation,
                policy=policy,
                repetitions=1,
            )
            all_outcomes.extend(outcomes)
            summary = summarize(ablation_id, description, "p2_ablation", positives, outcomes, "all_queries")
            row: dict[str, Any] = {
                "id": ablation_id,
                "description": description,
                "n": summary["n_eligible"],
                "p95_ms": (summary["latency_ms"] or {}).get("p95"),
            }
            for metric in ("recall@10", "mrr@10", "ndcg@10"):
                row[metric] = summary["metrics"][metric]
                diff = paired_bootstrap_difference(
                    grouped_values(positives, outcomes, metric), grouped_values(positives, p2_outcomes, metric)
                )
                if diff:
                    row[f"delta_{metric}_vs_P2"] = round(diff["mean_diff"], 4)
                    row[f"delta_{metric}_ci"] = f"[{diff['ci_low']:.4f}, {diff['ci_high']:.4f}]"
            ablation_rows.append(row)
        paired = []
        for a, b in (("P2", "B4"), ("P2", "B5"), ("P1", "B5"), ("P2", "P1")):
            for metric in ("recall@10", "mrr@10"):
                diff = paired_bootstrap_difference(
                    grouped_values(positives, outcomes_by_method[a], metric),
                    grouped_values(positives, outcomes_by_method[b], metric),
                )
                if diff:
                    paired.append(
                        {
                            "a": a,
                            "b": b,
                            "metric": metric,
                            **{k: round(v, 4) if isinstance(v, float) else v for k, v in diff.items()},
                        }
                    )
        same_image_rows = []
        for method, strategy in (("B3", Strategy.IMAGE_ONLY), ("P2", Strategy.ADAPTIVE_FULL)):
            outcomes = await run_method(
                container, same_image, f"{method}-same-image", strategy, images, policy=policy, repetitions=1
            )
            same_image_rows.append(
                {
                    "id": method,
                    "n": len(outcomes),
                    "recall@1": mean_defined([o.metrics.get("recall@1") for o in outcomes]),
                    "recall@10": mean_defined([o.metrics.get("recall@10") for o in outcomes]),
                    "note": "Query image is the indexed image itself; reported separately and not used for main claims",
                }
            )
        queries_by_source = {
            q["source"].get("recall_source_id"): q for q in queries if q["query_class"] == "vague_description"
        }
        eligibility_cases = list(cases)
        if smoke:
            eligibility_cases = eligibility_cases[:10]
        verification = await evaluate_eligibility(container, eligibility_cases, queries_by_source, images, policy)
        qps = [
            await concurrency_qps(container, positives, images, policy, c)
            for c in config.get("concurrency_levels", [1, 4])
        ]
        (run_dir.path / "per_query.csv").write_text(per_query_csv(evaluated, all_outcomes))
        failures = [
            {"query_id": o.query_id, "method": o.method, "repetition": o.repetition, "error": o.branch}
            for o in all_outcomes
            if o.failed or o.partial
        ]
        run_dir.write_jsonl("failures.jsonl", failures)
        p2 = next(s for s in strategies_summary if s["id"] == "P2" and s["subset"] == "all_queries")
        b5 = next(s for s in strategies_summary if s["id"] == "B5" and s["subset"] == "all_queries")
        aggregate = {
            "schema_version": 1,
            "run_type": "retrieval",
            "split": split,
            "sample_counts": {
                "queries_total": len(positives),
                "no_match_queries": len(no_match),
                "same_image_queries": len(same_image),
                "eligibility_cases": len(eligibility_cases),
                "recall_groups": len({q["product_group_id"] for q in positives}),
                "by_modality": {
                    m: sum(1 for q in positives if q["modality"] == m)
                    for m in sorted({q["modality"] for q in positives})
                },
                "by_class": {
                    c: sum(1 for q in positives if q["query_class"] == c)
                    for c in sorted({q["query_class"] for q in positives})
                },
                "repetitions": repetitions,
            },
            "frozen_policy": policy.as_dict(),
            "validation_sweep": sweep,
            "strategies": strategies_summary,
            "by_modality": by_modality,
            "by_class": by_class,
            "ablations": ablation_rows,
            "paired_differences": paired,
            "no_match": {
                "P2": no_match_summary(evaluated, outcomes_by_method["P2"]),
                "P1": no_match_summary(evaluated, outcomes_by_method["P1"]),
            },
            "same_image": same_image_rows,
            "verification": {k: v for k, v in verification.items() if k != "rows"},
            "throughput": qps,
            "failures": len(failures),
            "headline": {
                "P2_recall@10": p2["metrics"]["recall@10"],
                "B5_recall@10": b5["metrics"]["recall@10"],
                "P2_p95_ms": (p2["latency_ms"] or {}).get("p95"),
                "queries": len(positives),
            },
        }
        run_dir.write_json("aggregate.json", aggregate)
        run_dir.write_jsonl("eligibility_rows.jsonl", verification["rows"])
        status = "completed" if not smoke else "partial"
        render_retrieval(run_dir.path, aggregate)
        run_dir.manifest(
            status,
            protocol=config.get("protocol", "retrieval-v1"),
            label=label,
            split=split,
            seed=config.get("seed", 42),
            smoke=smoke,
            dataset=config["dataset"],
            dataset_hash=dataset_manifest["dataset_hash"],
            split_hash=stable_hash(sorted((q["query_id"], q["split"]) for q in queries)),
            source_snapshot_hash=dataset_manifest["corpus_snapshot_hash"],
            corpus_fingerprint=fingerprint["fingerprint"],
            corpus=fingerprint,
            encoders=container.collections.expected_encoders(),
            index_settings={
                "hnsw_m": settings.hnsw_m,
                "hnsw_ef_construct": settings.hnsw_ef_construct,
                "hnsw_ef": settings.hnsw_ef,
            },
            dataset_file_sha256=file_hash(DATASET_DIR / f"{config['dataset']}.jsonl"),
        )
    except BaseException as error:
        run_dir.manifest("failed", label=label, error=f"{type(error).__name__}: {error}")
        raise
    finally:
        await container.close()
    return run_dir.path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="research/configs/benchmark.yaml")
    parser.add_argument("--label", default="full")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    path = asyncio.run(run(load_config(args.config), args.label, args.smoke))
    print(json.dumps({"run_dir": str(path)}))


if __name__ == "__main__":
    main()
