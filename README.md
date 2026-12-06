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
| `make mobile-setup` / `make mobile-ios` | Install the app's dependencies; run it in the iOS Simulator (Expo Go). See [iOS app](#ios-app). |
| `make mobile-web` / `make mobile-web-build` | Run the same app as a website at http://localhost:8090: dev server, or an optimised build served by a small Node server. See [Web version](#web-version). |
| `make reset-data` | Destructive: removes PostgreSQL and Qdrant volumes after typed confirmation. |

### iOS app

`mobile/` is a native iOS client for the same API. It uses Expo and React Native and covers search by description, photo (camera or library), model/UPC and receipt line. It also has result cards with status and "why this matched" evidence, recall detail with official photos and the notice link, sign-in, the item list (add, edit, opt-in, delete) and alerts. It adds nothing to the backend's logic: statuses, evidence and alerts come from the API exactly as the web app shows them.

1. Start the stack (`make up`) and install the app's dependencies (`make mobile-setup`).
2. Run `make mobile-ios`. It needs Xcode with an iOS Simulator runtime, and the Xcode license must have been accepted once (`sudo xcodebuild -license accept`). Expo installs Expo Go in the simulator and opens the app.
3. The app talks to `http://127.0.0.1:8000` by default, which works in the Simulator. On a physical iPhone running Expo Go:
   * set `API_BIND_HOST=0.0.0.0` in `.env` and run `make up`, so the API listens on your local network;
   * open Profile → Server in the app and enter `http://<your Mac's IP>:8000`, or start Expo with `EXPO_PUBLIC_API_URL` set.

   Only do this on a trusted network: the API has no TLS in this local setup.

Photos are converted to JPEG (at most 1600 px on the long edge) on the phone before upload. Search photos are not stored. Session cookies are kept by iOS; the app sends the `X-RecallShield-Client` header that the API's CSRF check expects. The app follows the system light or dark mode and uses SF Symbols, the native tab bar and native sheets. `make lint`, `make typecheck` and `make test` include the app (ESLint, `tsc --noEmit` with `noUncheckedIndexedAccess`, Jest).

### Web version

The iOS app also runs as a website, from the same React Native code in `mobile/` (React Native Web), with the same theme.

* **Desktop (1024 px and wider):** left sidebar navigation and wider multi-column pages. The search page has a side column with the data stats. Results appear as a card grid, with "How this search ran" pinned on the right. Recall details use two columns, with the photo gallery and actions on the left. My items, Alerts and Research use grids. "Why this matched", sign-in and item forms open as centered dialogs (Esc closes them).
* **Narrow windows:** the phone layout, with a bottom navigation bar.
* **Web replacements for iPhone-only features:** Ionicons replace SF Symbols, the browser's date field replaces the date picker, browser confirm and prompt replace native alerts, "Copy link" replaces the share sheet, and photo upload replaces the camera. Live alerts work the same way: the page checks every 6 s and shows a banner in the top-right corner.

