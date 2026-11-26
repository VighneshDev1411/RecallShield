# ANN index benchmark

## builds

| collection | points | indexed_vectors | segments | status | optimizer_status | hnsw_ready | upload_s | build_s | disk_kb | m | ef_construct | tag | quantization | qdrant_resident_mb_after | qdrant_resident_delta_mb |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bench_ann_c9cfb2_m16_efc100 | 61871 | 61871 | 5 | green | ok | True | 8.340 | 9.360 | 813896 | 16 | 100 | m16_efc100 | none | 632.200 | 247.200 |
| bench_ann_c9cfb2_m8_efc100 | 61871 | 61440 | 5 | green | ok | True | 7.950 | 8.970 | 936032 | 8 | 100 | m8_efc100 | none | 692.000 | 57.300 |
| bench_ann_c9cfb2_m32_efc100 | 61871 | 61871 | 5 | green | ok | True | 8.790 | 10.810 | 724644 | 32 | 100 | m32_efc100 | none | 615.600 | 39.500 |
| bench_ann_c9cfb2_m16_efc64 | 61871 | 61871 | 5 | green | ok | True | 8.020 | 9.040 | 954752 | 16 | 64 | m16_efc64 | none | 753.700 | 174.300 |
| bench_ann_c9cfb2_m16_efc200 | 61871 | 61871 | 5 | green | ok | True | 9.140 | 12.210 | 632732 | 16 | 200 | m16_efc200 | none | 656.700 | 57.900 |
| bench_ann_c9cfb2_m16_efc100_int8 | 61871 | 61871 | 5 | green | ok | True | 7.920 | 8.940 | 899440 | 16 | 100 | m16_efc100_int8 | {"quantile": 0.99, "always_ram": true, "vectors_on_disk": true} | 797.400 | 422.200 |
| bench_ann_c9cfb2_real_only | 1871 | 0 | 5 | green | ok | False | 0.260 | 900.720 | 8008 | 16 | 100 | real_only | none | 329.800 | -106.900 |

## sweeps

| sweep | parameter | value | ann_recall_at_10 | queries | excluded_empty_exact | boundary_ties | p50_ms | p95_ms | qps | qps_concurrency | build_s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hnsw_m | m | 8 | 0.881 | 300 | 0 | 0 | 2.507 | 4.111 | 751.900 | 8 | 8.970 |
| hnsw_m | m | 16 | 0.982 | 300 | 0 | 0 | 3.062 | 4.465 | 715.500 | 8 | 9.360 |
| hnsw_m | m | 32 | 0.994 | 300 | 0 | 0 | 3.415 | 4.798 | 608.200 | 8 | 10.810 |
| ef_construct | ef_construct | 64 | 0.980 | 300 | 0 | 0 | 2.940 | 4.492 | 465.000 | 8 | 9.040 |
| ef_construct | ef_construct | 100 | 0.982 | 300 | 0 | 0 | 3.098 | 4.850 | 700.900 | 8 | 9.360 |
| ef_construct | ef_construct | 200 | 0.982 | 300 | 0 | 0 | 3.071 | 4.420 | 625.800 | 8 | 12.210 |
| hnsw_ef | hnsw_ef | 32 | 0.964 | 300 | 0 | 0 | 2.459 | 4.212 | 662.800 | 8 | — |
| hnsw_ef | hnsw_ef | 64 | 0.982 | 300 | 0 | 0 | 2.531 | 4.229 | 470.600 | 8 | — |
| hnsw_ef | hnsw_ef | 128 | 0.989 | 300 | 0 | 0 | 3.647 | 4.950 | 568.400 | 8 | — |
| hnsw_ef | hnsw_ef | 256 | 0.993 | 300 | 0 | 0 | 4.130 | 5.544 | 479.600 | 8 | — |
| candidate_k | k | 10 | 0.982 | 300 | — | — | — | 5.338 | 669.100 | — | — |
| candidate_k | k | 50 | 0.973 | 300 | — | — | — | 4.616 | 608.200 | — | — |
| candidate_k | k | 100 | 0.978 | 300 | — | — | — | 4.928 | 584.900 | — | — |
| candidate_k | k | 150 | 0.982 | 300 | — | — | — | 5.068 | 530.000 | — | — |
| filter | target_selectivity | 0.010 | 1.000 | 300 | 0 | 0 | 1.558 | 2.867 | 939.300 | 8 | — |
| filter | target_selectivity | 0.100 | 1.000 | 300 | 0 | 0 | 2.758 | 4.878 | 763.700 | 8 | — |
| filter | target_selectivity | 0.500 | 0.670 | 300 | 0 | 0 | 3.010 | 4.324 | 766.700 | 8 | — |

## quantization

| variant | oversampling | rescore | ann_recall_at_10 | queries | excluded_empty_exact | boundary_ties | p50_ms | p95_ms | qps | qps_concurrency | disk_kb | qdrant_resident_delta_mb |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| float32 | — | — | 0.982 | 300 | 0 | 0 | 3.122 | 4.592 | 679.500 | 8 | 813896 | 247.200 |
| int8_scalar | 1.000 | False | 0.926 | 300 | 0 | 0 | 2.453 | 3.856 | 896.400 | 8 | 899440 | 422.200 |
| int8_scalar | 1.000 | True | 0.985 | 300 | 0 | 0 | 2.506 | 3.865 | 830.900 | 8 | 899440 | 422.200 |
| int8_scalar | 2.000 | False | 0.926 | 300 | 0 | 0 | 2.265 | 3.911 | 915.200 | 8 | 899440 | 422.200 |
| int8_scalar | 2.000 | True | 0.986 | 300 | 0 | 0 | 2.612 | 4.024 | 832.600 | 8 | 899440 | 422.200 |
| int8_scalar | 4.000 | False | 0.926 | 300 | 0 | 0 | 2.484 | 3.982 | 809.700 | 8 | 899440 | 422.200 |
| int8_scalar | 4.000 | True | 0.986 | 300 | 0 | 0 | 2.425 | 3.938 | 855.600 | 8 | 899440 | 422.200 |


Plots: ann_recall_vs_p95.png, filter_selectivity.png, quantization_pareto.png
