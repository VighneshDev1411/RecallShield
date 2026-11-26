import hashlib
import sys
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_DIR = ROOT / "notebooks"

SETUP_MD = """## Setup

**Local (required path).** From the repository root run `make up` (PostgreSQL and Qdrant must be running), `make notebooks-setup`, then open this notebook with the *RecallShield (Python 3.12)* kernel. `make notebooks-smoke` and `make notebooks-run` execute every notebook from a fresh kernel and store executed copies under `artifacts/notebooks/<run_id>/`.

**Google Colab (optional portability).** Set `RECALLSHIELD_REPO` to a clone URL of this exact repository revision, run the setup cell, upload the frozen snapshot (`data/raw/<snapshot>/` and `data/manifests/`) and verify the checksums printed by notebook 01. Colab cannot reach the local PostgreSQL or Qdrant services, so notebooks 04–09 can only analyse imported run artifacts there and notebook 10 runs in artifact-only mode. Colab timings are never merged with local server benchmarks. Save `artifacts/` before the session ends."""

SETUP_CODE = """import os
import subprocess
import sys
from pathlib import Path

IN_COLAB = "google.colab" in sys.modules
if IN_COLAB:
    ROOT = Path("/content/RecallShield")
    if not ROOT.exists():
        subprocess.run(["git", "clone", os.environ["RECALLSHIELD_REPO"], str(ROOT)], check=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "research/requirements-notebooks.txt")], check=True)
else:
    ROOT = Path(os.environ.get("RECALLSHIELD_ROOT", Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd())).resolve()
os.chdir(ROOT)
for path in (ROOT / "backend", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from research import notebook_support as nbs

ctx = nbs.start(NOTEBOOK_NAME)
environment = nbs.environment_record(ctx)
print(ctx.profile, ctx.notebook_run_id, environment["device"], environment["hardware"]["summary"])"""

COMMON_IMPORTS = """import asyncio
import json

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["figure.dpi"] = 110
pd.set_option("display.max_colwidth", 80)"""


def notebook(name: str, title: str, cells: list[tuple[str, str]]) -> nbformat.NotebookNode:
    nb = nbformat.v4.new_notebook()
    nb.metadata["kernelspec"] = {
        "display_name": "RecallShield (Python 3.12)",
        "language": "python",
        "name": "recallshield",
    }
    nb.metadata["language_info"] = {"name": "python", "version": "3.12"}
    nb.cells.append(nbformat.v4.new_markdown_cell(f"# {title}"))
    nb.cells.append(nbformat.v4.new_markdown_cell(SETUP_MD))
    nb.cells.append(nbformat.v4.new_code_cell(f'NOTEBOOK_NAME = "{name}"\n' + SETUP_CODE))
    nb.cells.append(nbformat.v4.new_code_cell(COMMON_IMPORTS))
    for kind, source in cells:
        if kind == "md":
            nb.cells.append(nbformat.v4.new_markdown_cell(source.strip()))
        else:
            nb.cells.append(nbformat.v4.new_code_cell(source.strip()))
    for index, cell in enumerate(nb.cells):
        cell["id"] = hashlib.sha256(f"{name}:{index}".encode()).hexdigest()[:8]
    return nb


NB01 = [
    (
        "md",
        """## Research question
What is the actual coverage and quality of the CPSC recall data that RecallShield indexes?

## Method
Load the frozen snapshot through the production snapshot loader (checksums verified), parse every record with the production parser, and reconcile the counts with PostgreSQL. Report notice, product and image counts, time and category distributions, duplicate source hashes, missing brand/model/UPC fields, identifier extraction, image fetch failures and the benchmark split audit.

**Controls.** Same snapshot ID as the application import; no rows are removed silently — quarantined and excluded records are counted.

**Definitions.** A *notice* is one CPSC recall record; a *product* is one `Products[]` entry (or a flagged notice-level fallback). Missingness is the share of products whose field is empty after whitespace normalisation.""",
    ),
    (
        "code",
        """from sqlalchemy import func, literal_column, select

from app.config import get_settings
from app.db.models import Recall, RecallIdentifier, RecallImage, RecallProduct
from app.db.session import Database
from app.ingestion.parser import QuarantineError, parse_cpsc_record
from app.ingestion.snapshot import SnapshotStore
from research.common import load_config

config = load_config("research/configs/notebooks.yaml")
settings = get_settings()
store = SnapshotStore(settings)
snapshot = store.load(config["corpus_snapshot_id"])
manifest = snapshot.manifest
print(manifest["snapshot_id"], manifest["record_count"], manifest["snapshot_hash"][:16], manifest["coverage"]["complete"])""",
    ),
    (
        "code",
        """parsed = []
quarantined = []
for item in snapshot.records:
    try:
        parsed.append((item, parse_cpsc_record(item.record)))
    except QuarantineError as error:
        quarantined.append({"window": item.window_file, "index": item.index_in_window, "reason": str(error)})
rows = []
for item, record in parsed:
    raw_product = (item.record.get("Products") or [{}])[0]
    for product in record.products:
        rows.append({
            "source_id": record.source_id,
            "recall_date": pd.Timestamp(record.recall_date) if record.recall_date else pd.NaT,
            "source_hash": record.source_hash,
            "category": product.category or "(blank)",
            "structured_model_blank": not raw_product.get("Model", "").strip(),
            "product_description_blank": not product.description,
            "upc_blank": not item.record.get("ProductUPCs"),
            "manufacturer_blank": not record.details["manufacturers"],
            "images": len(record.images),
            "extracted_models": sum(1 for i in product.identifiers if i.kind == "model"),
            "gtins": sum(1 for i in product.identifiers if i.kind == "gtin"),
            "fallback_product": product.is_notice_fallback,
            "warnings": ",".join(record.warnings),
        })
products = pd.DataFrame(rows)
unique_ids = products["source_id"].nunique()
summary = pd.DataFrame([
    {"measure": "raw records in snapshot", "value": len(snapshot.records)},
    {"measure": "quarantined records", "value": len(quarantined)},
    {"measure": "unique RecallIDs", "value": unique_ids},
    {"measure": "duplicate RecallIDs collapsed", "value": len(parsed) - unique_ids},
    {"measure": "products", "value": len(products)},
    {"measure": "notice-level fallback products", "value": int(products["fallback_product"].sum())},
    {"measure": "official images listed", "value": int(products["images"].sum())},
    {"measure": "products with >=1 extracted model", "value": int((products["extracted_models"] > 0).sum())},
    {"measure": "products with >=1 UPC/GTIN", "value": int((products["gtins"] > 0).sum())},
])
nbs.save_table(ctx, summary, "coverage_table")
summary""",
    ),
    (
        "code",
        """async def sql_counts():
    error_code = func.split_part(RecallImage.fetch_error, literal_column("':'"), literal_column("1"))
    database = Database(settings)
    async with database.session() as session:
        counts = {
            "recalls": (await session.execute(select(func.count()).select_from(Recall))).scalar_one(),
            "active_products": (await session.execute(select(func.count()).where(RecallProduct.active.is_(True)))).scalar_one(),
            "identifiers_by_provenance": dict((await session.execute(select(RecallIdentifier.provenance, func.count()).group_by(RecallIdentifier.provenance))).all()),
            "images_by_fetch_status": dict((await session.execute(select(RecallImage.fetch_status, func.count()).group_by(RecallImage.fetch_status))).all()),
            "fetch_errors": dict((await session.execute(select(error_code, func.count()).where(RecallImage.fetch_status == "failed").group_by(error_code))).all()),
        }
    await database.dispose()
    return counts

sql = await sql_counts()
reconciliation = pd.DataFrame([
    {"source": "snapshot unique RecallIDs", "count": unique_ids},
    {"source": "PostgreSQL recalls", "count": sql["recalls"]},
    {"source": "difference", "count": unique_ids - sql["recalls"]},
])
print(json.dumps({k: v for k, v in sql.items() if k != "recalls"}, indent=1, default=str))
reconciliation""",
    ),
    (
        "md",
        """The difference row must be zero when the demo replay notice is present, or one while it is withheld (`make reset-replay`). Any other difference is an ingestion defect and fails the next cell.""",
    ),
    (
        "code",
        """withheld_allowed = 1
nbs.require(0 <= unique_ids - sql["recalls"] <= withheld_allowed, "Snapshot and SQL counts do not reconcile")
missing = pd.DataFrame({
    "field": ["Products.Model (structured)", "Products.Description", "ProductUPCs", "Manufacturers", "extracted model", "images"],
    "share_missing": [
        products["structured_model_blank"].mean(),
        products["product_description_blank"].mean(),
        products["upc_blank"].mean(),
        products["manufacturer_blank"].mean(),
        (products["extracted_models"] == 0).mean(),
        (products["images"] == 0).mean(),
    ],
})
fig, ax = plt.subplots(figsize=(7, 3.2))
ax.barh(missing["field"], missing["share_missing"], color="#33405a")
ax.set_xlabel("Share of products with field missing (fraction)")
ax.set_xlim(0, 1)
ax.set_title("Missingness in the frozen CPSC snapshot")
nbs.stamp(ax, manifest["snapshot_id"], len(products))
nbs.save_figure(ctx, fig, "missingness")
missing""",
    ),
    (
        "code",
        """annual = products.dropna(subset=["recall_date"]).groupby(products["recall_date"].dt.year)["source_id"].nunique()
fig, ax = plt.subplots(figsize=(6, 3))
ax.bar(annual.index.astype(str), annual.values, color="#33405a")
ax.set_ylabel("Recall notices (count)")
ax.set_xlabel("Recall year")
ax.set_title("Notices per year (partial final year)")
nbs.stamp(ax, manifest["snapshot_id"], int(annual.sum()))
nbs.save_figure(ctx, fig, "annual_counts")
categories = products["category"].value_counts().head(15)
fig, ax = plt.subplots(figsize=(7, 4))
ax.barh(categories.index[::-1], categories.values[::-1], color="#5f6f85")
ax.set_xlabel("Products (count)")
ax.set_title("Top 15 CPSC product types")
nbs.stamp(ax, manifest["snapshot_id"], len(products))
nbs.save_figure(ctx, fig, "category_distribution")
duplicates = products["source_hash"].duplicated().sum()
print("duplicate source hashes:", duplicates, "| blank category share:", round((products["category"] == "(blank)").mean(), 3))""",
    ),
    (
        "code",
        """dataset_manifest = json.loads((ROOT / "research/datasets/benchmark_v1_manifest.json").read_text())
queries = pd.read_json(ROOT / "research/datasets/benchmark_v1.jsonl", lines=True)
split_audit = queries.groupby(["split", "query_class"]).size().unstack(fill_value=0)
family_splits = queries.dropna(subset=["family"]).groupby("family")["split"].nunique()
nbs.require(int((family_splits > 1).sum()) == 0, "A manufacturer family crosses splits")
print("dataset hash", dataset_manifest["dataset_hash"][:16], "| families crossing splits:", int((family_splits > 1).sum()))
nbs.save_table(ctx, split_audit.reset_index(), "split_audit")
split_audit""",
    ),
    (
        "code",
        """sample = []
for item, record in parsed[:: max(1, len(parsed) // 5)][:5]:
    window = next(w for w in manifest["windows"] if w["file"] == item.window_file)
    sample.append({"source_id": record.source_id, "recall_number": record.recall_number, "title": record.title[:70], "official_url": record.source_url, "raw_file": item.window_file, "raw_sha256": window["sha256"][:16]})
pd.DataFrame(sample)""",
    ),
    (
        "md",
        """## Interpretation and limitations
* Structured `Products.Model` is almost always blank in the API output, so model numbers come from prose extraction and are unreviewed unless curated; this is the main data gap for decisive verification.
* Coverage is limited to the snapshot's monthly `RecallDate` windows; the manifest records every window and its checksum. Image fetch failures are listed, not dropped.
* No private inventory data is read by this notebook.

**Reproduce:** `make acquire` (or restore `data/raw` + `data/manifests`), `make ingest`, then `make notebooks-smoke`.""",
    ),
]

