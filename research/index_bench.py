import argparse
import asyncio
import json
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException

from app.config import DENSE_DIMENSION, get_settings
from app.container import make_qdrant_client
from app.embeddings.runtime import EncoderRuntime
from app.indexing.collections import DENSE, RECALL_PRODUCTS
from research.common import RunDirectory, load_config, stable_hash
from research.evaluate import load_dataset
from research.metrics import latency_summary, overlap_at_k
from research.report import render_generic

BENCH_PREFIX = "bench_ann"
MAX_ATTEMPTS = 3
RETRIES = {"count": 0}


@dataclass
class Corpus:
    ids: list[str]
    vectors: np.ndarray
    is_real: np.ndarray
    buckets: np.ndarray
    product_ids: list[str | None]


async def real_vectors(client: AsyncQdrantClient) -> tuple[list[str], np.ndarray]:
    ids: list[str] = []
    vectors: list[list[float]] = []
    offset = None
    while True:
        records, offset = await client.scroll(
            RECALL_PRODUCTS, limit=512, offset=offset, with_vectors=[DENSE], with_payload=False
        )
        for record in records:
            vector = record.vector.get(DENSE) if isinstance(record.vector, dict) else None
            if vector is not None:
                ids.append(str(record.id))
                vectors.append(vector)
        if offset is None:
            break
    return ids, np.asarray(vectors, dtype=np.float32)


def scaled_corpus(real_ids: list[str], real: np.ndarray, synthetic: int, noise: float, seed: int) -> Corpus:
    rng = np.random.default_rng(seed)
    base = real[rng.integers(0, len(real), synthetic)]
    perturbed = base + rng.normal(0, noise, base.shape).astype(np.float32)
    perturbed /= np.linalg.norm(perturbed, axis=1, keepdims=True)
    vectors = np.vstack([real, perturbed]).astype(np.float32)
    total = len(vectors)
    ids = real_ids + [str(uuid.UUID(int=int(rng.integers(0, 2**63)) << 64 | i)) for i in range(synthetic)]
    return Corpus(
        ids=ids,
        vectors=vectors,
        is_real=np.array([True] * len(real_ids) + [False] * synthetic),
        buckets=rng.integers(0, 100, total),
        product_ids=list(real_ids) + [None] * synthetic,
    )


async def query_vectors(runtime: EncoderRuntime, texts: list[str]) -> np.ndarray:
    vectors = [await runtime.dense_query(text) for text in texts]
    return np.asarray(vectors, dtype=np.float32)


async def qdrant_memory_bytes(url: str) -> dict[str, float | None]:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            text = (await client.get(f"{url}/metrics")).text
    except httpx.HTTPError:
        return {"resident": None, "allocated": None}
    values: dict[str, float | None] = {"resident": None, "allocated": None}
    for key, metric in (("resident", "memory_resident_bytes"), ("allocated", "memory_allocated_bytes")):
        match = re.search(rf"^{metric}\s+([0-9.e+]+)$", text, re.MULTILINE)
        values[key] = float(match.group(1)) if match else None
    return values


def disk_usage_kb(collection: str) -> int | None:
    if shutil.which("docker") is None:
        return None
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "qdrant", "du", "-sk", f"/qdrant/storage/collections/{collection}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return int(result.stdout.split()[0])