Run `make up`, then `make mobile-web` (dev server) or `make mobile-web-build` (exports `mobile/dist` and serves it with `mobile/scripts/serve-web.mjs`, which answers every route with the app). Open http://localhost:8090. Port 8090 is in the API's CORS allow-list, and both run on localhost, so sign-in cookies work. The Next.js app in `frontend/` is unchanged.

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
mobile/           iOS app: Expo SDK 58 / React Native 0.88, expo-router native tabs, Jest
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
| `GET /api/v1/recalls?limit=&offset=` | newest active notices first, with a cover image and product count (feeds the iOS app's "Latest recalls" carousel) |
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

### Measured results

All numbers below are copied from the completed runs in `artifacts/runs/` (Apple M4 laptop, CPU inference, Docker Desktop). Each run folder has its own `report.md`, plots and manifest. The three runs cited here and the executed notebook run are committed. Superseded runs are kept on the benchmarking machine but not committed: `retrieval-full-60a946` (before the candidate-strength recalibration), `reverse-full-8e28ca` (before the saturation metric was redefined) and the two failed `ann-full` attempts (Qdrant keep-alive disconnects, fixed in the shared client).

**Retrieval** — run `20261124T205442Z-retrieval-full-d27ca3`, held-out test split, 96 queries over 24 recall groups, 3 repetitions, 95 % bootstrap CIs by group.

| Method | Recall@10 (all 96) | MRR@10 | nDCG@10 | p95 ms | Unsupported queries |
|---|---|---|---|---|---|
| B0 exact identifier | 0.177 (1.000 on its 17) | 0.177 | 0.177 | 6.2 | 79 |
| B1 sparse BM25 | 0.781 | 0.748 | 0.756 | 16.3 | 18 |
| B2 dense BGE | 0.656 | 0.567 | 0.588 | 29.1 | 18 |
| B3 image CLIP | 0.281 (0.771 on its 35) | 0.183 | 0.207 | 53.0 | 61 |
| B4 fixed text RRF | 0.781 | 0.707 | 0.723 | 29.9 | 18 |
| B5 fixed multimodal RRF | 0.938 | 0.791 | 0.824 | 48.7 | 0 |
| P1 adaptive | 0.938 | 0.805 | 0.837 | 49.0 | 0 |
| **P2 adaptive + verification** | **0.938** | **0.807** | **0.839** | 46.5 | 0 |

* P2 vs B4: Recall@10 +0.156 [0.095, 0.217], MRR@10 +0.100 [0.030, 0.171]. Most of the gap is the 18 photo-only queries, which a text-only method cannot answer.
* P2 vs B5: Recall@10 +0.000 [−0.033, 0.028], MRR@10 +0.017 [−0.024, 0.056]. **Not significant**: adaptive planning does not beat a fixed multimodal RRF on this dataset.
* Ablations: removing the exact-identifier union costs −0.017 MRR [−0.043, 0.000]. Adaptive widening changes nothing at this corpus size. **Uniform channel weights beat the seed weights** (+0.028 MRR [0.006, 0.054]), so the seed weights are not optimal and should be re-tuned on the validation split.
* Applicability verification over 106 rule-derived cases (77 retrieved): P2 makes 17 decisive `CRITERIA_MATCHED` calls with **0 false decisive outputs** and abstains (`NEEDS_VERIFICATION`) on 78 %. A naive "identifier present → affected" rule makes 27 decisive calls, 13 of them wrong (48 %).
* No-match control (11 real out-of-corpus notices): no `CRITERIA_MATCHED` result in any top-10.
* Same-image control (23 queries, reported separately): Recall@1 1.0 for B3 and P2, as expected when the query is the indexed image itself.
* Throughput, end to end through the search service: 34 QPS at concurrency 1 (p95 44 ms) and 51 QPS at concurrency 4 (p95 116 ms).

**ANN / index** — run `20261124T203647Z-ann-full-faf11d`, 61 871 points (1 871 real BGE vectors + labelled perturbed copies), 300 queries. Recall here is fidelity to exact search, not relevance.

| Sweep | Values → ANN recall@10 | p95 ms |
|---|---|---|
| HNSW `m` (ef_construct 100, hnsw_ef 64) | 8 → 0.881 · **16 → 0.982** · 32 → 0.994 | 4.1 · 4.5 · 4.8 |
| `ef_construct` | 64 → 0.980 · 100 → 0.982 · 200 → 0.982 | ≈ 4.4–4.9 |
| `hnsw_ef` | 32 → 0.964 · 64 → 0.982 · 128 → 0.989 · 256 → 0.993 | 4.2 · 4.2 · 5.0 · 5.5 |
| Filter selectivity | 1 % → 1.000 · 10 % → 1.000 · **50 % → 0.670** | 2.9 · 4.9 · 4.3 |
| Scalar INT8 | no rescore 0.926 · rescore 0.985 (float32 0.982) | 3.9 vs 4.6 |

* The default `m=16, ef_construct=100, hnsw_ef=64` is a sensible operating point: `m=32` buys +0.012 recall for ~15 % lower QPS.
* Filtered search is the weak spot. Small filters are answered exactly through the payload index, but a 50 % range filter goes through the HNSW graph with half of the neighbours filtered out, and fidelity drops to 0.67 at `hnsw_ef=64`. The production filters (active notice, opt-in) should be watched for this.
* INT8 without rescoring loses 5.6 points of fidelity. With rescoring it matches float32 at ~20 % higher QPS. It uses more disk in this setup because the original vectors are kept for rescoring.
* The real-only 1 871-point collection never builds an HNSW index (`hnsw_ready: false`). Qdrant serves it by full scan, which is why ANN sweeps use the scaled corpus.

**Reverse matching** — run `20261126T022048Z-reverse-full-c022b1`, 30 held-out real notices replayed against seeded synthetic inventories of 1 000 and 10 000 opted-in items. Budgets are per channel.

| Inventory | Mode | Budget 10 → 200 coverage | Alert precision | Alert recall (exact-model items) | Alert recall (all affected) | False alerts | p95 ms (budget 10 / 200) |
|---|---|---|---|---|---|---|---|
| 1 000 | ANN | 0.989 → 1.000 | 1.00 | 1.00 | 0.385 | 0 | 6.0 / 12.5 |
| 1 000 | exact audit | 0.989 → 1.000 | 1.00 | 1.00 | 0.385 | 0 | 5.5 / 12.4 |
| 10 000 | ANN | 0.989 → 1.000 | 1.00 | 1.00 | 0.373 | 0 | 19.8 / 29.0 |
| 10 000 | exact audit | 0.989 → 1.000 | 1.00 | 1.00 | 0.373 | 0 | 19.5 / 26.3 |

* ANN candidates matched the exact audit at every budget (fidelity 1.0), so the bounded ANN pass lost nothing relative to exact search at these sizes.
* Saturation: one notice was given 142–144 opted-in affected items, more than the per-channel budget at 10–100, so it is the only `saturated_notices` entry at those budgets. Mean coverage is 0.989 there and 1.000 at budget 200. If all other notices are fully covered, the saturated notice reaches about two thirds: copies with a model number are still found by the exact-identifier union, while semantic-only copies need a larger budget. Per-notice detail is recorded at the largest budget only. `budget_filled_notices` (30/30) only says the dense channel always returns a full page.
* Alert recall over all affected items is ~0.38 **by policy**: alerts require strict identifier evidence, so semantic-only copies become candidates but never alerts.
* Forward checking (one search per item) would take an extrapolated 22 s for 1 000 items and 249 s for 10 000 items, against 30 reverse notice checks in well under a second.

**Notebooks** — executed run `artifacts/notebooks/20261126T024606Z-full/` (all ten succeeded; HTML exports and `report.md` in that folder). Notebook 10 reads the three CLI runs above and reproduces their numbers. Notebooks 02, 03 and 07 add their own bounded experiments:

* 02, embedding models: on the test split (n = 32 text queries), BGE-small and E5-small-v2 tie at Recall@10 0.938, with MRR@10 0.795 vs 0.798. On validation (n = 41), E5 has a slightly higher MRR@10 (0.898 vs 0.877), but its Recall@10 CI does not clear BGE's. The notebook's switch rule therefore keeps BGE, the production default.
* 03, similarity metrics: BGE outputs are unit-norm (max \|L2² − (2 − 2cos)\| = 1.8e-6), so cosine, dot and Euclidean produce identical top-10 lists (overlap 1.0; Recall@10 0.934 on 198 queries). Zero vectors are rejected by the encoder.
* 07, INT8 on the 61 871-point scaled corpus (198 queries): fidelity is float32 0.984, INT8 without rescore 0.925, and INT8 with rescore 0.978–0.980. Oversampling only helps when combined with rescoring. On the 1 871-point real corpus every variant scores 1.0, because Qdrant searches below its indexing threshold by full scan and the quantized vectors are not exercised.

---

## 8. Quality gates

* **No handwritten comments** anywhere: `python3 scripts/check_no_comments.py` scans tracked and untracked files — Python via `tokenize` + AST docstrings, notebook code cells, TypeScript/TSX via the TypeScript compiler's comment ranges, YAML/TOML/shell/Make/Docker via quote-aware scanners (URL fragments and block scalars are not flagged), SQL and CSS. Recorded exclusions: `uv.lock`, `package-lock.json` (lockfiles), `next-env.d.ts` (generated by Next.js), `frontend/lib/api-schema.ts` (generated by openapi-typescript; it contains a generated header). Alembic migrations were generated and then stripped of the template comments. ESLint's `no-img-element` rule is disabled in config rather than with inline disable comments.
* Backend: Ruff, `ruff format`, mypy (strict-ish), pytest unit tests (deterministic fake encoders only in tests) and integration tests against real PostgreSQL and a throwaway Qdrant (`make test-integration`).
* Frontend: ESLint (Next core-web-vitals + TypeScript), `tsc --noEmit` with `strict` and `noUncheckedIndexedAccess`, Vitest, Playwright (desktop and Pixel 7 viewports).

**Latest results** (2026-11-25; Docker Compose stack built from this tree):

| Gate | Command | Result |
|---|---|---|
| Lint + format + no-comments scan | `make lint` | Ruff clean, 79 files formatted, ESLint clean; scanner: 193 files, 0 findings, 4 recorded exclusions |
| Type checks | `make typecheck` | mypy: no issues in 59 source files; `tsc --noEmit` clean |
| Backend unit tests | `make test` | 99 passed |
| Frontend unit tests | `make test` | 10 passed (Vitest) |
| Integration tests (real PostgreSQL + throwaway Qdrant) | `make test-integration` | 18 passed |
| End-to-end (Playwright, desktop + Pixel 7, against the containers) | `cd frontend && npx playwright test` | 18 passed |
| Notebooks | `make notebooks-smoke`, `make notebooks-run` | 10/10 succeeded in both profiles |
| Idempotent re-import | `make ingest` | 0 new, 0 jobs enqueued |
| Replay demo | `make reset-replay replay-demo`, run twice | 2 alerts (both demo users' A1652/A1642 items), then 0 new on the second replay |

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

* *iOS app.* `mobile/` is an addition beyond the specification. The Next.js web UI is unchanged and remains the reference interface; the Docker Compose stack does not build or run the mobile app.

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
