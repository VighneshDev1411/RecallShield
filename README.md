# RecallShield

Multimodal product-recall intelligence engine for official U.S. CPSC recall notices. RecallShield finds plausible recall notices from an incomplete description, a photo, a model number, a UPC or a receipt line, and then **separately** checks which official applicability criteria are met, unknown or contradicted. It can also watch an opted-in household inventory and raise in-app alerts when a newly ingested (or historically replayed) notice lists the same identifier.

> RecallShield is a discovery aid for an academic project. Results are not official determinations. "Potential match" never means "recalled", and no result never means "safe". Always confirm on the official CPSC notice or with the manufacturer.

The central technical contribution is a query-aware hybrid retrieval pipeline (adaptive weighted RRF over BGE dense, BM25 sparse and CLIP image channels, unioned with a canonical SQL identifier lookup), an evidence-based three-valued applicability state machine, proactive reverse vector search over inventories, and a reproducible benchmark with measured artifacts.

---

## 1. Quick start

Requirements: Docker Desktop (Compose v2) with **≥ 8 GB memory** for the VM, ~8 GB free disk (Docker images ≈ 3 GB, models ≈ 1.3 GB, official images ≈ 1.2 GB), `make`, `curl`, `openssl` or `python3`. Node 24 and [uv](https://docs.astral.sh/uv/) are only needed to run tests, linting and notebooks on the host.

```bash
make setup         # creates .env with random local-only passwords, builds images, downloads pinned models
make up            # postgres, qdrant, migrate (one-shot), api, worker, frontend; waits for readiness
make ingest        # imports the frozen CPSC snapshot (data/manifests/CORPUS_SNAPSHOT), indexes text + images
make seed-demo     # two demo users + clearly labelled synthetic inventory
make replay-demo   # historical replay of a withheld real notice -> in-app alerts
```

| Service | URL / port (bound to 127.0.0.1) |
|---|---|
| Web UI (Next.js) | http://localhost:3000 |
| API (FastAPI, OpenAPI docs at `/docs` in development) | http://localhost:8000 |
| PostgreSQL | localhost:**5433** (5433 avoids clashing with a local Postgres on 5432) |
| Qdrant | localhost:6333 |

Demo sign-in: `demo@recallshield.local` with the `DEMO_USER_PASSWORD` value from `.env` (a second account, `other@recallshield.local`, exists for cross-user tests).

First-time model downloads and `make acquire` need internet. After that, cached models (`model_cache` volume / `.models/`) and the committed snapshot manifest plus `data/raw` allow offline operation (`HF_HUB_OFFLINE=1`).

`make down` stops containers and keeps volumes. Deleting data is a separate, explicitly confirmed command: `make reset-data`.

**Windows**: use WSL2 with Docker Desktop's WSL integration and run the same `make` commands inside the Linux distribution. **Linux**: Docker Engine + Compose plugin; the backend image installs CPU-only PyTorch. **macOS (Apple silicon)**: tested on an Apple M4 / 16 GB machine; all images are arm64-native.

### Command reference

| Command | What it does |
|---|---|
| `make acquire [ACQUIRE_START=2022-01-01]` | Downloads a new immutable snapshot from the CPSC API in monthly `RecallDate` windows with SHA-256 per window and a manifest. |
| `make ingest [SNAPSHOT=corpus]` | Imports a snapshot (checksums verified), writes canonical rows + immutable versions, enqueues index jobs, drains the worker queue. Excludes the demo replay notice. Re-running creates no duplicate rows or jobs. |
| `make validate-curated` | Verifies every curated rule excerpt appears verbatim in the source record. |
| `make seed-demo` / `make replay-demo` / `make reset-replay` | Synthetic demo inventory; historical replay; remove the replayed notice so the replay can be shown again. |
| `make process-jobs`, `make status`, `make logs` | Drain jobs, show counts/queue/collections, follow API/worker logs. |
| `make test` / `make test-integration` / `make test-frontend` | Unit tests (backend + Vitest); integration against real PostgreSQL + a throwaway Qdrant; Playwright e2e against the running stack. |
| `make lint` / `make typecheck` | Ruff (lint + format check), ESLint, the no-comments scanner; mypy and `tsc`. |
| `make benchmark` / `make benchmark-index` / `make benchmark-reverse` | Retrieval, ANN/quantization and reverse benchmarks; each writes a new `artifacts/runs/<run_id>/` and never touches live indexes. |
| `make notebooks-setup` / `-smoke` / `-run` / `-report` | See `notebooks/README.md`. |
| `make reset-data` | Destructive: removes PostgreSQL and Qdrant volumes after typed confirmation. |

---

## 2. Architecture

```
Browser ── Next.js (App Router, rewrites /api/v1 → API)
               │
               ▼
          FastAPI API ───────── PostgreSQL  (source of truth: recalls, versions, products, identifiers,
           │   ▲                              rules, images, users, sessions, inventory, jobs, matches,
           │   │                              notifications, ingestion runs, index registry)
           ▼   │                                   ▲
   Retrieval + verification              Worker (durable jobs: index, images, matching, sync)
           │                                       │
           └──────────── Qdrant ◄──────────────────┘   recall_products / recall_images / inventory aliases
           │                                       │
   Local encoders (BGE-small, FastEmbed BM25, CLIP)   CPSC API snapshots · official image cache
```

* **PostgreSQL is authoritative.** Qdrant holds rebuildable vectors plus lookup payloads; every point id equals the SQL UUID and carries the source/inventory revision and schema version. Search re-checks revisions and active state in SQL and discards stale points (reported as `stale_discarded`).
* **Execution model.** The API is fully async. Encoders load once per process and run in a bounded thread pool with admission control (`ENCODER_WORKERS=2` + queue limit → HTTP 503 `encoder_overloaded` when saturated). Ingestion and matching never run as untracked background coroutines; they are durable jobs claimed with `SELECT … FOR UPDATE SKIP LOCKED`, leased, heart-beaten, retried with backoff (5 s, 30 s, 2 min, 10 min; 5 attempts) and dead-lettered. Dedupe keys are `job_type:entity:revision`.
* **Readiness vs liveness.** `/health/live` is process liveness; `/health/ready` checks PostgreSQL, Qdrant aliases, encoder load state and index/encoder revision agreement and returns 503 when a required piece is missing. A model-revision mismatch makes the API and worker refuse to serve until `rebuild-index` is run.

### Repository layout

```
backend/app/      api/ db/ models/ schemas/ ingestion/ embeddings/ indexing/ retrieval/ verification/ inventory/ jobs/ observability/
backend/migrations/  Alembic (0001 schema, 0002 index registry)
backend/tests/    unit/ (pure logic) · integration/ (real PostgreSQL + Qdrant) · fixtures/ (12 real CPSC records)
frontend/         Next.js 16 App Router, TypeScript strict, Tailwind 4, Vitest, Playwright
research/         datasets/ configs/ evaluate.py index_bench.py reverse_bench.py report.py metrics.py notebook_support.py
notebooks/        01–10 research notebooks (generated by scripts/build_notebooks.py)
scripts/          no-comments scanner, notebook runner/builder, env and readiness helpers
data/             raw/ (snapshots, git-ignored) manifests/ (committed) curated/ (rules, aliases, demo inventory) images/
artifacts/        runs/<run_id>/ benchmark artifacts · notebooks/<run_id>/ executed notebooks
```

### Data model highlights

* `recalls` (unique `source, source_id`; deterministic UUIDv5 from `cpsc:RecallID`), `recall_versions` (immutable `(recall_id, revision)` with normalized source JSON), `recall_products` (stable key from normalized source product identity; IDs preserved across revisions), `recall_identifiers` (strict and relaxed model keys, GTIN-14, provenance, trust, association), `recall_rules` (OR-of-AND groups, source excerpt, provenance, review status, coverage flag), `recall_images` (association status, fetch status, SHA-256).
* `inventory_items` (owner, revision, opt-in, private serial, synthetic flag), `matches` (unique per item, product, recall revision and item revision; superseded rows kept), `notifications` (unique dedupe key; per-notice deduplication), `jobs`, `ingestion_runs`, `ingestion_quarantine`, `index_versions`, `image_embedding_cache` (SHA-256 + model revision + preprocessing version).
* Source hashes are SHA-256 over normalized, key-sorted JSON (whitespace/Unicode-normalised, no ingestion timestamps). A changed hash creates a new immutable revision; products missing from a changed record with a non-empty product list are marked inactive, never deleted.

### Ingestion

The CPSC API (`https://www.saferproducts.gov/RestWebServices/Recall?format=json`) is queried in **monthly `RecallDateStart/RecallDateEnd` windows** (verified to work; no invented pagination), with timeouts, bounded retries, `Retry-After` handling and a 1 request/s pace. Each window is stored atomically with its SHA-256, and the manifest records source URL, acquisition time, counts, coverage, failures and the snapshot hash. Records are parsed with explicit quarantine (missing identity/title, non-array fields), deduplicated by `RecallID` (latest `LastPublishDate`, then hash), URL-checked (HTTPS CPSC hosts only) and written one transaction per notice.

Observed data facts that shaped the design (see notebook 01): every notice in 2022-01 → 2026-11 has exactly one `Products[]` entry, and the structured `Products.Model` field is empty for all of them. Model numbers therefore come from **deterministic regex extraction with context** (`model`, `item`, `SKU`, `style`, …) over product names and notice text; they are stored as `prose_extraction` / `unreviewed` and are never decisive on their own. `ProductUPCs` provides structured GTINs for some notices (check digits validated, GTIN-14 normalised, raw value kept).

Official images are downloaded as separate jobs (HTTPS CPSC hosts only, every redirect re-validated, private IPs rejected, size/pixel limits, MIME signature check, animated images rejected); at most three per notice by default. A failed image never blocks text indexing.

A scheduled live sync by `LastPublishDate` exists (`SCHEDULED_SYNC_ENABLED`, every `INGEST_INTERVAL_HOURS=24`) but is **disabled by default** so the demo and the benchmark corpus stay frozen; the publish-date feed also returns republished decades-old notices.

### Vector indexes (Qdrant v1.20.2)

| Alias → collection | Named vectors | Point |
|---|---|---|
| `recall_products` → `recall_products_v1` | `dense` 384 cosine (BGE), `sparse` BM25 with IDF modifier | one per canonical product |
| `recall_images` → `recall_images_v1` | `vision` 512 cosine (CLIP) | one per official image |
| `inventory` → `inventory_v1` | `dense`, `sparse`, optional `vision` | one per opted-in item |

HNSW `m=16`, `ef_construct=100`, query `hnsw_ef=64`, full precision. Payload indexes are created before import. Missing vectors are omitted, never zero-padded. `rebuild-index --logical X --suffix v2` builds a new physical collection, validates counts and switches the alias atomically, keeping the previous collection for rollback. Encoder revisions are recorded in `index_versions`.

### Encoders (pinned)

| Channel | Model | Revision |
|---|---|---|
| Dense text | `BAAI/bge-small-en-v1.5` (sentence-transformers, normalized, 512-token cap, BGE query instruction) | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |
| Sparse text | FastEmbed `Qdrant/bm25` (Qdrant IDF modifier, no double IDF) | `22b8d2af71a76161e18dd432d2cee0eefa66e412` (verified at load) |
| Vision | `openai/clip-vit-base-patch32` (official processor, projected 512-d, L2) | `3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268` |

Product retrieval text (`product-text-v1`): name, curated brand, model aliases, product type, product description, notice title and the notice description without disposal boilerplate. Hazard, remedy and injury text are stored for display only.

### Retrieval planner and fusion

| Planner branch | Channels: depth / weight |
|---|---|
| Confirmed model or valid GTIN | SQL exact (union) · sparse 30 / .65 · dense 20 / .35 |
| Description only | dense 60 / .70 · sparse 40 / .30 |
| Photo only | vision 80 / 1.00 (exact only if an identifier is confirmed) |
| Photo + text | dense 40 / .30 · sparse 40 / .25 · vision 60 / .45 · exact union |
| Receipt line | sparse 60 / .55 · dense 40 / .45 · exact union if confirmed |

Weighted RRF: `score(d) = Σ_c w_c / (60 + rank_c(d))`, one-based ranks, ties broken by product UUID, absent channels contribute zero, weights renormalised over surviving channels. Images convert to products by maximum similarity; notice-shared images expand to the notice's products and the trace says so. Adaptive widening re-queries each channel once at depth 150 when fewer than `min(5, top_k)` candidates survive or a confirmed identifier has no exact hit. A failed channel is dropped with `partial=true`; if every channel fails the API returns **503, never an empty result**. Request time budget: 3 s.

Ranking tiers in the full pipeline (P2): strict non-conflicting exact candidates, then plausible candidates by RRF, then insufficient-evidence candidates, then identifier conflicts (labelled, never hidden).

### Applicability verification (three-valued)

Each rule evaluates to TRUE, FALSE or UNKNOWN with a reason and source excerpt. Rule kinds: `model_in` (`in` or `prefix`), `brand_in`, `gtin_in`, `serial_exact`, `serial_prefix`, `serial_range_numeric` (same prefix, digit width, inclusive numeric bounds), `sale_date_range`, `manufacture_date_range`, `region_in`, `external_check_required`. Only `structured_source` or `manually_reviewed` rules can be decisive; unreviewed rules always yield UNKNOWN. A group (AND) is FALSE if any reliable required rule is FALSE, TRUE only if all required rules are TRUE and coverage is complete, else UNKNOWN. Across groups (OR): any TRUE → `CRITERIA_MATCHED`; all FALSE with complete coverage → `IDENTIFIER_CONFLICT`; otherwise `NEEDS_VERIFICATION`; weak semantic candidates without evidence → `INSUFFICIENT_EVIDENCE`. A purchase date cannot prove a manufacture date (it can only rule one out). Near-identical models (separator differences) are never treated as exact. Serials are masked in every response and never stored in Qdrant or logs.

Example (real notice 10311, Anker PowerCore 10000, June 12 2025): confirming model A1263 satisfies the reviewed model rule, but the notice requires a serial check on Anker's site, so the status stays `NEEDS_VERIFICATION` with `serial_verification` missing even when a serial is entered. Confirming A1366 yields `IDENTIFIER_CONFLICT` for this notice and `CRITERIA_MATCHED` for the separate A1366 notice (9557).

### Reverse matching and alerts

When a recall revision is indexed, `match_new_recall` queries the opted-in inventory collection with the product's stored dense and sparse vectors and each associated image vector (bounded ANN, `top_k=100` per channel, doubling up to 1 000 on saturation and marked truncated if still saturated), unions SQL exact-identifier matches, fuses with RRF and runs the same verification function used for forward search. An exhaustive audit mode scans every eligible item. Saving an item runs the forward direction (`match_inventory`).

Alert policy (threshold not calibrated, so strict by design): alert only for opted-in items with **strict identifier evidence** and status `CRITERIA_MATCHED` or `NEEDS_VERIFICATION`. Semantic candidates are stored as labelled match history without alerts; conflicts and insufficient evidence never alert. The worker re-reads opt-in and item revision inside the transaction; notifications are deduplicated per item and notice, and a new alert is created only when the status changes. Replaying the same revision creates zero notifications. Opt-out removes the item from the reverse index; deletion removes match history, notifications, the private photo and the vector point.

---

## 3. Data, provenance and curated rules

* **Corpus snapshot**: `cpsc-20220101-20261124-20261124T193729Z`, 59 monthly windows (all OK), **1 871 notices**, 1 871 products, 6 680 official image URLs (3 per notice downloaded → 5 613 attempted; status counts in `make status`). Manifest: `data/manifests/…json`; raw JSON is git-ignored (5.8 MB) and is re-acquired with `make acquire` or copied alongside the manifest. Checksums are verified on every load.
* **Out-of-corpus snapshot** `cpsc-20200101-20211231-…` (24 windows) supplies real recalls that are **not** indexed, used only as no-match queries.
* **Curated rules** (`data/curated/rules.yaml`): 26 real notices (power banks across five brands, UPC lists including a source typo, serial ranges and prefixes, multi-group model/serial tables, sale and manufacture windows, manufacturer serial checks, colour-suffix model prefixes). **They were drafted by the coding assistant from the official notice text.** Every excerpt is machine-verified to appear verbatim in the source record (`make validate-curated`), but the rules must be re-read against the official notices by the student before being described as manually reviewed. They are stored as `manually_reviewed` in the database so that the decisive path can be demonstrated.
* **Demo inventory** (`data/curated/demo_inventory.yaml`) is fabricated and every item is flagged `is_synthetic`. The replay withholds real notice **10067** (Anker A1642/A1647/A1652, 2024-10-17) from the baseline import.
* Test fixture `backend/tests/fixtures/cpsc_fixture.json`: 12 real records copied verbatim from the corpus snapshot.

---

## 4. Demonstration script (≈ 7 minutes)

1. **Home** – corpus size, date coverage, last sync, reviewed-rule count; explain similarity vs applicability.
2. **Search** "small black portable charger" → candidate power-bank notices with "Potential match" / "Weak evidence" labels; open the retrieval trace (channels, depths, weights, latency).
3. **Refine** with model `A1263` (context preserved) → the Anker notice becomes the strict exact hit; *Why this matched* shows exact identifier evidence, dense/sparse ranks, RRF score and the rule table (model ✓, region ✓ when `US`, manufacturer serial check ?). Open the official notice.
4. **Photo mode**: upload an official product image (for example one under `data/images/`) → photo-only branch; then confirm model `A1366` to show `IDENTIFIER_CONFLICT` on the A1263 notice and `CRITERIA_MATCHED` on notice 9557.
5. **Inventory** (sign in) → synthetic items, opt-in switches, index state, match history. Run `make replay-demo` (labelled *historical replay*): the A1652 item gets a `CRITERIA_MATCHED` alert, the A1653 near-miss is a conflict without alert, the opted-out A1647 item gets nothing, the other user's A1642 item alerts only for that user. Run it again: **0 new notifications**. (`make reset-replay` restores the starting state.)
6. **Research** → measured baselines, ablations, ANN recall-versus-latency, INT8 quantization and reverse coverage, all read from `artifacts/runs`.
7. **Limitations** – prose-only model numbers, images cannot verify serials, bounded reverse search can miss semantic-only items, frozen snapshot, synthetic benchmark parts.

---

## 5. API

| Method and path | Behaviour |
|---|---|
| `GET /health/live`, `GET /health/ready` | liveness; readiness (503 when a dependency, encoder or index revision is not ready) |
| `POST /api/v1/search` | multipart `metadata` JSON + optional `image`; `SearchResponse` with trace, channels, timings, partial/truncated flags, warnings, snapshot and results |
| `POST /api/v1/ocr` | optional Tesseract OCR; returns suggestions that must be confirmed by the user; nothing stored |
| `GET /api/v1/recalls/{id}` | notice, products, identifiers with provenance/trust, rules with review status, images |
| `GET /api/v1/images/{id}` | cached official image |
| `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/me` | session cookie auth |
| `GET, POST /api/v1/inventory`; `GET, PATCH, DELETE /api/v1/inventory/{id}`; `GET /api/v1/inventory/{id}/matches`; `GET /api/v1/inventory/{id}/image` | owner-only; PATCH needs `expected_revision` or `If-Match` (409 on conflict); unknown fields → 422 |
| `GET /api/v1/notifications`, `PATCH /api/v1/notifications/{id}` | owner-only inbox, cursor pagination, unread filter |
| `GET /api/v1/system/status` | public freshness/coverage, queue backlog and dead letters, encoder state, latency percentiles |
| `GET /api/v1/research/runs`, `GET /api/v1/research/runs/{id}` (+ `/plots/{name}`, `/report`) | completed/partial/failed run summaries and artifacts |

Errors are `{"error": {"code", "message", "trace_id", "details"}}`: 400 malformed JSON, 401, 403 (ownership-neutral 404 is used for other users' records), 404, 409, 413, 415, 422, 429 (`Retry-After`), 503. Admin operations (ingest, seed, replay, retry, rebuild, benchmarks) are CLI-only. The TypeScript client types in `frontend/lib/api-schema.ts` are generated from the FastAPI OpenAPI schema (`npm run api:types`).

---

## 6. Security and privacy

* Argon2id password hashing (time 3, memory 64 MiB, parallelism 2), random 256-bit session tokens stored only as SHA-256 hashes, `HttpOnly`, `SameSite=Lax` cookies (`Secure` via `COOKIE_SECURE=true` behind HTTPS), expiry and revocation.
* CSRF: state-changing requests must carry an allowed `Origin` (exact frontend origins) or the `X-RecallShield-Client` header, which browsers cannot send cross-site without a CORS preflight that is denied. CORS allows only the configured origins, with credentials.
* In-process sliding-window rate limits per IP for search/OCR (60/min) and auth (10/min); bounded encoder queue; upload limits (10 MB, 25 MP, JPEG/PNG/WebP signatures, no animation); body size guard.
* Ownership is enforced in SQL on every inventory, match and notification query; IDs supplied by the browser are never trusted. Serials are masked in responses, kept out of Qdrant payloads and logs; search photos are never stored; inventory photos are re-encoded without EXIF and deleted with the item. Logs are structured JSON with trace IDs and redact serial/email/query/password keys.
* Ports bind to localhost only. This is a local demonstration: no public deployment, secret rotation or security review has been done, and no privacy-compliance or security certification is claimed.

---

## 7. Research

* Dataset: `research/datasets/benchmark_v1.jsonl` (+ `_eligibility.jsonl`, `_manifest.json`), built by `python -m research.datasets.build_dataset` from the frozen corpus with seed 42. 784 queries over 141 recall groups: 645 main queries (vague descriptions, misspellings, exact and partial models, UPCs, confusing same-brand variants, alternate-official-image photos, photo+text), 139 same-image control queries (reported separately) and 58 real out-of-corpus no-match queries; 106 rule-derived eligibility cases. Split 60/20/20 by **manufacturer family** so that a firm's notices never cross splits. Labels are `structured` (identifiers and official images from the notice) or `synthetic` (generated text) and all are `pending_manual_review`.
* Methods B0–B5, P1, P2 and four ablations (section 20), weights tuned on validation only and frozen for test, three seeded repetitions, warm-up, bootstrap 95 % CIs by query group, paired differences, end-to-end and DB-only latency, throughput at concurrency 1 and 4.
* `research/index_bench.py`: isolated collections on the local Qdrant server, real product vectors plus a labelled scaled synthetic corpus, exact-search reference checked against NumPy, one-factor sweeps of `m`, `ef_construct`, `hnsw_ef`, candidate K, filter selectivity and scalar INT8 quantization with oversampling/rescoring; build time, segments, disk (`du`) and process memory deltas.
* `research/reverse_bench.py`: synthetic 1k/10k opted-in inventories with labelled affected copies of held-out real notices, bounded ANN vs exact audit at several budgets, saturation test, alert precision/recall, forward per-item comparison.
* Every run writes `manifest.json` (code commit/source hash, snapshot/dataset/split hashes, corpus fingerprint, seed, model revisions, library versions, hardware), `config.json`, `queries.jsonl`, `per_query.csv`/`.jsonl`, `aggregate.json`, `failures.jsonl`, `plots/` and `report.md`. Runs are never overwritten; failed and smoke runs are marked.

RESULTS_PLACEHOLDER

---

## 8. Quality gates

* **No handwritten comments** anywhere: `python3 scripts/check_no_comments.py` scans tracked and untracked files — Python via `tokenize` + AST docstrings, notebook code cells, TypeScript/TSX via the TypeScript compiler's comment ranges, YAML/TOML/shell/Make/Docker via quote-aware scanners (URL fragments and block scalars are not flagged), SQL and CSS. Recorded exclusions: `uv.lock`, `package-lock.json` (lockfiles), `next-env.d.ts` (generated by Next.js), `frontend/lib/api-schema.ts` (generated by openapi-typescript; it contains a generated header). Alembic migrations were generated and then stripped of the template comments. ESLint's `no-img-element` rule is disabled in config rather than with inline disable comments.
* Backend: Ruff, `ruff format`, mypy (strict-ish), pytest unit tests (deterministic fake encoders only in tests) and integration tests against real PostgreSQL and a throwaway Qdrant (`make test-integration`).
* Frontend: ESLint (Next core-web-vitals + TypeScript), `tsc --noEmit` with `strict` and `noUncheckedIndexedAccess`, Vitest, Playwright (desktop and Pixel 7 viewports).

QUALITY_PLACEHOLDER

---

## 9. Deviations from the specification and known limitations

**Deviations (documented choices):**

* *Corpus window.* The frozen corpus covers CPSC recall dates 2022-01-01 → 2026-11-24 (1 871 notices), not the full CPSC history, to keep image download, CPU encoding and benchmarks tractable on one laptop. Coverage is recorded window by window in the manifest.
* *Images.* At most three official images per notice are downloaded (`IMAGE_MAX_PER_NOTICE`); the rest are recorded as `skipped_cap`. 5 613 images were attempted; failures are stored per image with an error code.
* *Official image storage.* Official CPSC images live in the bind-mounted `data/images` (public data that host notebooks need); the `image_cache` named volume is used for private inventory uploads only.
* *PostgreSQL host port* is 5433 instead of 5432.
* *Scheduled sync* by `LastPublishDate` is implemented but disabled by default (`SCHEDULED_SYNC_ENABLED=false`) to keep the demo and benchmark corpus frozen.
* *Rate limiting* is in-process (single-host design) rather than shared state.
* *Model rules:* `model_in` also supports an explicit `prefix` operator, needed for notices that cover all colour/fuel suffixes of a base model (Viking ranges).
* *Candidate strength* (used for status and alerts) is rule-based: strict/relaxed exact identifier, or semantic agreement across channels (forward: two channels within rank 20, or rank ≤ 5 with descriptive input; reverse: two channels within rank 20). Semantic candidates whose own listed identifiers differ from a confirmed identifier are `INSUFFICIENT_EVIDENCE`. This threshold is not calibrated, so alerts use strict identifier evidence only.
* *Verification evaluation* uses all 106 rule-derived eligibility cases (not only the test split) because these labels are never used for tuning; retrieval metrics are reported on the held-out test split only.
* *Real-only HNSW:* at 1.9k vectors Qdrant keeps segments below its indexing threshold and serves the real product corpus by plain search; ANN experiments therefore use a labelled scaled synthetic corpus (real BGE vectors + perturbed copies), as the specification allows.
* *Receipt search* is implemented as a receipt-line mode (one pasted line, nothing stored) plus optional Tesseract OCR suggestions on photos; full receipt-image line selection is not implemented.
* *Cross-encoder reranking, calibrated thresholds and external manufacturer verification* (P2 stretch items) are not implemented.

**Limitations that matter for interpreting results:**

* The CPSC API leaves `Products.Model` empty for every notice in the corpus, so identifiers come from regex extraction over prose and are unreviewed except for the 26 curated notices; most notices therefore end in `NEEDS_VERIFICATION`, by design.
* Curated rules and all benchmark labels were produced by the coding assistant (with machine-checked source excerpts) and are pending the student's manual review.
* Text queries are generated from notice text, photo queries are other official images of the same notice, and reverse inventories are synthetic. Absolute scores are therefore optimistic; relative comparisons and failure analyses are the meaningful outputs.
* Image similarity cannot verify serial numbers or manufacture dates; bounded reverse search can miss semantic-only affected items; a dated snapshot can miss newer notices.
* All timings come from one Apple M4 laptop (CPU inference, Docker Desktop VM with 8 GB) and are not production capacity claims.


## 10. Troubleshooting

* `make up` waits on `/health/ready`; `curl localhost:8000/health/ready` shows which check fails. The first API start loads three models (~30 s).
* Port 5432 already used → PostgreSQL is mapped to 5433 by default (`POSTGRES_PORT`).
* `Index/encoder revision mismatch` → run `docker compose run --rm cli rebuild-index --logical recall_products --suffix v2` (and the other logical collections) after changing model revisions.
* Dead jobs → `make status`, then `docker compose run --rm cli retry-dead`.
* CPSC outage during `make acquire` → the manifest records failed windows and the command exits non-zero; the previous snapshot stays usable and the UI shows its sync time.
* Docker memory below 8 GB can make CLIP/BGE loading slow or fail; reduce `ENCODER_WORKERS` to 1.
* Linux hosts: containers run as UID 10001; if bind-mounted folders are not writable, run `chmod -R a+rwX data artifacts` once.