async def build_collection(
    client: AsyncQdrantClient,
    name: str,
    corpus: Corpus,
    *,
    m: int,
    ef_construct: int,
    quantization: dict[str, Any] | None = None,
    indexing_threshold_kb: int = 1000,
    timeout_s: float = 900,
) -> dict[str, Any]:
    if await client.collection_exists(name):
        await client.delete_collection(name)
    quantization_config = None
    if quantization:
        quantization_config = models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(
                type=models.ScalarType.INT8,
                quantile=quantization.get("quantile", 0.99),
                always_ram=quantization.get("always_ram", True),
            )
        )
    await client.create_collection(
        collection_name=name,
        vectors_config={
            DENSE: models.VectorParams(
                size=DENSE_DIMENSION,
                distance=models.Distance.COSINE,
                on_disk=bool(quantization and quantization.get("vectors_on_disk")),
            )
        },
        hnsw_config=models.HnswConfigDiff(m=m, ef_construct=ef_construct),
        optimizers_config=models.OptimizersConfigDiff(indexing_threshold=indexing_threshold_kb),
        quantization_config=quantization_config,
    )
    await client.create_payload_index(name, "bucket", models.PayloadSchemaType.INTEGER, wait=True)
    await client.create_payload_index(name, "is_real", models.PayloadSchemaType.BOOL, wait=True)
    started = time.perf_counter()
    batch = 1024
    for start in range(0, len(corpus.ids), batch):
        end = min(start + batch, len(corpus.ids))
        await client.upsert(
            name,
            points=models.Batch(
                ids=corpus.ids[start:end],
                vectors={DENSE: corpus.vectors[start:end].tolist()},
                payloads=[
                    {
                        "bucket": int(corpus.buckets[i]),
                        "is_real": bool(corpus.is_real[i]),
                        "product_id": corpus.product_ids[i],
                    }
                    for i in range(start, end)
                ],
            ),
            wait=True,
        )
    upload_s = time.perf_counter() - started
    deadline = time.perf_counter() + timeout_s
    info = await client.get_collection(name)
    while time.perf_counter() < deadline:
        info = await client.get_collection(name)
        indexed = info.indexed_vectors_count or 0
        if info.status == models.CollectionStatus.GREEN and indexed >= 0.98 * (info.points_count or 0):
            break
        await asyncio.sleep(1)
    build_s = time.perf_counter() - started
    indexed = info.indexed_vectors_count or 0
    return {
        "collection": name,
        "points": info.points_count,
        "indexed_vectors": indexed,
        "segments": info.segments_count,
        "status": str(info.status),
        "optimizer_status": str(info.optimizer_status),
        "hnsw_ready": indexed >= 0.98 * (info.points_count or 1),
        "upload_s": round(upload_s, 2),
        "build_s": round(build_s, 2),
        "disk_kb": disk_usage_kb(name),
    }


async def search_ids(
    client: AsyncQdrantClient,
    collection: str,
    vector: np.ndarray,
    limit: int,
    *,
    exact: bool,
    hnsw_ef: int | None = None,
    query_filter: models.Filter | None = None,
    quantization: models.QuantizationSearchParams | None = None,
) -> tuple[list[str], list[float], float]:
    for attempt in range(MAX_ATTEMPTS):
        started = time.perf_counter()
        try:
            response = await client.query_points(
                collection,
                query=vector.tolist(),
                using=DENSE,
                limit=limit,
                query_filter=query_filter,
                search_params=models.SearchParams(exact=exact, hnsw_ef=hnsw_ef, quantization=quantization),
                with_payload=False,
            )
            break
        except ResponseHandlingException:
            RETRIES["count"] += 1
            if attempt == MAX_ATTEMPTS - 1:
                raise
            await asyncio.sleep(0.2)
    elapsed = (time.perf_counter() - started) * 1000
    return [str(p.id) for p in response.points], [float(p.score) for p in response.points], elapsed


def numpy_exact(corpus: Corpus, query: np.ndarray, k: int, mask: np.ndarray | None = None) -> list[str]:
    scores = corpus.vectors @ query
    if mask is not None:
        scores = np.where(mask, scores, -np.inf)
    order = np.lexsort((np.array(corpus.ids), -scores))[:k]
    return [corpus.ids[i] for i in order if np.isfinite(scores[i])]


