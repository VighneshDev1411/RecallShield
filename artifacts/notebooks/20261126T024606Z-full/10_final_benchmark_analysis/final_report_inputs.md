# RecallShield final analysis inputs

Notebook run: 20261126T024606Z-full (full)

- retrieval: `20261124T205442Z-retrieval-full-d27ca3` (completed)
- ann: `20261124T203647Z-ann-full-faf11d` (completed)
- reverse: `20261126T022048Z-reverse-full-c022b1` (completed)

| claim | estimate | ci | supported | run_id |
| --- | --- | --- | --- | --- |
| P2 - B4 recall@10 | 0.156 | [0.095, 0.217] | True | 20261124T205442Z-retrieval-full-d27ca3 |
| P2 - B4 mrr@10 | 0.100 | [0.030, 0.171] | True | 20261124T205442Z-retrieval-full-d27ca3 |
| P2 - B5 recall@10 | 0.000 | [-0.033, 0.028] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| P2 - B5 mrr@10 | 0.017 | [-0.024, 0.056] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| P1 - B5 recall@10 | 0.000 | [-0.033, 0.028] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| P1 - B5 mrr@10 | 0.014 | [-0.025, 0.054] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| P2 - P1 recall@10 | 0.000 | [0.000, 0.000] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| P2 - P1 mrr@10 | 0.003 | [-0.001, 0.007] | False | 20261124T205442Z-retrieval-full-d27ca3 |
| False decisive rate: P2 vs naive identifier rule | 0.0 vs 0.4815 | n/a (counts) | True | 20261124T205442Z-retrieval-full-d27ca3 |
| HNSW m=16 ef=64 ANN recall@10 (fidelity) | 0.982 | n/a | — | 20261124T203647Z-ann-full-faf11d |
| INT8 fastest setting fidelity | 0.926 | n/a | — | 20261124T203647Z-ann-full-faf11d |
| Reverse coverage at budget 200 (1000 items) | 1.000 | n/a | — | 20261126T022048Z-reverse-full-c022b1 |
| Reverse coverage at budget 200 (10000 items) | 1.000 | n/a | — | 20261126T022048Z-reverse-full-c022b1 |


Limitations: synthetic text queries derived from notice text; alternate official images instead of independent photos; assistant-drafted curated rules pending manual review; synthetic inventories; single-host measurements.