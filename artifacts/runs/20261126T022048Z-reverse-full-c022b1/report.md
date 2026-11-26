# Reverse matching benchmark

## withheld_notices

| recall_source_id | curated_rules |
| --- | --- |
| 10067 | True |
| 10115 | True |
| 10311 | True |
| 9214 | True |
| 9623 | True |
| 9663 | True |
| 9747 | True |
| 9991 | True |
| 10043 | False |
| 10046 | False |
| 10114 | False |
| 10392 | False |
| 10407 | False |
| 10469 | False |
| 10655 | False |
| 10665 | False |
| 10758 | False |
| 10794 | False |
| 10826 | False |
| 10827 | False |
| 11017 | False |
| 11054 | False |
| 9220 | False |
| 9348 | False |
| 9349 | False |
| 9358 | False |
| 9427 | False |
| 9498 | False |
| 9672 | False |
| 9776 | False |

## inventories

| size | collection | points | indexed_vectors | encode_upload_s | ready_s |
| --- | --- | --- | --- | --- | --- |
| 1000 | bench_rev_c247d7_1000 | 1000 | 1000 | 2.190 | 2.190 |
| 10000 | bench_rev_c247d7_10000 | 10000 | 19728 | 16.970 | 16.970 |

## reverse

| inventory_size | mode | budget | notices | coverage | ann_fidelity_vs_exact | alert_precision | alert_recall_all_affected | alert_recall_exact_model_affected | false_alerts | saturated_notices | budget_filled_notices | qdrant_calls | p50_ms | p95_ms | notices_per_s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1000 | ann | 10 | 30 | 0.989 | 1.000 | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 4.742 | 6.044 | 191.770 |
| 1000 | ann | 25 | 30 | 0.989 | 1.000 | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 5.612 | 6.861 | 175.880 |
| 1000 | ann | 50 | 30 | 0.989 | 1.000 | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 6.086 | 11.164 | 149.750 |
| 1000 | ann | 100 | 30 | 0.989 | 1.000 | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 6.532 | 8.230 | 148.210 |
| 1000 | ann | 200 | 30 | 1.000 | 1.000 | 1.000 | 0.385 | 1.000 | 0 | 0 | 30 | 60 | 7.968 | 12.467 | 113.080 |
| 1000 | audit | 10 | 30 | 0.989 | — | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 4.709 | 5.510 | 212.320 |
| 1000 | audit | 25 | 30 | 0.989 | — | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 5.085 | 6.288 | 199.180 |
| 1000 | audit | 50 | 30 | 0.989 | — | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 5.742 | 7.678 | 170.380 |
| 1000 | audit | 100 | 30 | 0.989 | — | 1.000 | 0.385 | 1.000 | 0 | 1 | 30 | 60 | 7.230 | 9.617 | 133.110 |
| 1000 | audit | 200 | 30 | 1.000 | — | 1.000 | 0.385 | 1.000 | 0 | 0 | 30 | 60 | 9.249 | 12.427 | 102.210 |
| 10000 | ann | 10 | 30 | 0.989 | 1.000 | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 16.304 | 19.810 | 58.550 |
| 10000 | ann | 25 | 30 | 0.989 | 1.000 | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 14.591 | 17.122 | 66.800 |
| 10000 | ann | 50 | 30 | 0.989 | 1.000 | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 14.880 | 17.486 | 65.550 |
| 10000 | ann | 100 | 30 | 0.989 | 1.000 | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 16.998 | 20.926 | 57.400 |
| 10000 | ann | 200 | 30 | 1.000 | 1.000 | 1.000 | 0.373 | 1.000 | 0 | 0 | 30 | 60 | 20.653 | 28.970 | 36.880 |
| 10000 | audit | 10 | 30 | 0.989 | — | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 14.919 | 19.541 | 63.810 |
| 10000 | audit | 25 | 30 | 0.989 | — | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 16.157 | 18.737 | 60.840 |
| 10000 | audit | 50 | 30 | 0.989 | — | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 19.003 | 22.170 | 52.360 |
| 10000 | audit | 100 | 30 | 0.989 | — | 1.000 | 0.373 | 1.000 | 0 | 1 | 30 | 60 | 19.863 | 23.014 | 49.580 |
| 10000 | audit | 200 | 30 | 1.000 | — | 1.000 | 0.373 | 1.000 | 0 | 0 | 30 | 60 | 21.388 | 26.307 | 45.950 |

