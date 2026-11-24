import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import and_, or_, select

from app.config import Settings
from app.db.models import ImageEmbeddingCache, InventoryItem, Recall, RecallIdentifier, RecallProduct
from app.db.session import Database
from app.embeddings.encoders import SparseVector
from app.indexing.collections import DENSE, INVENTORY, RECALL_IMAGES, RECALL_PRODUCTS, SPARSE, VISION
from app.inventory.store import persist_match
from app.models.domain import CandidateStrength, UserFacts, VerificationResult
from app.retrieval.adapter import RetrievalAdapter, VectorHit
from app.retrieval.fusion import ChannelHit, weighted_rrf
from app.retrieval.hydrate import HydratedProduct, hydrate_products
from app.retrieval.service import SearchQuery, SearchService
from app.verification.evaluate import verify

logger = logging.getLogger(__name__)
REVERSE_WEIGHTS = {"dense": 0.45, "sparse": 0.3, "vision": 0.25}
STRONG_REVERSE_RANK = 20


def named_vectors(record: models.Record) -> dict[str, Any]:
    vector = record.vector
    return dict(vector) if isinstance(vector, dict) else {}


def item_facts(item: InventoryItem) -> UserFacts:
    return UserFacts(
        brand=item.brand,
        model=item.model,
        upc=item.upc,
        serial=item.serial,
        purchase_date=item.purchase_date,
        region=None,
        model_confirmed=True,
    )


def reverse_strength(exact_kind: str | None, ranks: dict[str, int]) -> CandidateStrength:
    if exact_kind == "strict":
        return CandidateStrength.STRICT_EXACT
    if exact_kind == "relaxed":
        return CandidateStrength.RELAXED_EXACT
    if len([rank for rank in ranks.values() if rank <= STRONG_REVERSE_RANK]) >= 2:
        return CandidateStrength.STRONG_SEMANTIC
    return CandidateStrength.WEAK_SEMANTIC


@dataclass(slots=True)
class ReverseCandidate:
    item_id: str
    fusion_score: float
    channel_ranks: dict[str, int]
    exact_kind: str | None
    strength: CandidateStrength
    verification: VerificationResult | None = None


@dataclass(slots=True)
class ReverseResult:
    product_id: str
    mode: str
    candidates: list[ReverseCandidate]
    channel_limits: dict[str, int]
    saturated: dict[str, bool]
    truncated: bool
    qdrant_calls: int
    sql_queries: int
    latency_ms: float
    exact_candidates: int
    eligible_scanned: int = 0


@dataclass(slots=True)
class ReplaySummary:
    recall_id: str
    products: int
    candidates: int
    matches_created: int
    notifications_created: int
    skipped: dict[str, int] = field(default_factory=dict)
    truncated: bool = False
    latency_ms: float = 0.0
    per_product: list[dict[str, Any]] = field(default_factory=list)


async def exact_inventory_candidates(
    db: Database, identifiers: Sequence[RecallIdentifier], user_ids: Sequence[uuid.UUID] | None = None
) -> dict[str, str]:
    strict_models = {i.normalized_value for i in identifiers if i.kind == "model"}
    relaxed_models = {i.relaxed_value for i in identifiers if i.kind == "model"}
    gtins = {i.gtin14 for i in identifiers if i.kind == "gtin" and i.gtin14}
    clauses = []
    if strict_models or relaxed_models:
        clauses.append(
            or_(InventoryItem.model_norm.in_(strict_models), InventoryItem.model_relaxed.in_(relaxed_models))
        )
    if gtins:
        clauses.append(InventoryItem.gtin14.in_(gtins))
    if not clauses:
        return {}
    statement = select(InventoryItem.id, InventoryItem.model_norm, InventoryItem.gtin14).where(
        and_(or_(*clauses), InventoryItem.opt_in.is_(True), InventoryItem.deleted_at.is_(None))
    )
    if user_ids is not None:
        statement = statement.where(InventoryItem.user_id.in_(user_ids))
    async with db.session() as session:
        rows = (await session.execute(statement)).all()
    result: dict[str, str] = {}
    for item_id, model_norm, gtin14 in rows:
        strict = (model_norm in strict_models) or (gtin14 is not None and gtin14 in gtins)
        result[str(item_id)] = "strict" if strict else "relaxed"
    return result