async def measure(
    client: AsyncQdrantClient,
    collection: str,
    queries: np.ndarray,
    *,
    k: int,
    hnsw_ef: int | None,
    query_filter: models.Filter | None = None,
    quantization: models.QuantizationSearchParams | None = None,
    concurrency: int = 1,
) -> dict[str, Any]:
    fidelity: list[float] = []
    latencies: list[float] = []
    ties = 0
    for vector in queries:
        exact_ids, exact_scores, _ = await search_ids(
            client, collection, vector, k + 1, exact=True, query_filter=query_filter
        )
        if len(exact_scores) > k and abs(exact_scores[k - 1] - exact_scores[k]) < 1e-7:
            ties += 1
        approx_ids, _, elapsed = await search_ids(
            client,
            collection,
            vector,
            k,
            exact=False,
            hnsw_ef=hnsw_ef,
            query_filter=query_filter,
            quantization=quantization,
        )
        latencies.append(elapsed)
        value = overlap_at_k(approx_ids, exact_ids[:k], k)
        if value is not None:
            fidelity.append(value)
    semaphore = asyncio.Semaphore(concurrency)

    async def one(vector: np.ndarray) -> None:
        async with semaphore:
            await search_ids(
                client,
                collection,
                vector,
                k,
                exact=False,
                hnsw_ef=hnsw_ef,
                query_filter=query_filter,
                quantization=quantization,
            )

    started = time.perf_counter()
    await asyncio.gather(*(one(v) for v in queries))
    wall = time.perf_counter() - started
    summary = latency_summary(latencies)
    return {
        f"ann_recall_at_{k}": round(float(np.mean(fidelity)), 4) if fidelity else None,
        "ann_recall_at_10": round(float(np.mean(fidelity)), 4) if fidelity and k == 10 else None,
        "queries": len(queries),
        "excluded_empty_exact": len(queries) - len(fidelity),
        "boundary_ties": ties,
        "p50_ms": summary.p50 if summary else None,
        "p95_ms": summary.p95 if summary else None,
        "qps": round(len(queries) / wall, 1),
        "qps_concurrency": concurrency,
    }


