from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

RRF_K = 60


@dataclass(frozen=True, slots=True)
class ChannelHit:
    product_id: str
    score: float
    evidence_id: str | None = None
    expanded_from_notice: bool = False
    revision: int | None = None


@dataclass(slots=True)
class FusedCandidate:
    product_id: str
    fusion_score: float
    channel_ranks: dict[str, int] = field(default_factory=dict)
    channel_scores: dict[str, float] = field(default_factory=dict)
    channel_evidence: dict[str, str] = field(default_factory=dict)
    exact_kind: str | None = None
    tier: int = 1


def products_from_images(hits: Sequence[ChannelHit]) -> list[ChannelHit]:
    best: dict[str, ChannelHit] = {}
    for hit in hits:
        current = best.get(hit.product_id)
        if (
            current is None
            or hit.score > current.score
            or (hit.score == current.score and (hit.evidence_id or "") < (current.evidence_id or ""))
        ):
            best[hit.product_id] = hit
    return list(best.values())


def rank_channel(hits: Sequence[ChannelHit]) -> list[tuple[int, ChannelHit]]:
    unique: dict[str, ChannelHit] = {}
    for hit in hits:
        current = unique.get(hit.product_id)
        if current is None or hit.score > current.score:
            unique[hit.product_id] = hit
    ordered = sorted(unique.values(), key=lambda h: (-h.score, h.product_id))
    return [(position + 1, hit) for position, hit in enumerate(ordered)]


def normalize_weights(weights: Mapping[str, float], active: Sequence[str]) -> dict[str, float]:
    selected = {channel: max(0.0, float(weights.get(channel, 0.0))) for channel in active}
    total = sum(selected.values())
    if total <= 0:
        return {channel: 1.0 / len(active) for channel in active} if active else {}
    return {channel: weight / total for channel, weight in selected.items()}


def weighted_rrf(
    channel_hits: Mapping[str, Sequence[ChannelHit]],
    weights: Mapping[str, float],
    k: int = RRF_K,
) -> dict[str, FusedCandidate]:
    active = [channel for channel, hits in channel_hits.items() if hits is not None]
    normalized = normalize_weights(weights, active)
    fused: dict[str, FusedCandidate] = {}
    for channel in sorted(active):
        for rank, hit in rank_channel(channel_hits[channel]):
            candidate = fused.setdefault(hit.product_id, FusedCandidate(product_id=hit.product_id, fusion_score=0.0))
            candidate.fusion_score += normalized[channel] / (k + rank)
            candidate.channel_ranks[channel] = rank
            candidate.channel_scores[channel] = hit.score
            if hit.evidence_id:
                candidate.channel_evidence[channel] = hit.evidence_id
    return fused


def assemble_ranking(
    fused: dict[str, FusedCandidate],
    exact: Mapping[str, str],
    conflicts: set[str] | frozenset[str] = frozenset(),
) -> list[FusedCandidate]:
    for product_id, exact_kind in exact.items():
        candidate = fused.setdefault(product_id, FusedCandidate(product_id=product_id, fusion_score=0.0))
        candidate.exact_kind = exact_kind
    for candidate in fused.values():
        if candidate.product_id in conflicts:
            candidate.tier = 3
        elif candidate.exact_kind == "strict":
            candidate.tier = 0
        else:
            candidate.tier = 1
    return sorted(fused.values(), key=lambda c: (c.tier, -c.fusion_score, c.product_id))