NB02 = [
    (
        "md",
        """## Research question
Which dense embedding model gives the best retrieval quality and resource trade-off for recall products?

## Method
Encode the same product retrieval texts (the production text builder) with the production encoder **BAAI/bge-small-en-v1.5** and the alternative **intfloat/e5-small-v2**, both at pinned revisions and with each model's documented formatting (BGE query instruction; E5 `query:` / `passage:` prefixes; L2 normalisation). Rank by exact cosine similarity with NumPy and compute strict Recall@K, MRR@10 and NDCG@10 (section 20 definitions) on text queries.

$$\\mathrm{MRR@10} = \\frac{1}{|Q|}\\sum_q \\frac{1}{\\mathrm{rank}_q} \\qquad \\mathrm{NDCG@K}=\\frac{\\sum_{i\\le K}(2^{g_i}-1)/\\log_2(i+1)}{\\mathrm{IDCG@K}}$$

**Controls.** Identical corpus, queries, split and K. The model decision is made on validation; the held-out test result is reported only after the decision is frozen.""",
    ),
    (
        "code",
        """import time

from sentence_transformers import SentenceTransformer
from sqlalchemy import select

from app.config import get_settings
from app.db.models import RecallProduct
from app.db.session import Database
from research.evaluate import load_dataset
from research.metrics import bootstrap_ci, mean_defined, query_metrics

settings = get_settings()
queries, _, dataset_manifest = load_dataset("benchmark_v1")
text_queries = [q for q in queries if q["modality"] == "text" and q["relevant_product_ids"] and q["split"] in ("validation", "test")]
text_queries = text_queries[: ctx.budget("max_queries")]

async def load_documents():
    database = Database(settings)
    async with database.session() as session:
        rows = (await session.execute(select(RecallProduct.id, RecallProduct.retrieval_text).where(RecallProduct.active.is_(True)).order_by(RecallProduct.id))).all()
    await database.dispose()
    return [(str(r[0]), r[1]) for r in rows]

documents = await load_documents()
needed = {pid for q in text_queries for pid in q["relevant_product_ids"]}
rng = np.random.default_rng(ctx.seed)
others = [d for d in documents if d[0] not in needed]
limit = max(ctx.budget("max_documents") - len(needed), 0)
chosen = [d for d in documents if d[0] in needed] + [others[i] for i in rng.permutation(len(others))[:limit]]
doc_ids = [d[0] for d in chosen]
doc_texts = [d[1] for d in chosen]
print(len(doc_ids), "documents;", len(text_queries), "queries; corpus subset" if len(doc_ids) < len(documents) else "full corpus")""",
    ),
    (
        "code",
        """MODELS = {
    "bge-small-en-v1.5": {"name": settings.dense_model, "revision": settings.dense_model_revision, "query": settings.dense_query_instruction, "passage": ""},
    "e5-small-v2": {"name": ctx.budget("alternative_model"), "revision": ctx.budget("alternative_revision"), "query": "query: ", "passage": "passage: "},
}
results = {}
for label, spec in MODELS.items():
    started = time.perf_counter()
    model = SentenceTransformer(spec["name"], revision=spec["revision"], device=nbs.select_device(), cache_folder=str(settings.model_cache_dir / "sentence-transformers"))
    model.max_seq_length = 512
    cold_s = time.perf_counter() - started
    started = time.perf_counter()
    doc_vectors = model.encode([spec["passage"] + t for t in doc_texts], batch_size=32, normalize_embeddings=True, convert_to_numpy=True)
    doc_ms = (time.perf_counter() - started) * 1000 / len(doc_texts)
    started = time.perf_counter()
    query_vectors = model.encode([spec["query"] + q["query_text"] for q in text_queries], batch_size=32, normalize_embeddings=True, convert_to_numpy=True)
    query_ms = (time.perf_counter() - started) * 1000 / len(text_queries)
    scores = query_vectors @ doc_vectors.T
    per_query = []
    for query, row in zip(text_queries, scores, strict=True):
        order = np.lexsort((np.array(doc_ids), -row))[:20]
        ranked = [doc_ids[i] for i in order]
        per_query.append({"query_id": query["query_id"], "split": query["split"], "group": query["product_group_id"], **query_metrics(ranked, query["relevant_product_ids"])})
    cache = settings.model_cache_dir / "sentence-transformers"
    size_mb = sum(p.stat().st_size for p in cache.rglob("*") if p.is_file() and spec["name"].split("/")[-1] in str(p)) / 1e6
    results[label] = {"per_query": pd.DataFrame(per_query), "cold_load_s": cold_s, "doc_encode_ms": doc_ms, "query_encode_ms": query_ms, "dimension": doc_vectors.shape[1], "model_files_mb": size_mb}
    del model
pd.DataFrame([{"model": k, "dimension": v["dimension"], "cold_load_s": round(v["cold_load_s"], 2), "doc_encode_ms_per_text": round(v["doc_encode_ms"], 2), "query_encode_ms_per_text": round(v["query_encode_ms"], 2), "float32_storage_mb_per_100k": round(v["dimension"] * 4 * 100_000 / 1e6, 1), "model_files_mb": round(v["model_files_mb"], 1)} for k, v in results.items()])""",
    ),
    (
        "code",
        """def metric_table(split):
    rows = []
    for label, result in results.items():
        frame = result["per_query"][result["per_query"]["split"] == split]
        row = {"model": label, "split": split, "n": len(frame)}
        for metric in ("recall@1", "recall@5", "recall@10", "mrr@10", "ndcg@10"):
            row[metric] = mean_defined(frame[metric].tolist())
        grouped = frame.groupby("group")["recall@10"].apply(list).to_dict()
        row["recall@10_ci"] = bootstrap_ci(grouped)
        rows.append(row)
    return pd.DataFrame(rows)

validation = metric_table("validation")
best = validation.sort_values(["recall@10", "mrr@10"], ascending=False).iloc[0]["model"]
bge_val = validation.set_index("model").loc["bge-small-en-v1.5"]
alt_val = validation.set_index("model").loc["e5-small-v2"]
switch = best != "bge-small-en-v1.5" and alt_val["recall@10_ci"] is not None and bge_val["recall@10_ci"] is not None and alt_val["recall@10_ci"][0] > bge_val["recall@10_ci"][1]
decision = "switch to e5-small-v2" if switch else "keep bge-small-en-v1.5 (production default)"
print("Validation decision:", decision)
nbs.save_table(ctx, validation, "validation_metrics")
validation""",
    ),
    (
        "code",
        """test = metric_table("test")
nbs.save_table(ctx, test, "test_metrics")
fig, ax = plt.subplots(figsize=(6, 3))
positions = np.arange(len(test))
ax.bar(positions, test["recall@10"], color=["#33405a", "#d4511b"])
ax.set_xticks(positions, test["model"])
ax.set_ylabel("Recall@10 (fraction)")
ax.set_ylim(0, 1)
ax.set_title("Held-out test Recall@10 (exact cosine search)")
nbs.stamp(ax, ctx.notebook_run_id, int(test["n"].iloc[0]), f"{len(doc_ids)} documents")
nbs.save_figure(ctx, fig, "test_recall_at_10")
test""",
    ),
    (
        "md",
        """## Interpretation and limitations
The production default changes only if validation shows the alternative ahead with non-overlapping bootstrap intervals; otherwise differences are reported as inconclusive. Text queries are synthetic paraphrases of notice text, which favours lexical overlap. Encoding latency is measured on this machine's CPU in a notebook process and is not comparable with server benchmarks. In smoke mode the corpus is a subset that always contains the relevant products, which inflates absolute scores.""",
    ),
]

