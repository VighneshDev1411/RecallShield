# RecallShield: Finding Product Recalls from What You Have

RecallShield is a search system for official U.S. Consumer Product Safety Commission (CPSC) recall notices. A person can search with whatever they have on hand: a short description, a photo, a model number, a UPC barcode or a line from a receipt. The system searches 1,871 official notices with four search channels (exact identifier lookup, BM25 keywords, BGE text embeddings and CLIP image embeddings) and combines their results with weighted Reciprocal Rank Fusion (RRF).

Finding a similar notice is not the same as knowing a product is affected. A separate verification step checks each official condition in the notice (model, serial number, dates, region) and marks it as met, not met or unknown. Users can also save the products they own. When a new notice arrives, the system checks it against those products and shows an alert in the app.

Results are a discovery aid, not an official decision. A "Potential match" never means the product is recalled, and no result never means it is safe. Always confirm with the official CPSC notice.

**Demo video:** [Watch the presentation and live demo](https://uofi.box.com/s/5uwjrwa8xgq2ljwoozuhzi40s5ucxvb4)

## 1. Team Information

| Member | Contributions |
| --- | --- |
| Vignesh Pathak | Project idea and specification, design direction and feature decisions, testing of the system and the app, review of the evaluation results, presentation and demo video. |

I used an AI coding assistant throughout the project, including to write and debug code, draft the curated rules and benchmark labels, and write documentation. More details are in [AI_USAGE.md](AI_USAGE.md).

## 2. Project Description

### Problem

Recall notices are published as long text pages. People rarely know the exact notice to look for. They usually have only a vague description, a photo, or a model number printed on the back of a product. Keyword search misses notices that use different words. Image or text similarity finds products that look alike but are not the recalled ones. Many notices only apply to certain models, serial ranges or sale dates, so a similar product is often not an affected product.

### Objectives

1. Find the right recall notice from incomplete input: text, photo, model number, UPC or receipt line.
2. Choose search channels and weights based on what the user gave, and combine them with weighted RRF.
3. Check each notice's official conditions separately, and only call a product matched when the evidence supports it.
4. Watch a user's saved products and alert them when a new matching notice arrives, without false alerts.
5. Measure retrieval quality, vector index settings and reverse matching on a fixed benchmark with held-out test data.

### Main Functionality

- **Search:** Search by description, photo, model number or UPC, or receipt line. Each result card shows a status (Criteria matched, Potential match, Identifier conflict, Weak evidence) and the official photo.
- **Search trace:** "How this search ran" shows which channels ran, how many results each returned, the fusion weights and how many milliseconds each step took.
- **Why this matched:** Shows how a result was found (exact identifier, semantic rank, keyword rank), the identifier evidence and each official condition, quoted from the notice.
- **Recall details:** Official photos, hazard, remedy, products in the notice and a link to the notice on cpsc.gov.
- **Input checks:** A model number that no notice lists, or a UPC with a wrong check digit, is flagged. It is used only as search text, never as proof.
- **My items and alerts:** Signed-in users save products and turn watching on or off. New notices are matched against watched items, and alerts appear in the app within seconds, without reloading the page.
- **Research page:** Shows the measured benchmark results from the saved runs.

## 3. Datasets and System Functionalities

| Dataset | Usage in this project | Source |
| --- | --- | --- |
| CPSC recall snapshot | 1,871 notices with recall dates from 2022-01-01 to 2026-11-24, downloaded in 59 monthly windows. One notice (Anker power banks, 2024-10-17) is held back and added later in the live alert demo. Up to 3 official images per notice are downloaded and indexed. | [CPSC Recalls API](https://www.saferproducts.gov/RestWebServices/Recall?format=json), public U.S. government data |
| Out-of-corpus snapshot | Real notices from 2020 to 2021 that are not indexed. Used only as "no match" test queries. | CPSC Recalls API |
| Curated rules | Applicability rules for 26 real notices (power banks from five brands, UPC lists, serial ranges, sale and manufacture date windows). Every quoted excerpt is checked to appear word for word in the source record. | [data/curated/rules.yaml](data/curated/rules.yaml) |
| Benchmark | 784 queries over 141 recall groups, plus 106 rule-based applicability cases. Split 60/20/20 by manufacturer family, so one company's notices never appear in two splits. | [research/datasets/](research/datasets/) |
| Demo inventory | Made-up household items, each marked as synthetic. | [data/curated/demo_inventory.yaml](data/curated/demo_inventory.yaml) |

The snapshot manifest, with a SHA-256 checksum for every monthly window, is committed in [data/manifests/](data/manifests/). The raw JSON (5.8 MB) and the downloaded images are not stored in git. `make acquire` downloads them again, and checksums are verified on every load.

### Assumptions

- Official notice text and images describe the recalled products well enough to search them.
- Model numbers and UPCs are the strongest evidence that a product is affected. Text and image similarity only suggest candidates.
- The CPSC structured model field is empty for every notice in this snapshot, so model numbers are extracted from the notice text with patterns. These extracted numbers are not trusted on their own.
- A purchase date cannot prove a manufacture date. It can only rule one out.

### System Components

The system has five parts:
- import of the CPSC snapshot into PostgreSQL;
- embedding: BGE-small for text, FastEmbed BM25 for keywords, CLIP for images;
- vector storage and search in Qdrant with HNSW indexes;
- a query planner with weighted RRF fusion, followed by rule-based verification;
- a background worker for indexing and reverse matching, the API and the web app.

## 4. System Architecture

```mermaid
flowchart LR
  subgraph Local["Local machine (Docker Compose, ports on 127.0.0.1)"]
    UI["Web app (React Native Web)"] -->|"text, photo, model / UPC, receipt line"| API["FastAPI API"]
    API --> P["Query planner"]
    P --> X["Exact model / UPC lookup (PostgreSQL)"]
    P --> D["Dense text: BGE-small 384-d"]
    P --> S["Keywords: BM25 sparse"]
    P --> V["Image: CLIP 512-d"]
    D & S & V --> Q[("Qdrant HNSW collections")]
    X & Q --> F["Weighted RRF, k = 60"]
    F --> VER["Verification: met / not met / unknown"]
    VER --> API
    CPSC["CPSC snapshot"] --> ING["Import with checksums"] --> PG[("PostgreSQL")]
    PG --> W["Worker: index text and images"] --> Q
    W --> RM["Reverse match against watched items"] --> AL["Alerts"]
    AL --> PG
    UI -.->|"checks for alerts every 6 s"| API
  end
```

### How the Pipeline Works

- **Import and indexing:** Each notice is stored in PostgreSQL with its version history. The worker then embeds the product text with BGE-small (384 dimensions) and BM25, and each official image with CLIP (512 dimensions). It writes them to Qdrant. Every Qdrant point uses the same ID as its PostgreSQL row, so the vector index can be rebuilt at any time.
- **Search:** The planner picks channels and weights from the input type. For example, a description uses dense 0.70 and keywords 0.30, and a photo uses the image channel only. A confirmed model number or a valid UPC adds an exact SQL lookup. Each channel's ranked list is combined with weighted RRF: `score = sum of weight / (60 + rank)`.
- **Verification:** For each candidate, the official rules (model, brand, UPC, serial range, dates, region) are checked as true, false or unknown. Only rules from structured data or reviewed rules can decide the result. The final status is Criteria matched, Needs verification, Identifier conflict or Insufficient evidence.
- **Reverse matching and alerts:** When a new notice is indexed, the worker searches the watched items with the notice's own vectors and adds exact identifier matches. It then runs the same verification. An alert is created only for strict identifier evidence, and each item gets at most one alert per notice.

For more details, see [docs/technical_details.md](docs/technical_details.md).

## 5. Implementation Details

| Part | Choice |
| --- | --- |
| Vector database | Qdrant v1.20.2: `recall_products` (dense 384 cosine + BM25 sparse with IDF), `recall_images` (CLIP 512 cosine), `inventory` (watched items); HNSW m = 16, ef_construct = 100, hnsw_ef = 64, full precision |
| Database | PostgreSQL 17, the source of truth; Qdrant holds only rebuildable vectors |
| Embedding models | `BAAI/bge-small-en-v1.5` @ `5c38ec7c`; FastEmbed `Qdrant/bm25` @ `22b8d2af`; `openai/clip-vit-base-patch32` @ `3d74acf9` |
| Fusion | Weighted RRF with k = 60, weights per input type, ties broken by product ID; exact identifier hits are added to the vector results |
| Verification | Rule kinds: model, brand, UPC, exact serial, serial prefix, serial range, sale date, manufacture date, region, manufacturer check; any condition group that is fully met gives "Criteria matched" |
| Backend | Python 3.12, FastAPI 0.165, SQLAlchemy 2.1 (async); worker with a durable job queue (retries, dead letters) |
| Web app | Expo SDK 58, React Native 0.88 and React Native Web, TypeScript; desktop layout with a sidebar, plus a single-column layout for narrow windows |
| Infrastructure | Docker Compose; all ports bound to 127.0.0.1 |
| Evaluation | Benchmark scripts in `research/`, 10 Jupyter notebooks, 95% bootstrap confidence intervals by query group |

### Design Decisions

- Kept "find the notice" and "does it apply" as two separate steps, so that a similar product is never shown as an affected one.
- Combined four search channels, because each input type needs a different one. A photo needs CLIP, a model number needs exact lookup, and a vague description needs text embeddings and keywords.
- Added exact SQL lookup for model numbers and UPCs, because embeddings treat similar model numbers as nearly the same.
- Used three-valued verification (met, not met, unknown), so that the system says "needs verification" instead of guessing.
- Sent alerts only on strict identifier evidence, because the similarity thresholds are not calibrated.
- Used a frozen snapshot with checksums, so that the benchmarks can be repeated. The scheduled live sync exists but is off by default.
- Split the benchmark by manufacturer family, to avoid the test set leaking into tuning.
- Used PostgreSQL as the source of truth and a durable job queue for indexing and matching, so that no work is lost if a process stops.

The reasoning behind these decisions is documented in [docs/technical_details.md](docs/technical_details.md).

## 6. Installation and Execution

### Requirements

- Docker Desktop with Compose v2 and at least 8 GB of memory for the Docker VM.
- About 8 GB of free disk: Docker images about 3 GB, models about 1.3 GB, official images about 1.2 GB.
- `make`, and Node 24 for the web app.
- An internet connection for the first setup.

It was tested on an Apple M4 laptop with 16 GB of memory, using CPU only.

### Initial Setup

```bash
git clone <this repo>
cd RecallShield
make setup                 # creates .env with random local passwords, builds images, downloads the pinned models
make up                    # starts PostgreSQL, Qdrant, the API and the worker, and waits until they are ready
docker compose run --rm cli acquire --start 2022-01-01 --end 2026-11-24   # downloads the CPSC snapshot
make ingest SNAPSHOT=latest   # imports the notices, then indexes text and images
make seed-demo             # creates the demo users and the demo inventory
make web-setup             # installs the web app's dependencies
```

The first import takes a while, because every notice and image is encoded on the CPU.

### Running the Demo

1. Start the system with `make up`, if it is not already running.
2. Build and serve the web app with `make web-build`, then open http://localhost:8090.
3. Sign in with `demo@recallshield.local` and the `DEMO_USER_PASSWORD` value from `.env`.
4. Try these searches:
   - "small black portable charger";
   - "fitbit ionic smartwatch" with model `FB503`;
   - the receipt line `ANKER PWRCORE 10K A1263 BLK 27.99`;
   - a product photo.
5. To show a live alert, open the Alerts page and run `make replay-demo` in a terminal. This adds the held-back Anker notice. An alert for the matching demo item appears within seconds. Run `make reset-replay` to repeat it.
6. Stop everything with `make down`. Your data is kept. Deleting it is a separate command, `make reset-data`, which asks for confirmation.

`make web-dev` runs the same app as a development server on port 8090. `make web-demo` builds it already signed in to the demo account, for recording a demo.

### Running Tests

- `make test`: backend unit tests (pytest) and the web unit tests (Vitest and Jest).
- `make test-integration`: tests against a real PostgreSQL and a temporary Qdrant.
- `make lint` and `make typecheck`: Ruff, ESLint, mypy and `tsc`, plus a scanner that checks that the code has no comments.
- `make notebooks-smoke`: runs all 10 notebooks on a small profile.

## 7. Evaluation

### Evaluation Methodology

The benchmark has 784 queries built from the frozen corpus (seed 42):
- vague descriptions, misspellings, exact and partial model numbers, UPCs, confusing same-brand products, photos (another official image of the same notice) and photo plus text;
- 58 real notices that are not in the index, as "no match" queries.

Weights were tuned on the validation split only, then frozen for the held-out test split. Each method was run 3 times. The confidence intervals are 95% bootstrap intervals by recall group.

The methods are:
- B0 to B5: single channels and fixed fusion;
- P1: adaptive planner;
- P2: the full system, adaptive planner plus verification.

**Held-out test (96 queries over 24 recall groups)** ([results](artifacts/runs/20261124T205442Z-retrieval-full-d27ca3/report.md)):

| Method | Recall@10 | MRR@10 | nDCG@10 | p95 latency (ms) |
| --- | --- | --- | --- | --- |
| B0 exact identifier only | 0.177 | 0.177 | 0.177 | 6.2 |
| B1 BM25 keywords | 0.781 | 0.748 | 0.756 | 16.3 |
| B2 BGE dense text | 0.656 | 0.567 | 0.588 | 29.1 |
| B3 CLIP image | 0.281 | 0.183 | 0.207 | 53.0 |
| B4 fixed text RRF | 0.781 | 0.707 | 0.723 | 29.9 |
| B5 fixed multimodal RRF | 0.938 | 0.791 | 0.824 | 48.7 |
| P1 adaptive planner | 0.938 | 0.805 | 0.837 | 49.0 |
| **P2 adaptive planner + verification (this system)** | **0.938** | **0.807** | **0.839** | 46.5 |

B0 and B3 can only answer some of the queries. B0 reaches Recall@10 1.000 on the 17 queries it supports, and B3 reaches 0.771 on its 35.

### What Worked

- **Multimodal search:** The full system beat text-only fusion (B4) by +0.156 Recall@10 [0.095, 0.217] and +0.100 MRR@10 [0.030, 0.171]. Most of the gain comes from the photo queries, which text-only methods cannot answer.
- **Verification:** On 106 rule-based cases, the system made 17 "Criteria matched" calls with 0 wrong. It said "needs verification" on 78% of cases. A simple "identifier found means affected" rule made 27 such calls, and 13 of them (48%) were wrong.
- **No-match control:** None of the 11 real out-of-corpus notices received a "Criteria matched" result in any top 10.
- **Reverse matching:** On synthetic inventories of 1,000 and 10,000 watched items, bounded ANN search found the same candidates as an exact scan at every budget. Alert precision was 1.00 with 0 false alerts, and every affected item with an exact model number was alerted ([results](artifacts/runs/20261126T022048Z-reverse-full-c022b1/report.md)). Checking 30 new notices this way took well under a second. Checking each item forward would take about 22 s for 1,000 items and 249 s for 10,000.
- **Index settings:** On a 61,871-point scaled corpus, the default HNSW settings (m = 16, hnsw_ef = 64) kept 0.982 of exact-search results with a p95 of about 4.5 ms. INT8 quantization with rescoring matched float32 (0.985) at about 20% higher throughput ([results](artifacts/runs/20261124T203647Z-ann-full-faf11d/report.md)).
- **Speed:** End to end, the search service handled 34 queries per second at concurrency 1 (p95 44 ms) and 51 at concurrency 4 (p95 116 ms).

### What Did Not Work as Expected

- The adaptive planner (P2) did not clearly beat fixed multimodal fusion (B5). The difference was +0.000 Recall@10 [−0.033, 0.028] and +0.017 MRR@10 [−0.024, 0.056], which is not significant.
- Uniform channel weights scored higher than the starting weights (+0.028 MRR [0.006, 0.054]), so the weights should be tuned again on the validation split.
- Adaptive widening, which searches deeper when there are too few results, changed nothing at this corpus size.
- Filtered vector search is weak when the filter keeps half the points: fidelity to exact search dropped to 0.670.
- With only 1,871 real points, Qdrant never builds an HNSW graph and searches by full scan. The index experiments therefore needed a scaled corpus of real vectors plus labelled perturbed copies.
- Alert recall over all affected items was about 0.38, by design. Items without a matching model number become candidates, but never alerts.

### Limitations

- The CPSC structured model field is empty in this snapshot, so model numbers come from pattern extraction over text. Most notices therefore end at "needs verification".
- The curated rules and all benchmark labels were drafted with an AI coding assistant, with machine-checked source excerpts. They are pending manual review.
- Text queries are generated from notice text, photo queries are other official images of the same notice, and the inventories are synthetic. Absolute scores are therefore optimistic. Comparisons between methods are the more meaningful result.
- Images cannot verify serial numbers or manufacture dates, and a frozen snapshot can miss newer notices.
- All timings come from one laptop (Apple M4, CPU, Docker with 8 GB of memory), not from a production setup.

Further analysis is available in [docs/technical_details.md](docs/technical_details.md) and in the [executed notebooks](artifacts/notebooks/20261126T024606Z-full/report.md).

### Reproducing the Results

Each benchmark writes a new folder under `artifacts/runs/` and never changes the live indexes. Each folder has a manifest (code version, dataset and snapshot hashes, model revisions, hardware), the per-query results, plots and a `report.md`:
- `make benchmark` runs the retrieval benchmark;
- `make benchmark-index` runs the vector index benchmark;
- `make benchmark-reverse` runs the reverse matching benchmark.

`make notebooks-run` runs the 10 notebooks, and notebook 10 reproduces the numbers above from the saved runs. The three runs cited here and the executed notebooks are committed in the repository.