async def run(config: dict[str, Any], label: str, smoke: bool) -> str:
    settings = get_settings()
    client = make_qdrant_client(settings, timeout=120)
    runtime = EncoderRuntime(settings=settings)
    run_dir = RunDirectory("ann", label)
    created: list[str] = []
    status = "failed"
    try:
        await runtime.load_all_async(("dense",))
        queries, _, dataset_manifest = load_dataset(config["dataset"])
        texts = [
            q["query_text"] or " ".join(q["confirmed"].values())
            for q in queries
            if q["modality"] in ("text", "identifier+text")
        ]
        texts = [t for t in texts if t][: config["query_count"] if not smoke else 40]
        query_matrix = await query_vectors(runtime, texts)
        real_ids, real = await real_vectors(client)
        synthetic = config["synthetic_points"] if not smoke else config["smoke_synthetic_points"]
        corpus = scaled_corpus(real_ids, real, synthetic, config["synthetic_noise"], config["seed"])
        numpy_check = []
        for vector in query_matrix[:20]:
            numpy_check.append(numpy_exact(corpus, vector, 10))
        suffix = uuid.uuid4().hex[:6]
        sweeps: list[dict[str, Any]] = []
        builds: list[dict[str, Any]] = []
        base_m, base_efc, base_ef = config["base"]["m"], config["base"]["ef_construct"], config["base"]["hnsw_ef"]
        concurrency = config.get("concurrency", 8)

        async def built(m: int, efc: int, tag: str, quant: dict[str, Any] | None = None, timeout_s: float = 900) -> str:
            name = f"{BENCH_PREFIX}_{suffix}_{tag}"
            memory_before = await qdrant_memory_bytes(settings.qdrant_url)
            info = await build_collection(
                client, name, corpus, m=m, ef_construct=efc, quantization=quant, timeout_s=timeout_s
            )
            memory_after = await qdrant_memory_bytes(settings.qdrant_url)
            info.update(
                {
                    "m": m,
                    "ef_construct": efc,
                    "tag": tag,
                    "quantization": json.dumps(quant) if quant else "none",
                    "qdrant_resident_mb_after": round(memory_after["resident"] / 1e6, 1)
                    if memory_after["resident"]
                    else None,
                    "qdrant_resident_delta_mb": round((memory_after["resident"] - memory_before["resident"]) / 1e6, 1)
                    if memory_after["resident"] and memory_before["resident"]
                    else None,
                }
            )
            builds.append(info)
            created.append(name)
            return name

        base_name = await built(base_m, base_efc, f"m{base_m}_efc{base_efc}")
        agreement = []
        for vector, expected in zip(query_matrix[:20], numpy_check, strict=True):
            ids, _, _ = await search_ids(client, base_name, vector, 10, exact=True)
            agreement.append(overlap_at_k(ids, expected, 10) or 0.0)
        exact_check = {
            "queries": len(agreement),
            "mean_overlap_qdrant_exact_vs_numpy": round(float(np.mean(agreement)), 4),
        }
        for m in config["sweep_m"]:
            name = base_name if m == base_m else await built(m, base_efc, f"m{m}_efc{base_efc}")
            sweeps.append(
                {
                    "sweep": "hnsw_m",
                    "parameter": "m",
                    "value": m,
                    **await measure(client, name, query_matrix, k=10, hnsw_ef=base_ef, concurrency=concurrency),
                    "build_s": next(b["build_s"] for b in builds if b["collection"] == name),
                }
            )
            if name != base_name:
                await client.delete_collection(name)
        for efc in config["sweep_ef_construct"]:
            name = base_name if efc == base_efc else await built(base_m, efc, f"m{base_m}_efc{efc}")
            sweeps.append(
                {
                    "sweep": "ef_construct",
                    "parameter": "ef_construct",
                    "value": efc,
                    **await measure(client, name, query_matrix, k=10, hnsw_ef=base_ef, concurrency=concurrency),
                    "build_s": next(b["build_s"] for b in builds if b["collection"] == name),
                }
            )
            if name != base_name:
                await client.delete_collection(name)
        for ef in config["sweep_hnsw_ef"]:
            sweeps.append(
                {
                    "sweep": "hnsw_ef",
                    "parameter": "hnsw_ef",
                    "value": ef,
                    **await measure(client, base_name, query_matrix, k=10, hnsw_ef=ef, concurrency=concurrency),
                }
            )
        candidate_rows = []
        for k in config["sweep_candidate_k"]:
            result = await measure(
                client, base_name, query_matrix, k=k, hnsw_ef=max(base_ef, k), concurrency=concurrency
            )
            candidate_rows.append(
                {
                    "sweep": "candidate_k",
                    "parameter": "k",
                    "value": k,
                    "ann_recall_at_10": result.get(f"ann_recall_at_{k}"),
                    "ann_recall_at_k": result.get(f"ann_recall_at_{k}"),
                    "p95_ms": result["p95_ms"],
                    "qps": result["qps"],
                    "queries": result["queries"],
                }
            )
        sweeps.extend(candidate_rows)
        filter_rows = []
        for selectivity in config["sweep_filter_selectivity"]:
            threshold = round(selectivity * 100)
            query_filter = models.Filter(must=[models.FieldCondition(key="bucket", range=models.Range(lt=threshold))])
            actual = float(np.mean(corpus.buckets < threshold))
            result = await measure(
                client,
                base_name,
                query_matrix,
                k=10,
                hnsw_ef=base_ef,
                query_filter=query_filter,
                concurrency=concurrency,
            )
            filter_rows.append(
                {
                    "sweep": "filter",
                    "parameter": "target_selectivity",
                    "value": selectivity,
                    "actual_selectivity": round(actual, 4),
                    "matching_points": int((corpus.buckets < threshold).sum()),
                    **result,
                }
            )
        sweeps.extend(filter_rows)
        quant_rows = []
        full = await measure(client, base_name, query_matrix, k=10, hnsw_ef=base_ef, concurrency=concurrency)
        base_build = next(b for b in builds if b["collection"] == base_name)
        quant_rows.append(
            {
                "variant": "float32",
                "oversampling": None,
                "rescore": None,
                **full,
                "disk_kb": base_build["disk_kb"],
                "qdrant_resident_delta_mb": base_build["qdrant_resident_delta_mb"],
            }
        )
        quant_name = await built(
            base_m,
            base_efc,
            f"m{base_m}_efc{base_efc}_int8",
            {"quantile": 0.99, "always_ram": True, "vectors_on_disk": config.get("quant_vectors_on_disk", True)},
        )
        quant_build = next(b for b in builds if b["collection"] == quant_name)
        for oversampling in config["quant_oversampling"]:
            for rescore in (False, True):
                params = models.QuantizationSearchParams(ignore=False, rescore=rescore, oversampling=oversampling)
                result = await measure(
                    client,
                    quant_name,
                    query_matrix,
                    k=10,
                    hnsw_ef=base_ef,
                    quantization=params,
                    concurrency=concurrency,
                )
                quant_rows.append(
                    {
                        "variant": "int8_scalar",
                        "oversampling": oversampling,
                        "rescore": rescore,
                        **result,
                        "disk_kb": quant_build["disk_kb"],
                        "qdrant_resident_delta_mb": quant_build["qdrant_resident_delta_mb"],
                    }
                )
        await client.delete_collection(quant_name)
        full_corpus = corpus
        corpus = Corpus(
            ids=real_ids,
            vectors=real,
            is_real=np.ones(len(real_ids), dtype=bool),
            buckets=full_corpus.buckets[: len(real_ids)],
            product_ids=list(real_ids),
        )
        real_only_name = await built(base_m, base_efc, "real_only", timeout_s=60)
        corpus = full_corpus
        real_info = next(b for b in builds if b["collection"] == real_only_name)
        aggregate = {
            "schema_version": 1,
            "run_type": "ann",
            "corpus": {
                "real_points": len(real_ids),
                "synthetic_points": synthetic,
                "synthetic_noise_sigma": config["synthetic_noise"],
                "synthetic_label": "Scaled synthetic corpus: real BGE vectors plus perturbed, re-normalised copies",
                "queries": len(query_matrix),
                "query_source": "benchmark text queries encoded with the production BGE query encoder",
            },
            "exact_reference_check": exact_check,
            "builds": builds,
            "sweeps": [s for s in sweeps if s.get("ann_recall_at_10") is not None or s["sweep"] == "candidate_k"],
            "quantization": quant_rows,
            "real_only_index": {
                "points": real_info["points"],
                "indexed_vectors": real_info["indexed_vectors"],
                "hnsw_ready": real_info["hnsw_ready"],
                "note": "Small real corpus; Qdrant may serve it by full scan when below indexing thresholds",
            },
            "transport_retries": RETRIES["count"],
            "interpretation": "ANN recall here is fidelity to exact vector search, not relevance to a recall notice.",
            "headline": {
                "base_ann_recall_at_10": full.get("ann_recall_at_10"),
                "base_p95_ms": full["p95_ms"],
                "points": len(corpus.ids),
            },
        }
        render_plots(run_dir, aggregate)
        run_dir.write_json("config.json", {**config, "label": label, "smoke": smoke})
        run_dir.write_json("aggregate.json", aggregate)
        run_dir.write_jsonl(
            "per_query.jsonl", [{"note": "ANN runs store aggregate rows only; queries listed in queries.jsonl"}]
        )
        run_dir.write_jsonl("queries.jsonl", [{"text": t} for t in texts])
        run_dir.write_jsonl("failures.jsonl", [b for b in builds if not b["hnsw_ready"]])
        render_generic(run_dir.path, aggregate, "ANN index benchmark")
        status = "partial" if smoke else "completed"
        run_dir.manifest(
            status,
            protocol="ann-v1",
            label=label,
            seed=config["seed"],
            dataset_hash=dataset_manifest["dataset_hash"],
            source_snapshot_hash=dataset_manifest["corpus_snapshot_hash"],
            corpus_fingerprint=stable_hash(sorted(real_ids)),
            index_settings=config["base"],
            qdrant_url_kind="local-docker",
            smoke=smoke,
        )
    except BaseException as error:
        run_dir.manifest("failed", label=label, error=f"{type(error).__name__}: {error}")
        raise
    finally:
        for name in created:
            if await client.collection_exists(name):
                await client.delete_collection(name)
        await client.close()
        runtime.shutdown()
    return str(run_dir.path)


