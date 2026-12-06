# RecallShield AI Use Disclosure

Vignesh Pathak

## My project and responsibilities

RecallShield is my course project on how people can find relevant U.S. Consumer Product Safety Commission (CPSC) recall notices using an incomplete description, a photo, or a product identifier. I take responsibility for the design choices in the project and for explaining what the evaluation supports. One design choice is to use text and image similarity to find candidate notices, then check official applicability criteria in a separate step. For example, an exact model match can surface the right notice while the result still requires verification of the serial number. [Retrieval implementation](backend/app/retrieval/service.py) · [Verification implementation](backend/app/verification/evaluate.py)

## Where I used AI assistance

- A coding assistant drafted applicability rules for 26 recall notices using official CPSC notice text. The `make validate-curated` check verifies that cited excerpts appear in the source records. Checking whether each rule correctly interprets the notice requires manual review. The database uses the `manually_reviewed` status for those rules to demonstrate how confirmed criteria would behave. [Curated rules](data/curated/rules.yaml) · [Data provenance](README.md#3-data-provenance-and-curated-rules)
- A coding assistant produced the benchmark labels, which are pending manual review. The evaluation code computes the reported metrics from benchmark runs, and the repository includes the run outputs and executed notebooks. The text queries are derived from recall notices, and the reverse-search evaluation uses synthetic inventories. I use the results to compare retrieval methods under the recorded test conditions. [Benchmark dataset](research/datasets/benchmark_v1_manifest.json) · [Benchmark runs](artifacts/runs/) · [Executed notebook report](artifacts/notebooks/20261126T024606Z-full/report.md)
- Codex helped draft this disclosure using the repository documentation and artifacts.

## Models used by the application

RecallShield uses pretrained BGE-small and CLIP models to encode text and images for search. The retrieval pipeline combines those signals with BM25 and exact identifier lookup. The application checks recall applicability against structured criteria drawn from official notices. [Encoders](backend/app/embeddings/encoders.py) · [Architecture](README.md#2-architecture)
