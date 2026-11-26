# Retrieval benchmark (test split)

Queries: 96 positive, 11 no-match, 24 recall groups, 3 repetitions.

Metrics are strict product-level (grade 2). Unsupported queries count as empty rankings in `all_queries`.

## Methods

| id | label | n | n_unsupported | recall@1 | recall@10 | mrr@10 | ndcg@10 | p95_ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B0 | Exact identifier lookup | 96 | 79 | 0.167 | 0.177 | 0.177 | 0.177 | 6.219 |
| B1 | Sparse BM25 only | 96 | 18 | 0.719 | 0.781 | 0.748 | 0.756 | 16.324 |
| B2 | Dense BGE only | 96 | 18 | 0.521 | 0.656 | 0.567 | 0.588 | 29.107 |
| B3 | CLIP image only | 96 | 61 | 0.135 | 0.281 | 0.183 | 0.207 | 52.962 |
| B4 | Fixed dense+sparse uniform RRF | 96 | 18 | 0.656 | 0.781 | 0.707 | 0.723 | 29.943 |
| B5 | Fixed multimodal uniform RRF | 96 | 0 | 0.698 | 0.938 | 0.791 | 0.824 | 48.692 |
| P1 | Adaptive weighted RRF + exact union | 96 | 0 | 0.729 | 0.938 | 0.805 | 0.837 | 49.005 |
| P2 | Adaptive + exact union + verification ranking | 96 | 0 | 0.729 | 0.938 | 0.807 | 0.839 | 46.534 |

## Validation sweep (description-only dense weight)

| dense_weight | sparse_weight | validation_recall@10 | n |
| --- | --- | --- | --- |
| 0.500 | 0.500 | 1.000 | 41 |
| 0.600 | 0.400 | 1.000 | 41 |
| 0.700 | 0.300 | 1.000 | 41 |
| 0.800 | 0.200 | 1.000 | 41 |

## Ablations

| id | recall@10 | delta_recall@10_vs_P2 | delta_recall@10_ci | mrr@10 | p95_ms |
| --- | --- | --- | --- | --- | --- |
| P2-no-exact | 0.927 | -0.010 | [-0.0319, 0.0000] | 0.790 | 44.861 |
| P2-uniform-weights | 0.938 | 0.000 | [-0.0316, 0.0326] | 0.836 | 42.652 |
| P2-no-widening | 0.938 | 0.000 | [0.0000, 0.0000] | 0.807 | 44.690 |
| P2-no-verify-rank | 0.938 | 0.000 | [0.0000, 0.0000] | 0.805 | 42.115 |

## Paired differences

| a | b | metric | mean_diff | ci_low | ci_high | groups |
| --- | --- | --- | --- | --- | --- | --- |
| P2 | B4 | recall@10 | 0.156 | 0.095 | 0.217 | 24 |
| P2 | B4 | mrr@10 | 0.100 | 0.030 | 0.171 | 24 |
| P2 | B5 | recall@10 | 0.000 | -0.033 | 0.028 | 24 |
| P2 | B5 | mrr@10 | 0.017 | -0.024 | 0.056 | 24 |
| P1 | B5 | recall@10 | 0.000 | -0.033 | 0.028 | 24 |
| P1 | B5 | mrr@10 | 0.014 | -0.025 | 0.054 | 24 |
| P2 | P1 | recall@10 | 0.000 | 0.000 | 0.000 | 24 |
| P2 | P1 | mrr@10 | 0.003 | -0.001 | 0.007 | 24 |

## Applicability verification

| method | precision | recall | f1 | decisive_outputs | false_decisive | false_decisive_rate |
| --- | --- | --- | --- | --- | --- | --- |
| p2 | 1.000 | 1.000 | 1.000 | 17 | 0 | 0.000 |
| naive_identifier_rule | 0.519 | 0.824 | 0.636 | 27 | 13 | 0.481 |

## No-match queries

```json
{
  "P2": {
    "n": 11,
    "any_criteria_matched_in_top10": 0.0,
    "share_results_insufficient_evidence": 0.0818,
    "share_results_needs_verification": 0.9182
  },
  "P1": {
    "n": 11,
    "any_criteria_matched_in_top10": 0.0,
    "share_results_insufficient_evidence": 0.1545,
    "share_results_needs_verification": 0.8455
  }
}
```

## Same-image tests (not used for claims)

| id | n | recall@1 | recall@10 |
| --- | --- | --- | --- |
| B3 | 23 | 1.000 | 1.000 |
| P2 | 23 | 1.000 | 1.000 |

## Throughput

| concurrency | queries | qps | p95_ms | failures |
| --- | --- | --- | --- | --- |
| 1 | 96 | 34.260 | 44.478 | 0 |
| 4 | 96 | 51.210 | 115.873 | 0 |


Plots: ablation_deltas.png, quality_vs_latency.png, recall_at_10_by_method.png, recall_by_modality.png