def render_plots(run_dir: RunDirectory, aggregate: dict[str, Any]) -> None:
    sweeps = aggregate["sweeps"]
    points = aggregate["corpus"]["real_points"] + aggregate["corpus"]["synthetic_points"]
    n = aggregate["corpus"]["queries"]
    fig, ax = plt.subplots(figsize=(7, 4))
    for sweep in ("hnsw_m", "ef_construct", "hnsw_ef"):
        rows = [r for r in sweeps if r["sweep"] == sweep]
        if rows:
            ax.plot([r["p95_ms"] for r in rows], [r["ann_recall_at_10"] for r in rows], marker="o", label=sweep)
            for r in rows:
                ax.annotate(
                    str(r["value"]),
                    (r["p95_ms"], r["ann_recall_at_10"]),
                    textcoords="offset points",
                    xytext=(3, 3),
                    fontsize=7,
                )
    ax.set_xlabel("p95 query latency (ms, Qdrant round trip)")
    ax.set_ylabel("ANN recall@10 vs exact search")
    ax.set_title(f"HNSW fidelity vs latency ({points} points, n={n} queries)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(run_dir.plot_path("ann_recall_vs_p95.png"), dpi=140)
    plt.close(fig)
    rows = [r for r in sweeps if r["sweep"] == "filter"]
    if rows:
        fig, ax = plt.subplots(figsize=(6, 3.5))
        ax.plot(
            [r["actual_selectivity"] for r in rows],
            [r["ann_recall_at_10"] for r in rows],
            marker="o",
            color="#33405a",
            label="recall@10",
        )
        ax2 = ax.twinx()
        ax2.plot(
            [r["actual_selectivity"] for r in rows],
            [r["p95_ms"] for r in rows],
            marker="s",
            color="#d4511b",
            label="p95 ms",
        )
        ax.set_xlabel("Filter selectivity (fraction of points matching)")
        ax.set_ylabel("ANN recall@10 vs filtered exact")
        ax2.set_ylabel("p95 latency (ms)")
        ax.set_title(f"Filtered search ({points} points, n={n})")
        fig.tight_layout()
        fig.savefig(run_dir.plot_path("filter_selectivity.png"), dpi=140)
        plt.close(fig)
    quant = aggregate["quantization"]
    if quant:
        fig, ax = plt.subplots(figsize=(7, 4))
        for row in quant:
            label = (
                "float32" if row["variant"] == "float32" else f"int8 os={row['oversampling']} rescore={row['rescore']}"
            )
            ax.scatter(
                row["p95_ms"], row["ann_recall_at_10"], color="#33405a" if row["variant"] == "float32" else "#d4511b"
            )
            ax.annotate(
                label, (row["p95_ms"], row["ann_recall_at_10"]), textcoords="offset points", xytext=(3, 3), fontsize=7
            )
        ax.set_xlabel("p95 latency (ms)")
        ax.set_ylabel("recall@10 vs float32 exact")
        ax.set_title(f"Scalar INT8 quantization ({points} points, n={n})")
        fig.tight_layout()
        fig.savefig(run_dir.plot_path("quantization_pareto.png"), dpi=140)
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="research/configs/index_bench.yaml")
    parser.add_argument("--label", default="full")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    print(json.dumps({"run_dir": asyncio.run(run(load_config(args.config), args.label, args.smoke))}))


if __name__ == "__main__":
    main()