class MatchingService:
    def __init__(
        self,
        client: AsyncQdrantClient,
        database: Database,
        adapter: RetrievalAdapter,
        search: SearchService,
        settings: Settings,
    ) -> None:
        self._client = client
        self._db = database
        self._adapter = adapter
        self._search = search
        self._settings = settings

    async def product_vectors(self, product_id: str) -> dict[str, Any]:
        records = await self._client.retrieve(
            collection_name=RECALL_PRODUCTS, ids=[product_id], with_vectors=True, with_payload=False
        )
        return named_vectors(records[0]) if records else {}

    async def image_vectors(self, image_ids: list[str]) -> list[np.ndarray]:
        if not image_ids:
            return []
        records = await self._client.retrieve(
            collection_name=RECALL_IMAGES, ids=image_ids, with_vectors=True, with_payload=False
        )
        vectors = [named_vectors(r).get(VISION) for r in records]
        return [np.asarray(v, dtype=np.float32) for v in vectors if v is not None]

    async def _saturating_query(self, call: Any, limit: int, maximum: int) -> tuple[list[VectorHit], int, bool, int]:
        calls = 0
        while True:
            hits = await call(limit)
            calls += 1
            if len(hits) < limit or limit >= maximum:
                return hits, limit, len(hits) >= limit, calls
            limit = min(limit * 2, maximum)

    async def reverse_candidates(
        self,
        hydrated: HydratedProduct,
        *,
        mode: str = "ann",
        top_k: int | None = None,
        max_candidates: int | None = None,
        exact_vectors: bool = False,
        hnsw_ef: int | None = None,
        user_ids: Sequence[uuid.UUID] | None = None,
        use_exact_union: bool = True,
    ) -> ReverseResult:
        started = time.perf_counter()
        product_id = str(hydrated.product.id)
        top_k = top_k or self._settings.reverse_top_k
        maximum = max_candidates or self._settings.reverse_max_candidates
        vectors = await self.product_vectors(product_id)
        image_ids = [
            str(i.id)
            for i in hydrated.images
            if i.active and i.fetch_status == "fetched" and (i.product_id in (None, hydrated.product.id))
        ]
        image_vectors = await self.image_vectors(image_ids)
        qdrant_calls = 2 if image_ids else 1
        sql_queries = 0
        user_filter = [str(u) for u in user_ids] if user_ids is not None else None
        channel_hits: dict[str, list[ChannelHit]] = {}
        limits: dict[str, int] = {}
        saturated: dict[str, bool] = {}
        eligible_scanned = 0
        if mode == "audit":
            channel_hits, eligible_scanned, calls = await self._audit_scan(vectors, image_vectors, user_filter)
            qdrant_calls += calls
            limits = {name: len(hits) for name, hits in channel_hits.items()}
            saturated = dict.fromkeys(channel_hits, False)
        else:
            dense = vectors.get(DENSE)
            sparse = vectors.get(SPARSE)
            if dense is not None:
                dense_vec = np.asarray(dense, dtype=np.float32)
                hits, limits["dense"], saturated["dense"], calls = await self._saturating_query(
                    lambda n: self._adapter.inventory_dense(
                        dense_vec, n, exact=exact_vectors, hnsw_ef=hnsw_ef, user_ids=user_filter
                    ),
                    top_k,
                    maximum,
                )
                qdrant_calls += calls
                channel_hits["dense"] = [ChannelHit(product_id=h.point_id, score=h.score) for h in hits]
            if sparse is not None:
                sparse_vec = SparseVector(indices=list(sparse.indices), values=list(sparse.values))
                hits, limits["sparse"], saturated["sparse"], calls = await self._saturating_query(
                    lambda n: self._adapter.inventory_sparse(sparse_vec, n, user_ids=user_filter),
                    top_k,
                    maximum,
                )
                qdrant_calls += calls
                channel_hits["sparse"] = [ChannelHit(product_id=h.point_id, score=h.score) for h in hits]
            vision_hits: list[ChannelHit] = []
            for vector in image_vectors:
                hits, limit, sat, calls = await self._saturating_query(
                    lambda n, v=vector: self._adapter.inventory_vision(
                        v, n, exact=exact_vectors, hnsw_ef=hnsw_ef, user_ids=user_filter
                    ),
                    top_k,
                    maximum,
                )
                qdrant_calls += calls
                limits["vision"] = max(limits.get("vision", 0), limit)
                saturated["vision"] = saturated.get("vision", False) or sat
                vision_hits.extend(ChannelHit(product_id=h.point_id, score=h.score) for h in hits)
            if image_vectors:
                channel_hits["vision"] = vision_hits
        exact = await exact_inventory_candidates(self._db, hydrated.identifiers, user_ids) if use_exact_union else {}
        sql_queries += 1 if use_exact_union else 0
        fused = weighted_rrf(channel_hits, REVERSE_WEIGHTS)
        candidates: list[ReverseCandidate] = []
        for item_id in set(fused) | set(exact):
            fused_candidate = fused.get(item_id)
            ranks = fused_candidate.channel_ranks if fused_candidate else {}
            kind = exact.get(item_id)
            candidates.append(
                ReverseCandidate(
                    item_id=item_id,
                    fusion_score=fused_candidate.fusion_score if fused_candidate else 0.0,
                    channel_ranks=ranks,
                    exact_kind=kind,
                    strength=reverse_strength(kind, ranks),
                )
            )
        candidates.sort(key=lambda c: (c.exact_kind != "strict", -c.fusion_score, c.item_id))
        return ReverseResult(
            product_id=product_id,
            mode=mode,
            candidates=candidates,
            channel_limits=limits,
            saturated=saturated,
            truncated=any(saturated.values()),
            qdrant_calls=qdrant_calls,
            sql_queries=sql_queries,
            latency_ms=(time.perf_counter() - started) * 1000,
            exact_candidates=len(exact),
            eligible_scanned=eligible_scanned,
        )

    async def _audit_scan(
        self, vectors: dict[str, Any], image_vectors: list[np.ndarray], user_filter: list[str] | None
    ) -> tuple[dict[str, list[ChannelHit]], int, int]:
        dense = np.asarray(vectors[DENSE], dtype=np.float32) if DENSE in vectors else None
        sparse = vectors.get(SPARSE)
        sparse_map = dict(zip(sparse.indices, sparse.values, strict=True)) if sparse is not None else {}
        scored: dict[str, list[ChannelHit]] = defaultdict(list)
        scanned = 0
        calls = 0
        offset = None
        scroll_filter = models.Filter(
            must=[models.FieldCondition(key="opt_in", match=models.MatchValue(value=True))]
            + (
                [models.FieldCondition(key="user_id", match=models.MatchAny(any=user_filter))]
                if user_filter is not None
                else []
            )
        )
        while True:
            records, offset = await self._adapter.scroll(INVENTORY, scroll_filter, 512, offset, with_vectors=True)
            calls += 1
            for record in records:
                scanned += 1
                vector = named_vectors(record)
                item_id = str(record.id)
                if dense is not None and DENSE in vector:
                    scored["dense"].append(
                        ChannelHit(item_id, float(np.dot(dense, np.asarray(vector[DENSE], dtype=np.float32))))
                    )
                if sparse_map and SPARSE in vector:
                    item_sparse = vector[SPARSE]
                    overlap = sum(
                        sparse_map[i] * v
                        for i, v in zip(item_sparse.indices, item_sparse.values, strict=True)
                        if i in sparse_map
                    )
                    if overlap > 0:
                        scored["sparse"].append(ChannelHit(item_id, float(overlap)))
                if image_vectors and VISION in vector:
                    item_vision = np.asarray(vector[VISION], dtype=np.float32)
                    scored["vision"].append(
                        ChannelHit(item_id, max(float(np.dot(v, item_vision)) for v in image_vectors))
                    )
            if offset is None:
                break
        return dict(scored), scanned, calls

    async def verify_candidates(
        self, hydrated: HydratedProduct, candidates: list[ReverseCandidate]
    ) -> dict[str, InventoryItem]:
        if not candidates:
            return {}
        async with self._db.session() as session:
            items = (
                (
                    await session.execute(
                        select(InventoryItem).where(
                            InventoryItem.id.in_([uuid.UUID(c.item_id) for c in candidates]),
                            InventoryItem.deleted_at.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
        by_id = {str(item.id): item for item in items}
        rules = hydrated.rule_specs()
        for candidate in candidates:
            item = by_id.get(candidate.item_id)
            if item is None:
                continue
            candidate.verification = verify(
                rules,
                item_facts(item),
                strength=candidate.strength,
                has_source_provenance=bool(hydrated.recall.source_url),
            )
        return by_id

    async def match_new_recall(self, recall_id: uuid.UUID, revision: int, *, mode: str = "ann") -> ReplaySummary:
        started = time.perf_counter()
        async with self._db.session() as session:
            recall = await session.get(Recall, recall_id)
            if recall is None or recall.revision != revision:
                return ReplaySummary(str(recall_id), 0, 0, 0, 0, {"stale_recall_revision": 1})
            product_ids = list(
                (
                    await session.execute(
                        select(RecallProduct.id).where(
                            RecallProduct.recall_id == recall_id, RecallProduct.active.is_(True)
                        )
                    )
                ).scalars()
            )
            hydrated_map = await hydrate_products(session, product_ids)
        summary = ReplaySummary(str(recall_id), len(hydrated_map), 0, 0, 0)
        skipped: dict[str, int] = defaultdict(int)
        for product_id in sorted(hydrated_map):
            hydrated = hydrated_map[product_id]
            result = await self.reverse_candidates(hydrated, mode=mode)
            items = await self.verify_candidates(hydrated, result.candidates)
            summary.candidates += len(result.candidates)
            summary.truncated = summary.truncated or result.truncated
            created = 0
            for candidate in result.candidates:
                item = items.get(candidate.item_id)
                if item is None or candidate.verification is None:
                    skipped["item_missing"] += 1
                    continue
                async with self._db.transaction() as session:
                    outcome = await persist_match(
                        session,
                        item_id=item.id,
                        item_revision=item.revision,
                        product_id=hydrated.product.id,
                        recall_id=recall_id,
                        recall_revision=revision,
                        verification=candidate.verification,
                        strength=candidate.strength,
                        direction="reverse",
                        trace={
                            "mode": result.mode,
                            "channel_ranks": candidate.channel_ranks,
                            "fusion_score": candidate.fusion_score,
                            "exact": candidate.exact_kind,
                            "limits": result.channel_limits,
                            "truncated": result.truncated,
                        },
                    )
                if outcome.skipped_reason:
                    skipped[outcome.skipped_reason] += 1
                summary.matches_created += int(outcome.match_created)
                summary.notifications_created += int(outcome.notification_created)
                created += int(outcome.match_created)
            summary.per_product.append(
                {
                    "product_id": product_id,
                    "candidates": len(result.candidates),
                    "exact_candidates": result.exact_candidates,
                    "truncated": result.truncated,
                    "limits": result.channel_limits,
                    "matches_created": created,
                }
            )
        summary.skipped = dict(skipped)
        summary.latency_ms = (time.perf_counter() - started) * 1000
        return summary

    async def match_inventory(self, item_id: uuid.UUID, revision: int) -> dict[str, Any]:
        async with self._db.session() as session:
            item = await session.get(InventoryItem, item_id)
        if item is None or item.deleted_at is not None:
            return {"status": "item_deleted"}
        if item.revision != revision:
            return {"status": "stale_item_revision"}
        image_vector = None
        if item.image_sha256:
            async with self._db.session() as session:
                cached = (
                    await session.execute(
                        select(ImageEmbeddingCache.vector).where(
                            ImageEmbeddingCache.sha256 == item.image_sha256,
                            ImageEmbeddingCache.model_revision == self._settings.vision_model_revision,
                        )
                    )
                ).scalar_one_or_none()
            if cached is not None:
                image_vector = np.asarray(cached, dtype=np.float32)
        query = SearchQuery(
            query_text=" ".join(p for p in (item.name, item.description) if p),
            image_vector=image_vector,
            brand=item.brand,
            model=item.model,
            upc=item.upc,
            serial=item.serial,
            purchase_date=item.purchase_date,
            top_k=20,
        )
        outcome = await self._search.search(query)
        created = notified = 0
        skipped: dict[str, int] = defaultdict(int)
        for ranked in outcome.ranked:
            if ranked.hydrated is None or ranked.verification is None:
                continue
            async with self._db.transaction() as session:
                result = await persist_match(
                    session,
                    item_id=item.id,
                    item_revision=item.revision,
                    product_id=ranked.hydrated.product.id,
                    recall_id=ranked.hydrated.recall.id,
                    recall_revision=ranked.hydrated.recall.revision,
                    verification=ranked.verification,
                    strength=ranked.strength,
                    direction="forward",
                    trace={
                        "trace_id": outcome.trace_id,
                        "branch": outcome.plan.branch.value,
                        "channel_ranks": ranked.candidate.channel_ranks,
                        "fusion_score": ranked.candidate.fusion_score,
                        "exact": ranked.candidate.exact_kind,
                    },
                )
            created += int(result.match_created)
            notified += int(result.notification_created)
            if result.skipped_reason:
                skipped[result.skipped_reason] += 1
        return {
            "status": "matched",
            "trace_id": outcome.trace_id,
            "candidates": len(outcome.ranked),
            "matches_created": created,
            "notifications_created": notified,
            "skipped": dict(skipped),
            "partial": outcome.partial,
        }