NB03 = [
    (
        "md",
        """## Research question
How do cosine similarity, dot product and Euclidean distance affect ranking of the frozen BGE embeddings?

## Theory
For unit vectors $\\|a\\|=\\|b\\|=1$: $\\;a\\cdot b = \\cos(a,b)$ and $\\|a-b\\|^2 = 2 - 2\\cos(a,b)$, so all three metrics produce the same ranking (Euclidean ascending, the others descending). For un-normalised vectors the dot product also rewards vector length and can reorder results. Cosine is undefined for a zero vector; the production encoders reject zero or non-finite vectors instead of normalising them.

**Controls.** Same queries, documents and exact search; ties broken by product ID.""",
    ),
    (
        "code",
        """from qdrant_client import AsyncQdrantClient, models
from sentence_transformers import SentenceTransformer
from sqlalchemy import select

from app.config import get_settings
from app.container import make_qdrant_client
from app.db.models import RecallProduct
from app.db.session import Database
from app.embeddings.encoders import EncoderError, l2_normalize
from research.evaluate import load_dataset
from research.metrics import mean_defined, overlap_at_k, query_metrics

settings = get_settings()
queries, _, _ = load_dataset("benchmark_v1")
text_queries = [q for q in queries if q["modality"] == "text" and q["relevant_product_ids"]][: ctx.budget("max_queries")]

async def load_documents():
    database = Database(settings)
    async with database.session() as session:
        rows = (await session.execute(select(RecallProduct.id, RecallProduct.retrieval_text).where(RecallProduct.active.is_(True)).order_by(RecallProduct.id))).all()
    await database.dispose()
    return [(str(r[0]), r[1]) for r in rows]

documents = await load_documents()
needed = {pid for q in text_queries for pid in q["relevant_product_ids"]}
documents = [d for d in documents if d[0] in needed] + [d for d in documents if d[0] not in needed][: ctx.budget("max_documents")]
doc_ids = np.array([d[0] for d in documents])
model = SentenceTransformer(settings.dense_model, revision=settings.dense_model_revision, device="cpu", cache_folder=str(settings.model_cache_dir / "sentence-transformers"))
raw_docs = model.encode([d[1] for d in documents], normalize_embeddings=False, convert_to_numpy=True)
raw_queries = model.encode([settings.dense_query_instruction + q["query_text"] for q in text_queries], normalize_embeddings=False, convert_to_numpy=True)
unit_docs, unit_queries = l2_normalize(raw_docs), l2_normalize(raw_queries)
print(raw_docs.shape, "raw norm range", np.linalg.norm(raw_docs, axis=1).min().round(4), np.linalg.norm(raw_docs, axis=1).max().round(4))""",
    ),
    (
        "code",
        """def rank(scores, ascending=False):
    keyed = scores if ascending else -scores
    return [list(doc_ids[np.lexsort((doc_ids, row))][:20]) for row in keyed]

variants = {
    "cosine (unit)": rank(unit_queries @ unit_docs.T),
    "dot (unit)": rank(unit_queries @ unit_docs.T),
    "euclidean (unit)": rank(np.linalg.norm(unit_queries[:, None, :] - unit_docs[None, :, :], axis=2), ascending=True),
    "dot (raw)": rank(raw_queries @ raw_docs.T),
    "euclidean (raw)": rank(np.linalg.norm(raw_queries[:, None, :] - raw_docs[None, :, :], axis=2), ascending=True),
}
cosine_ranked = variants["cosine (unit)"]
rows = []
for name, ranked in variants.items():
    metrics = [query_metrics(r, q["relevant_product_ids"]) for r, q in zip(ranked, text_queries, strict=True)]
    rows.append({"metric": name, "n": len(text_queries), "top10_overlap_with_cosine": round(float(np.mean([overlap_at_k(a, b, 10) for a, b in zip(ranked, cosine_ranked, strict=True)])), 4), "recall@10": mean_defined([m["recall@10"] for m in metrics]), "mrr@10": mean_defined([m["mrr@10"] for m in metrics])})
comparison = pd.DataFrame(rows)
nbs.save_table(ctx, comparison, "metric_comparison")
comparison""",
    ),
    (
        "code",
        """cos = unit_queries @ unit_docs.T
squared_l2 = np.square(np.linalg.norm(unit_queries[:, None, :] - unit_docs[None, :, :], axis=2))
identity_error = float(np.abs(squared_l2 - (2 - 2 * cos)).max())
nbs.require(identity_error < 1e-4, f"Identity ||a-b||^2 = 2 - 2cos violated: {identity_error}")
nbs.require(comparison.set_index("metric").loc["euclidean (unit)", "top10_overlap_with_cosine"] > 0.999, "Unit-vector Euclidean ranking differs from cosine")
try:
    l2_normalize(np.zeros((1, 384), dtype=np.float32))
    zero_handling = "normalised (unexpected)"
except EncoderError as error:
    zero_handling = f"rejected: {error}"
print("max |squared L2 - (2 - 2cos)| =", identity_error, "| zero vector:", zero_handling)
fig, ax = plt.subplots(figsize=(6, 3))
ax.hist(cos.ravel(), bins=60, color="#33405a")
ax.set_xlabel("Cosine similarity (query vs document)")
ax.set_ylabel("Pairs (count)")
ax.set_title("Similarity distribution, BGE unit vectors")
nbs.stamp(ax, ctx.notebook_run_id, cos.size)
nbs.save_figure(ctx, fig, "cosine_distribution")""",
    ),
    (
        "code",
        """async def qdrant_fixture():
    client = make_qdrant_client(settings)
    orders = {}
    for distance in (models.Distance.COSINE, models.Distance.DOT, models.Distance.EUCLID):
        name = f"nb03_fixture_{distance.value.lower()}_{ctx.notebook_run_id[-6:]}"
        await client.create_collection(name, vectors_config=models.VectorParams(size=unit_docs.shape[1], distance=distance))
        await client.upsert(name, points=models.Batch(ids=list(range(len(doc_ids))), vectors=unit_docs.tolist()), wait=True)
        result = []
        for vector in unit_queries[:10]:
            response = await client.query_points(name, query=vector.tolist(), limit=10, search_params=models.SearchParams(exact=True))
            result.append([doc_ids[p.id] for p in response.points])
        orders[distance.value] = result
        await client.delete_collection(name)
    await client.close()
    return orders

orders = await qdrant_fixture()
agreement = {k: float(np.mean([overlap_at_k(a, b, 10) for a, b in zip(v, cosine_ranked[:10], strict=True)])) for k, v in orders.items()}
nbs.require(all(value > 0.99 for value in agreement.values()), f"Qdrant fixture disagrees with NumPy: {agreement}")
agreement""",
    ),
    (
        "md",
        """## Interpretation and limitations
With unit-normalised vectors the three metrics give equivalent rankings (up to floating-point ties), so they are not three separate accuracy gains; only the raw dot product can differ because it rewards vector length. Cosine on normalised vectors is therefore the production choice. The Qdrant fixture is a small exact-search check, not a performance benchmark.""",
    ),
]

