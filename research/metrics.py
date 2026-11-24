import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

K_VALUES = (1, 5, 10, 20)


def precision_at_k(ranked: Sequence[str], relevant: Mapping[str, int], k: int) -> float:
    top = list(ranked[:k])
    hits = sum(1 for item in top if relevant.get(item, 0) > 0)
    return hits / k


def recall_at_k(ranked: Sequence[str], relevant: Mapping[str, int], k: int) -> float | None:
    positives = [item for item, grade in relevant.items() if grade > 0]
    if not positives:
        return None
    hits = sum(1 for item in ranked[:k] if relevant.get(item, 0) > 0)
    return hits / len(positives)


def reciprocal_rank(ranked: Sequence[str], relevant: Mapping[str, int], k: int, strict_grade: int = 2) -> float | None:
    if not any(grade >= strict_grade for grade in relevant.values()):
        return None
    for position, item in enumerate(ranked[:k], start=1):
        if relevant.get(item, 0) >= strict_grade:
            return 1.0 / position
    return 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: Mapping[str, int], k: int) -> float | None:
    gains = sorted((grade for grade in relevant.values() if grade > 0), reverse=True)
    if not gains:
        return None
    dcg = sum(
        (2 ** relevant.get(item, 0) - 1) / math.log2(position + 1) for position, item in enumerate(ranked[:k], start=1)
    )
    ideal = sum((2**grade - 1) / math.log2(position + 1) for position, grade in enumerate(gains[:k], start=1))
    return dcg / ideal if ideal > 0 else None


def query_metrics(ranked: Sequence[str], relevant: Mapping[str, int]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    for k in K_VALUES:
        result[f"precision@{k}"] = precision_at_k(ranked, relevant, k)
        result[f"recall@{k}"] = recall_at_k(ranked, relevant, k)
        result[f"ndcg@{k}"] = ndcg_at_k(ranked, relevant, k)
    result["mrr@10"] = reciprocal_rank(ranked, relevant, 10)
    return result


def mean_defined(values: Sequence[float | None]) -> float | None:
    defined = [v for v in values if v is not None]
    return float(np.mean(defined)) if defined else None


def bootstrap_ci(
    values_by_group: Mapping[str, Sequence[float]], resamples: int = 1000, seed: int = 42, alpha: float = 0.05
) -> tuple[float, float] | None:
    groups = [list(v) for v in values_by_group.values() if v]
    if len(groups) < 2:
        return None
    rng = np.random.default_rng(seed)
    estimates = []
    for _ in range(resamples):
        chosen = rng.integers(0, len(groups), len(groups))
        pooled = [value for index in chosen for value in groups[index]]
        estimates.append(float(np.mean(pooled)))
    return float(np.quantile(estimates, alpha / 2)), float(np.quantile(estimates, 1 - alpha / 2))


def paired_bootstrap_difference(
    a_by_group: Mapping[str, Sequence[float]],
    b_by_group: Mapping[str, Sequence[float]],
    resamples: int = 1000,
    seed: int = 42,
) -> dict[str, float] | None:
    keys = sorted(set(a_by_group) & set(b_by_group))
    pairs = [
        (list(a_by_group[k]), list(b_by_group[k]))
        for k in keys
        if a_by_group[k] and len(a_by_group[k]) == len(b_by_group[k])
    ]
    if len(pairs) < 2:
        return None
    rng = np.random.default_rng(seed)
    observed = float(np.mean([x for a, _ in pairs for x in a]) - np.mean([x for _, b in pairs for x in b]))
    estimates = []
    for _ in range(resamples):
        chosen = rng.integers(0, len(pairs), len(pairs))
        a_vals = [x for i in chosen for x in pairs[i][0]]
        b_vals = [x for i in chosen for x in pairs[i][1]]
        estimates.append(float(np.mean(a_vals) - np.mean(b_vals)))
    return {
        "mean_diff": observed,
        "ci_low": float(np.quantile(estimates, 0.025)),
        "ci_high": float(np.quantile(estimates, 0.975)),
        "groups": len(pairs),
    }


@dataclass(frozen=True, slots=True)
class LatencySummary:
    p50: float
    p95: float
    p99: float
    mean: float
    n: int

    def as_dict(self) -> dict[str, float]:
        return {"p50": self.p50, "p95": self.p95, "p99": self.p99, "mean": self.mean, "n": self.n}


def latency_summary(values_ms: Sequence[float]) -> LatencySummary | None:
    if not values_ms:
        return None
    array = np.asarray(values_ms, dtype=float)
    return LatencySummary(
        p50=round(float(np.percentile(array, 50)), 3),
        p95=round(float(np.percentile(array, 95)), 3),
        p99=round(float(np.percentile(array, 99)), 3),
        mean=round(float(array.mean()), 3),
        n=len(values_ms),
    )


def overlap_at_k(approximate: Sequence[str], exact: Sequence[str], k: int) -> float | None:
    reference = list(exact[:k])
    if not reference:
        return None
    return len(set(approximate[:k]) & set(reference)) / len(reference)


def classification_summary(pairs: Sequence[tuple[str, str]], positive: frozenset[str]) -> dict[str, float | int | dict]:
    labels = sorted({label for pair in pairs for label in pair})
    confusion = {expected: {predicted: 0 for predicted in labels} for expected in labels}
    for expected, predicted in pairs:
        confusion[expected][predicted] += 1
    tp = sum(1 for e, p in pairs if e in positive and p in positive)
    fp = sum(1 for e, p in pairs if e not in positive and p in positive)
    fn = sum(1 for e, p in pairs if e in positive and p not in positive)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "n": len(pairs),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "confusion": confusion,
    }