## forward_comparison

| inventory_size | sampled_affected_items | forward_recall_at_10 | forward_mean_ms | extrapolated_full_inventory_s | note |
| --- | --- | --- | --- | --- | --- |
| 1000 | 100 | 1.000 | 21.829 | 21.800 | Forward cost is extrapolated from the sampled per-item latency; one query per item. |
| 10000 | 100 | 1.000 | 24.909 | 249.100 | Forward cost is extrapolated from the sampled per-item latency; one query per item. |

## per_notice_at_max_budget

| inventory_size | mode | budget | recall_source_id | affected_eligible | found | candidates | alerts | saturated | budget_filled |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1000 | ann | 200 | 10067 | 142 | 142 | 228 | 47 | False | True |
| 1000 | ann | 200 | 10115 | 4 | 4 | 232 | 2 | False | True |
| 1000 | ann | 200 | 10311 | 3 | 3 | 226 | 1 | False | True |
| 1000 | ann | 200 | 9214 | 2 | 2 | 358 | 1 | False | True |
| 1000 | ann | 200 | 9623 | 1 | 1 | 356 | 1 | False | True |
| 1000 | ann | 200 | 9663 | 1 | 1 | 283 | 1 | False | True |
| 1000 | ann | 200 | 9747 | 1 | 1 | 282 | 1 | False | True |
| 1000 | ann | 200 | 9991 | 2 | 2 | 253 | 1 | False | True |
| 1000 | ann | 200 | 10043 | 2 | 2 | 322 | 1 | False | True |
| 1000 | ann | 200 | 10046 | 4 | 4 | 308 | 2 | False | True |
| 1000 | ann | 200 | 10114 | 1 | 1 | 304 | 1 | False | True |
| 1000 | ann | 200 | 10392 | 1 | 1 | 275 | 0 | False | True |
| 1000 | ann | 200 | 10407 | 3 | 3 | 310 | 1 | False | True |
| 1000 | ann | 200 | 10469 | 2 | 2 | 331 | 0 | False | True |
| 1000 | ann | 200 | 10655 | 3 | 3 | 314 | 1 | False | True |
| 1000 | ann | 200 | 10665 | 2 | 2 | 331 | 1 | False | True |
| 1000 | ann | 200 | 10758 | 3 | 3 | 298 | 1 | False | True |
| 1000 | ann | 200 | 10794 | 4 | 4 | 329 | 2 | False | True |
| 1000 | ann | 200 | 10826 | 1 | 1 | 318 | 1 | False | True |
| 1000 | ann | 200 | 10827 | 4 | 4 | 337 | 2 | False | True |
| 1000 | ann | 200 | 11017 | 4 | 4 | 329 | 2 | False | True |
| 1000 | ann | 200 | 11054 | 1 | 1 | 320 | 1 | False | True |
| 1000 | ann | 200 | 9220 | 1 | 1 | 320 | 1 | False | True |
| 1000 | ann | 200 | 9348 | 2 | 2 | 335 | 1 | False | True |
| 1000 | ann | 200 | 9349 | 2 | 2 | 306 | 1 | False | True |
| 1000 | ann | 200 | 9358 | 2 | 2 | 338 | 1 | False | True |
| 1000 | ann | 200 | 9427 | 2 | 2 | 315 | 1 | False | True |
| 1000 | ann | 200 | 9498 | 1 | 1 | 292 | 1 | False | True |
| 1000 | ann | 200 | 9672 | 2 | 2 | 315 | 1 | False | True |
| 1000 | ann | 200 | 9776 | 2 | 2 | 291 | 1 | False | True |
| 1000 | audit | 200 | 10067 | 142 | 142 | 228 | 47 | False | True |
| 1000 | audit | 200 | 10115 | 4 | 4 | 232 | 2 | False | True |
| 1000 | audit | 200 | 10311 | 3 | 3 | 226 | 1 | False | True |
| 1000 | audit | 200 | 9214 | 2 | 2 | 358 | 1 | False | True |
| 1000 | audit | 200 | 9623 | 1 | 1 | 356 | 1 | False | True |
| 1000 | audit | 200 | 9663 | 1 | 1 | 283 | 1 | False | True |
| 1000 | audit | 200 | 9747 | 1 | 1 | 282 | 1 | False | True |
| 1000 | audit | 200 | 9991 | 2 | 2 | 253 | 1 | False | True |
| 1000 | audit | 200 | 10043 | 2 | 2 | 322 | 1 | False | True |
| 1000 | audit | 200 | 10046 | 4 | 4 | 308 | 2 | False | True |
| 1000 | audit | 200 | 10114 | 1 | 1 | 304 | 1 | False | True |
| 1000 | audit | 200 | 10392 | 1 | 1 | 275 | 0 | False | True |
| 1000 | audit | 200 | 10407 | 3 | 3 | 310 | 1 | False | True |
| 1000 | audit | 200 | 10469 | 2 | 2 | 331 | 0 | False | True |
| 1000 | audit | 200 | 10655 | 3 | 3 | 314 | 1 | False | True |
| 1000 | audit | 200 | 10665 | 2 | 2 | 331 | 1 | False | True |
| 1000 | audit | 200 | 10758 | 3 | 3 | 298 | 1 | False | True |
| 1000 | audit | 200 | 10794 | 4 | 4 | 329 | 2 | False | True |
| 1000 | audit | 200 | 10826 | 1 | 1 | 318 | 1 | False | True |
| 1000 | audit | 200 | 10827 | 4 | 4 | 337 | 2 | False | True |
| 1000 | audit | 200 | 11017 | 4 | 4 | 329 | 2 | False | True |
| 1000 | audit | 200 | 11054 | 1 | 1 | 320 | 1 | False | True |
| 1000 | audit | 200 | 9220 | 1 | 1 | 320 | 1 | False | True |
| 1000 | audit | 200 | 9348 | 2 | 2 | 335 | 1 | False | True |
| 1000 | audit | 200 | 9349 | 2 | 2 | 306 | 1 | False | True |
| 1000 | audit | 200 | 9358 | 2 | 2 | 338 | 1 | False | True |
| 1000 | audit | 200 | 9427 | 2 | 2 | 315 | 1 | False | True |
| 1000 | audit | 200 | 9498 | 1 | 1 | 292 | 1 | False | True |
| 1000 | audit | 200 | 9672 | 2 | 2 | 315 | 1 | False | True |
| 1000 | audit | 200 | 9776 | 2 | 2 | 291 | 1 | False | True |
| 10000 | ann | 200 | 10067 | 144 | 144 | 228 | 48 | False | True |
| 10000 | ann | 200 | 10115 | 2 | 2 | 223 | 1 | False | True |
| 10000 | ann | 200 | 10311 | 2 | 2 | 241 | 1 | False | True |
| 10000 | ann | 200 | 9214 | 3 | 3 | 344 | 1 | False | True |
| 10000 | ann | 200 | 9623 | 3 | 3 | 362 | 1 | False | True |
| 10000 | ann | 200 | 9663 | 3 | 3 | 363 | 1 | False | True |
| 10000 | ann | 200 | 9747 | 2 | 2 | 332 | 1 | False | True |
| 10000 | ann | 200 | 9991 | 1 | 1 | 252 | 1 | False | True |
| 10000 | ann | 200 | 10043 | 2 | 2 | 370 | 1 | False | True |
| 10000 | ann | 200 | 10046 | 4 | 4 | 359 | 2 | False | True |
| 10000 | ann | 200 | 10114 | 4 | 4 | 325 | 2 | False | True |
| 10000 | ann | 200 | 10392 | 2 | 2 | 316 | 1 | False | True |
| 10000 | ann | 200 | 10407 | 2 | 2 | 389 | 1 | False | True |
| 10000 | ann | 200 | 10469 | 4 | 4 | 327 | 2 | False | True |
| 10000 | ann | 200 | 10655 | 4 | 4 | 346 | 2 | False | True |
| 10000 | ann | 200 | 10665 | 3 | 3 | 343 | 1 | False | True |
| 10000 | ann | 200 | 10758 | 2 | 2 | 261 | 1 | False | True |
| 10000 | ann | 200 | 10794 | 2 | 2 | 369 | 1 | False | True |
| 10000 | ann | 200 | 10826 | 4 | 4 | 364 | 2 | False | True |
| 10000 | ann | 200 | 10827 | 4 | 4 | 366 | 2 | False | True |
| 10000 | ann | 200 | 11017 | 3 | 3 | 357 | 1 | False | True |
| 10000 | ann | 200 | 11054 | 4 | 4 | 365 | 2 | False | True |
| 10000 | ann | 200 | 9220 | 2 | 2 | 286 | 1 | False | True |
| 10000 | ann | 200 | 9348 | 4 | 4 | 360 | 2 | False | True |
| 10000 | ann | 200 | 9349 | 3 | 3 | 340 | 1 | False | True |
| 10000 | ann | 200 | 9358 | 3 | 3 | 378 | 1 | False | True |
| 10000 | ann | 200 | 9427 | 0 | 0 | 387 | 0 | False | True |
| 10000 | ann | 200 | 9498 | 3 | 3 | 355 | 1 | False | True |
| 10000 | ann | 200 | 9672 | 3 | 3 | 356 | 1 | False | True |
| 10000 | ann | 200 | 9776 | 3 | 3 | 310 | 1 | False | True |
| 10000 | audit | 200 | 10067 | 144 | 144 | 228 | 48 | False | True |
| 10000 | audit | 200 | 10115 | 2 | 2 | 223 | 1 | False | True |
| 10000 | audit | 200 | 10311 | 2 | 2 | 241 | 1 | False | True |
| 10000 | audit | 200 | 9214 | 3 | 3 | 344 | 1 | False | True |
| 10000 | audit | 200 | 9623 | 3 | 3 | 362 | 1 | False | True |
| 10000 | audit | 200 | 9663 | 3 | 3 | 363 | 1 | False | True |
| 10000 | audit | 200 | 9747 | 2 | 2 | 332 | 1 | False | True |
| 10000 | audit | 200 | 9991 | 1 | 1 | 252 | 1 | False | True |
| 10000 | audit | 200 | 10043 | 2 | 2 | 370 | 1 | False | True |
| 10000 | audit | 200 | 10046 | 4 | 4 | 359 | 2 | False | True |
| 10000 | audit | 200 | 10114 | 4 | 4 | 325 | 2 | False | True |
| 10000 | audit | 200 | 10392 | 2 | 2 | 316 | 1 | False | True |
| 10000 | audit | 200 | 10407 | 2 | 2 | 389 | 1 | False | True |
| 10000 | audit | 200 | 10469 | 4 | 4 | 327 | 2 | False | True |
| 10000 | audit | 200 | 10655 | 4 | 4 | 346 | 2 | False | True |
| 10000 | audit | 200 | 10665 | 3 | 3 | 343 | 1 | False | True |
| 10000 | audit | 200 | 10758 | 2 | 2 | 261 | 1 | False | True |
| 10000 | audit | 200 | 10794 | 2 | 2 | 369 | 1 | False | True |
| 10000 | audit | 200 | 10826 | 4 | 4 | 364 | 2 | False | True |
| 10000 | audit | 200 | 10827 | 4 | 4 | 366 | 2 | False | True |
| 10000 | audit | 200 | 11017 | 3 | 3 | 357 | 1 | False | True |
| 10000 | audit | 200 | 11054 | 4 | 4 | 365 | 2 | False | True |
| 10000 | audit | 200 | 9220 | 2 | 2 | 286 | 1 | False | True |
| 10000 | audit | 200 | 9348 | 4 | 4 | 360 | 2 | False | True |
| 10000 | audit | 200 | 9349 | 3 | 3 | 340 | 1 | False | True |
| 10000 | audit | 200 | 9358 | 3 | 3 | 378 | 1 | False | True |
| 10000 | audit | 200 | 9427 | 0 | 0 | 387 | 0 | False | True |
| 10000 | audit | 200 | 9498 | 3 | 3 | 355 | 1 | False | True |
| 10000 | audit | 200 | 9672 | 3 | 3 | 356 | 1 | False | True |
| 10000 | audit | 200 | 9776 | 3 | 3 | 310 | 1 | False | True |


Plots: reverse_coverage_vs_budget.png, reverse_coverage_vs_latency.png