NB04 = [
    (
        "md",
        """## Research question
When do exact, lexical, semantic and hybrid retrieval succeed or fail?

## Method
Run baselines **B0** (exact identifier SQL lookup), **B1** (BM25 sparse), **B2** (BGE dense) and **B4** (uniform dense+sparse RRF) from section 20 through the production search service and Qdrant adapters. Fusion score: $s(d) = \\sum_c w_c / (60 + r_c(d))$ with uniform $w_c$ for B4.

**Controls.** Same queries and candidate depth (60) for every vector channel; unsupported inputs (for example B0 on text-only queries) are counted, never silently skipped; all-query and modality-eligible results are reported separately.""",
    ),
    (
        "code",
        """from app.container import build_container
from research.evaluate import STRATEGIES, ImageCache, load_dataset, run_method, summarize, supports

queries, _, dataset_manifest = load_dataset("benchmark_v1")
split = "test"
selected = [q for q in queries if q["split"] == split and q["modality"] in ("text", "identifier", "identifier+text") and q["query_class"] != "same_image"]
positives = [q for q in selected if q["relevant_product_ids"]][: ctx.budget("max_queries")]
no_match = [q for q in selected if q["query_class"] == "no_match"][:10]
container = build_container()
await container.runtime.load_all_async(("dense", "sparse"))
images = ImageCache(container.settings.image_dir)
methods = [s for s in STRATEGIES if s[0] in ("B0", "B1", "B2", "B4")]
outcomes = {}
for method, strategy, label in methods:
    outcomes[method] = await run_method(container, positives + no_match, method, strategy, images, repetitions=ctx.budget("repetitions"))
table = pd.DataFrame([{**{k: v for k, v in summarize(m, l, s.value, positives, outcomes[m], subset).items() if k in ("id", "subset", "n_eligible", "n_unsupported", "n_failed")}, **summarize(m, l, s.value, positives, outcomes[m], subset)["metrics"], "p95_ms": (summarize(m, l, s.value, positives, outcomes[m], subset)["latency_ms"] or {}).get("p95")} for m, s, l in methods for subset in ("all_queries", "supported")])
nbs.save_table(ctx, table, "baseline_metrics")
table""",
    ),
    (
        "code",
        """by_class = []
for method, strategy, label in methods:
    first = {o.query_id: o for o in outcomes[method] if o.repetition == 0}
    for query_class in sorted({q["query_class"] for q in positives}):
        subset = [q for q in positives if q["query_class"] == query_class]
        supported = [first[q["query_id"]] for q in subset if not first[q["query_id"]].unsupported]
        by_class.append({"method": method, "query_class": query_class, "n": len(subset), "supported": len(supported), "recall@10": np.mean([o.metrics["recall@10"] for o in supported]) if supported else np.nan})
by_class = pd.DataFrame(by_class).pivot(index="query_class", columns="method", values="recall@10")
nbs.save_table(ctx, by_class.reset_index(), "recall_by_class")
fig, ax = plt.subplots(figsize=(7, 3.5))
data = [[o.latency_ms for o in outcomes[m] if not o.unsupported and not o.failed] for m, _, _ in methods]
ax.boxplot(data, tick_labels=[m for m, _, _ in methods], showfliers=False)
ax.set_ylabel("End-to-end latency (ms, in-process)")
ax.set_title("Latency distribution by baseline")
nbs.stamp(ax, ctx.notebook_run_id, sum(len(d) for d in data), "includes encoding, Qdrant/SQL, fusion, verification")
nbs.save_figure(ctx, fig, "latency_boxplot")
by_class""",
    ),
    (
        "code",
        """from app.retrieval.planner import Strategy
from research.evaluate import build_search_query

examples = [q for q in positives if q["query_class"] in ("misspelling", "partial_model", "exact_model")][:3]
rows = []
for query in examples:
    outcome = await container.search.search(build_search_query(query, Strategy.FIXED_TEXT_RRF, images))
    for position, ranked in enumerate(outcome.ranked[:5], start=1):
        rows.append({"query_id": query["query_id"], "class": query["query_class"], "query": query["query_text"] or json.dumps(query["confirmed"]), "position": position, "relevant": query["relevant_product_ids"].get(ranked.candidate.product_id, 0), "dense_rank": ranked.candidate.channel_ranks.get("dense"), "sparse_rank": ranked.candidate.channel_ranks.get("sparse"), "rrf": round(ranked.candidate.fusion_score, 5), "title": ranked.hydrated.product.name[:50] if ranked.hydrated else None})
await container.close()
pd.DataFrame(rows)""",
    ),
    (
        "md",
        """## Interpretation and limitations
B0 is only defined for identifier queries and is not presented as BM25 or semantic retrieval; its all-query score counts unsupported queries as empty results. Misspellings hurt BM25 more than dense retrieval, while exact identifiers favour lexical and SQL lookups. Synthetic paraphrases overlap with notice wording, inflating lexical scores; real user phrasing is expected to be harder.""",
    ),
]

NB05 = [
    (
        "md",
        """## Research question
Do image signals improve retrieval for visually described or ambiguous products?

## Method
CLIP ViT-B/32 image embeddings for official notice images (one point per image) are searched with a *different* official image of the same notice as the query, excluding the query image's own point. Image hits convert to products by maximum similarity per product; notice-shared images expand to the notice's products (traced). Compare **B3** (image only), **B2** (dense text), **B4** (dense+sparse) and **B5** (uniform multimodal RRF) on image-bearing queries; same-image tests are reported separately.

**Controls.** Identical query set per comparison; no CLIP-text-to-image mixing with BGE; no claim that visual similarity establishes recall eligibility.""",
    ),
    (
        "code",
        """from sqlalchemy import func, select

from app.container import build_container
from app.db.models import RecallImage
from research.evaluate import STRATEGIES, ImageCache, load_dataset, run_method, summarize

queries, _, _ = load_dataset("benchmark_v1")
image_queries = [q for q in queries if q["split"] == "test" and q["query_class"] in ("photo_only", "photo_text")][: ctx.budget("max_queries")]
same_image = [q for q in queries if q["split"] == "test" and q["query_class"] == "same_image"][: ctx.budget("max_queries")]
container = build_container()
await container.runtime.load_all_async()
images = ImageCache(container.settings.image_dir)
methods = [s for s in STRATEGIES if s[0] in ("B2", "B3", "B4", "B5", "P2")]
outcomes = {m: await run_method(container, image_queries, m, s, images, repetitions=1) for m, s, _ in methods}
rows = []
for modality in ("image", "image+text"):
    subset = [q for q in image_queries if q["modality"] == modality]
    for method, strategy, label in methods:
        summary = summarize(method, label, strategy.value, subset, outcomes[method], "supported")
        rows.append({"modality": modality, "method": method, "n": summary["n_eligible"], "unsupported": summary["n_unsupported"], **summary["metrics"]})
modality_table = pd.DataFrame(rows)
nbs.save_table(ctx, modality_table, "modality_metrics")
modality_table""",
    ),
    (
        "code",
        """same = await run_method(container, same_image, "B3-same", dict((m, s) for m, s, _ in STRATEGIES)["B3"], images, repetitions=1)
same_recall_at_1 = float(np.mean([o.metrics["recall@1"] for o in same])) if same else None
async def image_coverage():
    async with container.database.session() as session:
        return dict((await session.execute(select(RecallImage.fetch_status, func.count()).where(RecallImage.active.is_(True)).group_by(RecallImage.fetch_status))).all())
coverage = await image_coverage()
print("same-image Recall@1 (not a claim):", same_recall_at_1, "| image fetch status:", coverage)
pivot = modality_table.pivot(index="method", columns="modality", values="recall@10")
fig, ax = plt.subplots(figsize=(6, 3.2))
pivot.plot.bar(ax=ax, color=["#33405a", "#d4511b"])
ax.set_ylabel("Recall@10 (fraction)")
ax.set_ylim(0, 1)
ax.set_title("Alternate-official-image queries")
nbs.stamp(ax, ctx.notebook_run_id, len(image_queries))
nbs.save_figure(ctx, fig, "modality_recall")""",
    ),
    (
        "code",
        """from app.retrieval.planner import Strategy
from research.evaluate import build_search_query

hard = [q for q in queries if q["query_class"] == "confusing_variant"]
rows = []
for query in hard:
    outcome = await container.search.search(build_search_query(query, Strategy.ADAPTIVE_FULL, images))
    ranked = outcome.product_ids()
    for negative in query["hard_negative_ids"]:
        status = next((r.verification.status.value for r in outcome.ranked if r.candidate.product_id == negative), None)
        rows.append({"query_id": query["query_id"], "confirmed_model": query["confirmed"].get("model"), "relevant_rank": next((i + 1 for i, p in enumerate(ranked) if p in query["relevant_product_ids"]), None), "hard_negative_rank": ranked.index(negative) + 1 if negative in ranked else None, "hard_negative_status": status})
await container.close()
pd.DataFrame(rows)""",
    ),
    (
        "md",
        """## Interpretation and limitations
Query photos are other official images from the same notice, not independently captured consumer photos, so absolute image scores are optimistic and image coverage is limited to notices with at least two fetched images. Same-image Recall@1 only checks indexing correctness. Hard negatives with the same brand but a different confirmed model are expected to appear lower and as `IDENTIFIER_CONFLICT` when reviewed rules exist; visual similarity never upgrades a status.""",
    ),
]

NB06 = [
    (
        "md",
        """## Research question
What is the speed, memory and ANN-fidelity trade-off of Qdrant HNSW settings?

## Method
Section 21 protocol on an isolated local Qdrant server: real BGE product vectors plus a clearly labelled scaled synthetic corpus (perturbed, re-normalised copies) so that HNSW is actually built. Exact search (`exact=True`, checked against NumPy) is the reference.

$$\\text{ANN recall@}K = \\frac{|\\text{approx}_K \\cap \\text{exact}_K|}{|\\text{exact}_K|}$$

Sweeps change one factor at a time: `m` ∈ {8,16,32}, `ef_construct` ∈ {64,100,200}, `hnsw_ef` ∈ {32,64,128,256}, candidate K, and filter selectivity (1/10/50 %).

**Interpretation rule.** ANN fidelity to exact vector search is not semantic relevance to a recall.""",
    ),
    (
        "code",
        """from research import index_bench
from research.common import load_config

if ctx.budget("run_bounded_experiments"):
    bounded_config = load_config("research/configs/index_bench.yaml")
    bounded_config["smoke_synthetic_points"] = ctx.budget("synthetic_points")
    bounded_path = await index_bench.run(bounded_config, f"nb06-{ctx.profile}", smoke=True)
    bounded = nbs.load_run(bounded_path.split("/")[-1])
    print("bounded run", bounded["run_id"], bounded["manifest"]["status"])
try:
    analysed = nbs.latest_run("ann")
except nbs.MissingRunError:
    if ctx.budget("require_full_runs"):
        raise
    analysed = bounded
analysed = nbs.load_run(analysed["run_id"])
aggregate = analysed["aggregate"]
print("analysing", analysed["run_id"], analysed["manifest"]["status"], aggregate["corpus"])""",
    ),
    (
        "code",
        """sweeps = pd.DataFrame(aggregate["sweeps"])
builds = pd.DataFrame(aggregate["builds"])
hnsw_builds = builds[builds["tag"] != "real_only"]
nbs.require(bool(hnsw_builds["hnsw_ready"].all()), "A benchmark collection was not HNSW-indexed; refusing to report it as HNSW")
print("real-only collection (reported separately):", aggregate.get("real_only_index"))
fig, ax = plt.subplots(figsize=(7, 4))
for sweep, frame in sweeps[sweeps["sweep"].isin(["hnsw_m", "ef_construct", "hnsw_ef"])].groupby("sweep"):
    ax.plot(frame["p95_ms"], frame["ann_recall_at_10"], marker="o", label=sweep)
    for _, row in frame.iterrows():
        ax.annotate(str(row["value"]), (row["p95_ms"], row["ann_recall_at_10"]), fontsize=7)
ax.set_xlabel("p95 query latency (ms, Qdrant round trip)")
ax.set_ylabel("ANN recall@10 vs exact")
ax.set_title("HNSW sweeps (fidelity, not relevance)")
ax.legend()
nbs.stamp(ax, analysed["run_id"], aggregate["corpus"]["queries"], f"{aggregate['corpus']['real_points'] + aggregate['corpus']['synthetic_points']} points")
nbs.save_figure(ctx, fig, "ann_recall_vs_p95")
sweeps[["sweep", "value", "ann_recall_at_10", "p95_ms", "qps", "boundary_ties"]]""",
    ),
    (
        "code",
        """fig, axes = plt.subplots(1, 2, figsize=(10, 3.3))
build_rows = builds[builds["tag"].str.match(r"m\\d+_efc\\d+$")]
axes[0].bar(build_rows["tag"], build_rows["build_s"], color="#33405a")
axes[0].set_ylabel("Build time incl. upload (s)")
axes[0].tick_params(axis="x", rotation=30)
axes[0].set_title("Index build cost")
filters = sweeps[sweeps["sweep"] == "filter"]
axes[1].plot(filters["actual_selectivity"], filters["ann_recall_at_10"], marker="o", color="#33405a")
axes[1].set_xlabel("Actual filter selectivity (fraction)")
axes[1].set_ylabel("ANN recall@10 vs filtered exact")
axes[1].set_title("Filtered search")
nbs.stamp(axes[1], analysed["run_id"], aggregate["corpus"]["queries"])
nbs.save_figure(ctx, fig, "build_and_filters")
builds[["tag", "points", "indexed_vectors", "segments", "build_s", "disk_kb", "qdrant_resident_delta_mb"]]""",
    ),
    (
        "md",
        """## Interpretation and limitations
Larger `m`/`ef_construct` cost build time and memory; `hnsw_ef` trades query latency for fidelity. Disk usage comes from `du` inside the Qdrant container and resident memory is a process-wide delta from Qdrant's `/metrics` endpoint, so both are approximate. The synthetic corpus is denser than real data; small real corpora may be served by plain search below Qdrant's indexing threshold, which is why the scaled corpus is used and labelled.""",
    ),
]

NB07 = [
    (
        "md",
        """## Research question
Can scalar INT8 quantization reduce resource usage without unacceptable quality loss?

## Method
A bounded, controlled experiment on the local Qdrant server with identical vectors and queries: a float32 HNSW collection versus a scalar INT8 collection (quantile 0.99, quantized vectors in RAM, original vectors kept on disk). Search is repeated with oversampling ∈ {1, 2, 4} and rescoring on/off. Measured: fidelity to float32 exact search, strict relevance on the real product corpus, p95 latency, disk and resident memory.

$$q(x) = \\mathrm{round}\\left(\\frac{x - \\min}{\\max - \\min}\\cdot 255\\right)$$

**Controls.** Same HNSW parameters (`m=16`, `ef_construct=100`, `hnsw_ef=64`), same queries, same server. Production quantization remains disabled; this is research only.""",
    ),
    (
        "code",
        """import uuid

from qdrant_client import AsyncQdrantClient, models

from app.config import get_settings
from app.container import make_qdrant_client
from app.embeddings.runtime import EncoderRuntime
from research import index_bench
from research.evaluate import load_dataset
from research.metrics import mean_defined, query_metrics

settings = get_settings()
client = make_qdrant_client(settings, timeout=120)
runtime = EncoderRuntime(settings=settings)
await runtime.load_all_async(("dense",))
queries, _, _ = load_dataset("benchmark_v1")
text_queries = [q for q in queries if q["modality"] == "text" and q["relevant_product_ids"]][: ctx.budget("quant_queries")]
query_matrix = await index_bench.query_vectors(runtime, [q["query_text"] for q in text_queries])
real_ids, real = await index_bench.real_vectors(client)
scaled = index_bench.scaled_corpus(real_ids, real, ctx.budget("synthetic_points"), 0.035, ctx.seed)
real_only = index_bench.Corpus(real_ids, real, np.ones(len(real_ids), dtype=bool), np.zeros(len(real_ids), dtype=int), list(real_ids))
suffix = uuid.uuid4().hex[:6]
print(len(scaled.ids), "scaled points;", len(real_ids), "real points;", len(text_queries), "queries")""",
    ),
    (
        "code",
        """async def experiment(corpus, tag, timeout_s):
    rows = []
    float_name = f"nb07_{suffix}_{tag}_float"
    int8_name = f"nb07_{suffix}_{tag}_int8"
    before = await index_bench.qdrant_memory_bytes(settings.qdrant_url)
    float_info = await index_bench.build_collection(client, float_name, corpus, m=16, ef_construct=100, timeout_s=timeout_s)
    middle = await index_bench.qdrant_memory_bytes(settings.qdrant_url)
    int8_info = await index_bench.build_collection(client, int8_name, corpus, m=16, ef_construct=100, quantization={"quantile": 0.99, "always_ram": True, "vectors_on_disk": True}, timeout_s=timeout_s)
    after = await index_bench.qdrant_memory_bytes(settings.qdrant_url)
    configs = [("float32", float_name, None, None, None)] + [("int8", int8_name, o, r, models.QuantizationSearchParams(rescore=r, oversampling=o)) for o in (1.0, 2.0, 4.0) for r in (False, True)]
    for variant, name, oversampling, rescore, params in configs:
        fidelity = await index_bench.measure(client, name, query_matrix, k=10, hnsw_ef=64, quantization=params)
        relevance = []
        for vector, query in zip(query_matrix, text_queries, strict=True):
            ids, _, _ = await index_bench.search_ids(client, name, vector, 10, exact=False, hnsw_ef=64, quantization=params)
            relevance.append(query_metrics(ids, query["relevant_product_ids"])["recall@10"])
        info = float_info if variant == "float32" else int8_info
        memory = (middle["resident"] - before["resident"]) if variant == "float32" else (after["resident"] - middle["resident"])
        rows.append({"corpus": tag, "variant": variant, "oversampling": oversampling, "rescore": rescore, "ann_recall@10": fidelity["ann_recall_at_10"], "relevance_recall@10": mean_defined(relevance) if tag == "real" else None, "p95_ms": fidelity["p95_ms"], "qps": fidelity["qps"], "disk_kb": info["disk_kb"], "resident_delta_mb": round(memory / 1e6, 1) if memory is not None else None, "hnsw_ready": info["hnsw_ready"]})
    for name in (float_name, int8_name):
        await client.delete_collection(name)
    return rows

results = pd.DataFrame(await experiment(scaled, "scaled", 900) + await experiment(real_only, "real", 60))
await client.close()
runtime.shutdown()
nbs.save_table(ctx, results, "quantization_results")
results""",
    ),
    (
        "code",
        """scaled_rows = results[results["corpus"] == "scaled"]
fig, ax = plt.subplots(figsize=(7, 4))
for _, row in scaled_rows.iterrows():
    label = "float32" if row["variant"] == "float32" else f"int8 os={row['oversampling']} rescore={row['rescore']}"
    ax.scatter(row["p95_ms"], row["ann_recall@10"], color="#33405a" if row["variant"] == "float32" else "#d4511b")
    ax.annotate(label, (row["p95_ms"], row["ann_recall@10"]), fontsize=7)
ax.set_xlabel("p95 latency (ms)")
ax.set_ylabel("Recall@10 vs float32 exact search")
ax.set_title("Quality-cost Pareto view (scaled corpus)")
nbs.stamp(ax, ctx.notebook_run_id, len(text_queries), f"{len(scaled.ids)} points; disk/memory in table")
nbs.save_figure(ctx, fig, "quantization_pareto")
nbs.require(bool(results[results["corpus"] == "scaled"]["hnsw_ready"].all()), "A scaled quantization collection was not indexed; results would not be measured HNSW")
results["search_path"] = np.where(results["hnsw_ready"], "hnsw", "full_scan_below_indexing_threshold")
results[["corpus", "variant", "oversampling", "rescore", "search_path", "disk_kb", "resident_delta_mb"]]""",
    ),
    (
        "md",
        """## Interpretation and limitations
Without rescoring, INT8 scores change ranking slightly; rescoring with the original vectors typically restores fidelity at a small latency cost. Disk can *increase* because original vectors are retained next to the quantized copy; the memory benefit appears only when originals move to disk, as configured here. Memory is a process-wide resident-set delta and is approximate. At this corpus size the differences are small; the configuration is therefore not enabled in production. The real-only collections stay below Qdrant's indexing threshold and are searched by full scan (`search_path` column), so their rows measure quantized scoring without HNSW.""",
    ),
]

NB08 = [
    (
        "md",
        """## Research question
Does the proposed adaptive planner (P1/P2) improve on fixed hybrid search (B4/B5), and does structured verification reduce false decisive outcomes?

## Method
Section 20 protocol on held-out test groups with the policy frozen on validation: B4/B5 vs P1/P2 plus ablations (remove exact union, adaptive weights, widening, verification ranking). Paired bootstrap 95 % intervals by query group (1 000 resamples). Applicability is evaluated separately on rule-derived eligibility cases: P2 status versus a naive rule that treats any strict identifier hit as a match.

**Controls.** Same queries, candidate depths and repetitions; no test-set tuning; negative or inconclusive results are reported as found.""",
    ),
    (
        "code",
        """from research import evaluate
from research.common import load_config

if ctx.budget("run_bounded_experiments") and ctx.profile == "smoke":
    smoke_path = await evaluate.run(load_config("research/configs/benchmark.yaml"), "nb08-smoke", smoke=True)
    print("bounded smoke run:", smoke_path.name)
try:
    run = nbs.latest_run("retrieval")
except nbs.MissingRunError:
    if ctx.budget("require_full_runs"):
        raise
    run = nbs.latest_run("retrieval", ("completed", "partial"))
run = nbs.load_run(run["run_id"])
aggregate = run["aggregate"]
print(run["run_id"], run["manifest"]["status"], aggregate["sample_counts"])""",
    ),
    (
        "code",
        """strategies = pd.DataFrame([{**{k: s[k] for k in ("id", "label", "subset", "n_eligible", "n_unsupported", "n_failed")}, **s["metrics"], "recall@10_ci": s["ci"].get("recall@10"), "p95_ms": (s["latency_ms"] or {}).get("p95"), "db_p95_ms": (s.get("db_latency_ms") or {}).get("p95")} for s in aggregate["strategies"]])
nbs.save_table(ctx, strategies, "strategies")
strategies[strategies["subset"] == "all_queries"]""",
    ),
    (
        "code",
        """ablations = pd.DataFrame(aggregate["ablations"])
paired = pd.DataFrame(aggregate["paired_differences"])
fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
main = strategies[strategies["subset"] == "all_queries"]
axes[0].scatter(main["p95_ms"], main["recall@10"], color="#33405a")
for _, row in main.iterrows():
    axes[0].annotate(row["id"], (row["p95_ms"], row["recall@10"]), fontsize=8)
axes[0].set_xlabel("End-to-end p95 latency (ms)")
axes[0].set_ylabel("Recall@10")
axes[0].set_title("Quality vs latency")
nbs.stamp(axes[0], run["run_id"], aggregate["sample_counts"]["queries_total"])
axes[1].barh(ablations["id"], ablations["delta_recall@10_vs_P2"].fillna(0), color="#d4511b")
axes[1].axvline(0, color="#8393a8")
axes[1].set_xlabel("Δ Recall@10 vs P2 (paired)")
axes[1].set_title("Ablations")
nbs.save_figure(ctx, fig, "quality_latency_ablations")
paired""",
    ),
    (
        "code",
        """verification = aggregate["verification"]
confusion = pd.DataFrame(verification["p2"]["confusion"]).T.fillna(0).astype(int)
fig, ax = plt.subplots(figsize=(5.5, 4))
ax.imshow(confusion.values, cmap="Greys")
ax.set_xticks(range(len(confusion.columns)), confusion.columns, rotation=45, ha="right", fontsize=7)
ax.set_yticks(range(len(confusion.index)), confusion.index, fontsize=7)
for i in range(confusion.shape[0]):
    for j in range(confusion.shape[1]):
        ax.text(j, i, confusion.values[i, j], ha="center", va="center", color="#d4511b")
ax.set_xlabel("P2 predicted status")
ax.set_ylabel("Expected (rule-derived label)")
ax.set_title("Applicability confusion matrix")
nbs.stamp(ax, run["run_id"], verification["retrieved"])
nbs.save_figure(ctx, fig, "verification_confusion")
pd.DataFrame([{"method": m, **{k: verification[m][k] for k in ("decisive_outputs", "false_decisive", "false_decisive_rate", "precision", "recall", "f1")}} for m in ("p2", "naive_identifier_rule")])""",
    ),
    (
        "code",
        """per_query = pd.read_csv(run["path"] / "per_query.csv")
p2 = per_query[(per_query["method"] == "P2") & (per_query["repetition"] == 0) & per_query["recall@10"].notna()]
failures = p2[p2["recall@10"] == 0][["query_id", "query_class", "modality", "branch", "widened", "latency_ms"]]
print(len(failures), "P2 misses out of", len(p2))
failures.head(15)""",
    ),
    (
        "md",
        """## Interpretation and limitations
Retrieval quality and applicability are separate claims. Where P2 and B5 intervals overlap, the planner is not shown to be better; the measured benefits are the exact-identifier union for identifier queries and fewer false decisive applicability outcomes than a naive identifier rule. Eligibility labels are derived from the assistant-drafted curated rules and are pending manual review; their counts are small.""",
    ),
]

NB09 = [
    (
        "md",
        """## Research question
Does reverse ANN search find affected inventory items efficiently when a new notice arrives?

## Method
Replay frozen historical notices (held-out groups) against seeded synthetic opted-in inventories of 1k and 10k items. Each notice's labelled affected items are synthetic copies with an exact model, a separator variant, or no model. Compare bounded reverse ANN at budgets {10…200} per channel with an exact audit at the same budget, both unioned with exact-identifier lookup; measure coverage, alert precision/recall under the production alert policy, latency, saturation and forward per-item cost.

$$\\text{coverage} = \\frac{|\\text{candidates} \\cap \\text{affected}|}{|\\text{affected}|}$$""",
    ),
    (
        "code",
        """from research import reverse_bench
from research.common import load_config

if ctx.budget("run_bounded_experiments") and ctx.profile == "smoke":
    bounded = await reverse_bench.run(load_config("research/configs/reverse_bench.yaml"), "nb09-smoke", smoke=True)
    print("bounded smoke run:", bounded.split("/")[-1])
try:
    run = nbs.latest_run("reverse")
except nbs.MissingRunError:
    if ctx.budget("require_full_runs"):
        raise
    run = nbs.latest_run("reverse", ("completed", "partial"))
run = nbs.load_run(run["run_id"])
aggregate = run["aggregate"]
reverse = pd.DataFrame(aggregate["reverse"])
print(run["run_id"], run["manifest"]["status"], "notices:", len(aggregate["withheld_notices"]))
pd.DataFrame(aggregate["inventories"])[["size", "points", "indexed_vectors", "encode_upload_s"]]""",
    ),
    (
        "code",
        """fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
for (size, mode), frame in reverse.groupby(["inventory_size", "mode"]):
    axes[0].plot(frame["budget"], frame["coverage"], marker="o" if mode == "ann" else "s", linestyle="-" if mode == "ann" else "--", label=f"{mode} {size}")
    if mode == "ann":
        axes[1].plot(frame["p95_ms"], frame["coverage"], marker="o", label=f"ANN {size}")
axes[0].set_xlabel("Candidate budget per channel")
axes[0].set_ylabel("Coverage of affected items")
axes[0].set_ylim(0, 1.05)
axes[0].legend(fontsize=7)
axes[1].set_xlabel("p95 latency per notice (ms)")
axes[1].set_ylabel("Coverage")
axes[1].legend(fontsize=7)
nbs.stamp(axes[0], run["run_id"], len(aggregate["withheld_notices"]), "synthetic inventories")
nbs.save_figure(ctx, fig, "reverse_coverage")
reverse[["inventory_size", "mode", "budget", "coverage", "ann_fidelity_vs_exact", "alert_precision", "alert_recall_all_affected", "alert_recall_exact_model_affected", "false_alerts", "saturated_notices", "budget_filled_notices", "p95_ms"]]""",
    ),
    (
        "code",
        """per_notice = pd.DataFrame(aggregate["per_notice_at_max_budget"])
missed = per_notice[per_notice["found"] < per_notice["affected_eligible"]]
forward = pd.DataFrame(aggregate["forward_comparison"])
print("notices with missed affected items at max budget:", len(missed))
display(forward)
missed.head(10)""",
    ),
    (
        "code",
        """from sqlalchemy import func, select

from app.config import get_settings
from app.db.models import IngestionRun, Notification
from app.db.session import Database

async def replay_evidence():
    database = Database(get_settings())
    async with database.session() as session:
        runs = (await session.execute(select(IngestionRun.mode, IngestionRun.counts_json, IngestionRun.completed_at).where(IngestionRun.mode.in_(["historical_replay", "replay_reset"])).order_by(IngestionRun.completed_at))).all()
        total = (await session.execute(select(func.count()).select_from(Notification))).scalar_one()
        unique = (await session.execute(select(func.count(func.distinct(Notification.dedupe_key))))).scalar_one()
    await database.dispose()
    return runs, total, unique

runs, total, unique = await replay_evidence()
nbs.require(total == unique, "Duplicate notification dedupe keys found")
pd.DataFrame([{"mode": r[0], "new": r[1].get("new"), "unchanged": r[1].get("unchanged"), "completed_at": r[2]} for r in runs]).assign(notifications_total=total, unique_dedupe_keys=unique)""",
    ),
    (
        "md",
        """## Interpretation and limitations
Coverage comes from the union of identifier lookup and semantic channels; affected items without a model rely on semantic retrieval, and under the uncalibrated alert policy they produce no alerts (they appear as labelled semantic candidates instead). The exact audit is a reference for ANN fidelity, but it can still miss semantic-only affected items at small budgets. Inventories are synthetic and seeded; real household distributions will differ. Forward cost is extrapolated from sampled per-item latency.""",
    ),
]

NB10 = [
    (
        "md",
        """## Research question
What does the evidence support across all experiments?

## Method
Load completed run manifests, reject incompatible datasets, and summarise baseline, ANN, quantization and reverse results with counts, intervals and failures. Every number below is read from a run artifact and every chart is stamped with its run ID. In the `full` profile a missing completed run raises an error, so an incomplete report cannot be produced silently.""",
    ),
    (
        "code",
        """required = ("retrieval", "ann", "reverse")
selected = {}
missing = []
for run_type in required:
    try:
        selected[run_type] = nbs.load_run(nbs.latest_run(run_type)["run_id"])
    except nbs.MissingRunError as error:
        missing.append(str(error))
        if not ctx.budget("require_full_runs"):
            try:
                selected[run_type] = nbs.load_run(nbs.latest_run(run_type, ("completed", "partial"))["run_id"])
            except nbs.MissingRunError:
                pass
if missing and ctx.budget("require_full_runs"):
    raise nbs.MissingRunError("Final report blocked; missing completed runs: " + "; ".join(missing))
ok, values = nbs.compatible(list(selected.values()), ("dataset_hash",))
print("BLOCKING ISSUES:" if missing else "All required runs present.", missing)
print("dataset hashes compatible:", ok, {k: [str(x)[:12] for x in v] for k, v in values.items()})
pd.DataFrame([{"run_type": k, "run_id": v["run_id"], "status": v["manifest"]["status"], "created_at": v["manifest"]["created_at"], "dataset_hash": str(v["manifest"].get("dataset_hash"))[:12], "hardware": v["manifest"]["hardware"]["summary"]} for k, v in selected.items()])""",
    ),
    (
        "code",
        """retrieval = selected.get("retrieval")
rows = []
if retrieval:
    for s in retrieval["aggregate"]["strategies"]:
        if s["subset"] == "all_queries":
            rows.append({"run_id": retrieval["run_id"], "method": s["id"], "n": s["n_eligible"], "recall@10": s["metrics"]["recall@10"], "ci": s["ci"].get("recall@10"), "mrr@10": s["metrics"]["mrr@10"], "p95_ms": (s["latency_ms"] or {}).get("p95"), "failures": s["n_failed"]})
final_retrieval = pd.DataFrame(rows)
nbs.save_table(ctx, final_retrieval, "final_retrieval")
if len(final_retrieval):
    fig, ax = plt.subplots(figsize=(7, 3.5))
    lows = [r[0] if r else np.nan for r in final_retrieval["ci"]]
    highs = [r[1] if r else np.nan for r in final_retrieval["ci"]]
    ax.bar(final_retrieval["method"], final_retrieval["recall@10"], color="#33405a", yerr=[final_retrieval["recall@10"] - lows, np.array(highs) - final_retrieval["recall@10"]], ecolor="#d4511b", capsize=3)
    ax.set_ylabel("Recall@10 (strict, all queries)")
    ax.set_ylim(0, 1)
    ax.set_title("Retrieval methods with 95% bootstrap CI")
    nbs.stamp(ax, retrieval["run_id"], retrieval["aggregate"]["sample_counts"]["queries_total"])
    nbs.save_figure(ctx, fig, "final_recall")
final_retrieval""",
    ),
    (
        "code",
        """summary_rows = []
if retrieval:
    agg = retrieval["aggregate"]
    for row in agg["paired_differences"]:
        summary_rows.append({"claim": f"{row['a']} - {row['b']} {row['metric']}", "estimate": row["mean_diff"], "ci": f"[{row['ci_low']:.3f}, {row['ci_high']:.3f}]", "supported": row["ci_low"] > 0, "run_id": retrieval["run_id"]})
    ver = agg["verification"]
    summary_rows.append({"claim": "False decisive rate: P2 vs naive identifier rule", "estimate": f"{ver['p2']['false_decisive_rate']} vs {ver['naive_identifier_rule']['false_decisive_rate']}", "ci": "n/a (counts)", "supported": ver["p2"]["false_decisive_rate"] <= ver["naive_identifier_rule"]["false_decisive_rate"], "run_id": retrieval["run_id"]})
ann = selected.get("ann")
if ann:
    base = ann["aggregate"]["headline"]
    summary_rows.append({"claim": "HNSW m=16 ef=64 ANN recall@10 (fidelity)", "estimate": base["base_ann_recall_at_10"], "ci": "n/a", "supported": None, "run_id": ann["run_id"]})
    quant = pd.DataFrame(ann["aggregate"]["quantization"])
    best = quant[quant["variant"] == "int8_scalar"].sort_values("p95_ms").iloc[0]
    summary_rows.append({"claim": "INT8 fastest setting fidelity", "estimate": best["ann_recall_at_10"], "ci": "n/a", "supported": None, "run_id": ann["run_id"]})
reverse = selected.get("reverse")
if reverse:
    rev = pd.DataFrame(reverse["aggregate"]["reverse"])
    for size, frame in rev[rev["mode"] == "ann"].groupby("inventory_size"):
        best = frame.sort_values("budget").iloc[-1]
        summary_rows.append({"claim": f"Reverse coverage at budget {best['budget']} ({size} items)", "estimate": best["coverage"], "ci": "n/a", "supported": None, "run_id": reverse["run_id"]})
claims = pd.DataFrame(summary_rows)
nbs.save_table(ctx, claims, "claims")
claims""",
    ),
    (
        "code",
        """from research.report import markdown_table

report = ["# RecallShield final analysis inputs", "", f"Notebook run: {ctx.notebook_run_id} ({ctx.profile})", ""]
report += [f"- {k}: `{v['run_id']}` ({v['manifest']['status']})" for k, v in selected.items()]
if missing:
    report += ["", "**Incomplete:** " + "; ".join(missing)]
report += ["", markdown_table(claims.to_dict("records"), list(claims.columns)) if len(claims) else "_No claims available._", "", "Limitations: synthetic text queries derived from notice text; alternate official images instead of independent photos; assistant-drafted curated rules pending manual review; synthetic inventories; single-host measurements."]
(ctx.output_dir / "final_report_inputs.md").write_text("\\n".join(report))
(ctx.output_dir / "final_summary.json").write_text(json.dumps({"runs": {k: v["run_id"] for k, v in selected.items()}, "missing": missing, "claims": summary_rows}, indent=2, default=str))
print("\\n".join(report[:12]))""",
    ),
    (
        "md",
        """## Conclusions and limitations
The conclusions are the rows of the claims table, each linked to a run ID; claims whose interval includes zero are reported as unsupported. Limitations: synthetic and derived benchmark labels pending manual review, alternate-official-image photo queries, a scaled synthetic ANN corpus, synthetic inventories, and single-machine timings.""",
    ),
]

NOTEBOOKS = [
    ("01_exploratory_data_analysis", "01 · Exploratory data analysis of the CPSC snapshot", NB01),
    ("02_embedding_model_comparison", "02 · Dense embedding model comparison", NB02),
    ("03_similarity_metrics_comparison", "03 · Similarity metric comparison", NB03),
    ("04_dense_vs_sparse_retrieval", "04 · Exact, sparse, dense and hybrid retrieval", NB04),
    ("05_multimodal_retrieval", "05 · Multimodal retrieval with official images", NB05),
    ("06_hnsw_parameter_optimization", "06 · HNSW parameter optimisation", NB06),
    ("07_quantization_experiments", "07 · Scalar INT8 quantization experiment", NB07),
    ("08_adaptive_retrieval_evaluation", "08 · Adaptive retrieval and verification evaluation", NB08),
    ("09_reverse_search_evaluation", "09 · Reverse search evaluation", NB09),
    ("10_final_benchmark_analysis", "10 · Final benchmark analysis", NB10),
]


def main() -> int:
    NOTEBOOK_DIR.mkdir(exist_ok=True)
    for name, title, cells in NOTEBOOKS:
        nbformat.write(notebook(name, title, cells), NOTEBOOK_DIR / f"{name}.ipynb")
    print(f"wrote {len(NOTEBOOKS)} notebooks to {NOTEBOOK_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
