import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import numpy as np

from app.config import Settings
from app.db.session import Database
from app.embeddings.encoders import SparseVector
from app.embeddings.image_input import PreparedImage
from app.embeddings.runtime import EncoderOverloaded, EncoderRuntime, EncoderUnavailable
from app.ingestion.normalize import clean_text, gtin_key, mask_serial
from app.models.domain import CandidateStrength, MatchStatus, UserFacts, VerificationResult
from app.retrieval.adapter import RetrievalAdapter, SearchFilters, VectorHit
from app.retrieval.exact import ExactResult, exact_lookup
from app.retrieval.fusion import (
    ChannelHit,
    FusedCandidate,
    assemble_ranking,
    products_from_images,
    weighted_rrf,
)
from app.retrieval.hydrate import (
    HydratedProduct,
    active_products_by_recall,
    current_revisions,
    hydrate_products,
)
from app.retrieval.planner import DEFAULT_POLICY, Plan, PlannerInput, PlannerPolicy, Strategy, make_plan
from app.verification.evaluate import verify

logger = logging.getLogger(__name__)
NOTICE_EXPANSION_LIMIT = 12
STRONG_RANK = 5
MULTI_CHANNEL_RANK = 20


class AllChannelsFailed(RuntimeError):
    def __init__(self, statuses: dict[str, str]) -> None:
        super().__init__("All retrieval channels failed")
        self.statuses = statuses


@dataclass(frozen=True, slots=True)
class Ablation:
    use_exact: bool | None = None
    adaptive_weights: bool = True
    allow_widening: bool | None = None
    verify_ranking: bool | None = None


@dataclass(frozen=True, slots=True)
class SearchQuery:
    query_text: str = ""
    image: PreparedImage | None = None
    image_vector: np.ndarray | None = None
    brand: str | None = None
    model: str | None = None
    upc: str | None = None
    serial: str | None = None
    purchase_date: date | None = None
    region: str | None = None
    model_confirmed: bool = True
    filters: SearchFilters = field(default_factory=SearchFilters)
    top_k: int = 10
    strategy: Strategy = Strategy.ADAPTIVE
    is_receipt_line: bool = False
    ablation: Ablation = field(default_factory=Ablation)
    exclude_image_ids: tuple[str, ...] = ()
    time_budget_ms: int | None = None
    policy: PlannerPolicy = DEFAULT_POLICY
    hydrate: bool = True


@dataclass(slots=True)
class ChannelRun:
    name: str
    depth: int
    weight: float
    status: str = "pending"
    hits: list[ChannelHit] = field(default_factory=list)
    raw_hits: int = 0
    stale_dropped: int = 0
    expansions: int = 0
    latency_ms: float = 0.0
    widened: bool = False
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "depth": self.depth,
            "weight": round(self.weight, 4),
            "status": self.status,
            "hits": len(self.hits),
            "raw_hits": self.raw_hits,
            "stale_dropped": self.stale_dropped,
            "notice_expansions": self.expansions,
            "latency_ms": round(self.latency_ms, 2),
            "widened": self.widened,
            "error": self.error,
        }


@dataclass(slots=True)
class RankedResult:
    candidate: FusedCandidate
    hydrated: HydratedProduct | None
    verification: VerificationResult | None
    strength: CandidateStrength


@dataclass(slots=True)
class SearchOutcome:
    trace_id: str
    plan: Plan
    channels: list[ChannelRun]
    exact: ExactResult
    ranked: list[RankedResult]
    timings_ms: dict[str, float]
    partial: bool
    truncated: bool
    warnings: list[str]
    widening: dict[str, Any]
    stale_discarded: int
    normalized_weights: dict[str, float]

    def product_ids(self) -> list[str]:
        return [r.candidate.product_id for r in self.ranked]


def compose_text_query(query: SearchQuery) -> str:
    parts = [clean_text(query.query_text)]
    if query.brand:
        parts.append(clean_text(query.brand))
    if query.model:
        parts.append(clean_text(query.model))
    if query.upc:
        parts.append(clean_text(query.upc))
    return " ".join(part for part in parts if part).strip()


def candidate_strength(
    candidate: FusedCandidate,
    *,
    descriptive_input: bool = True,
    identifier_mismatch: bool = False,
) -> CandidateStrength:
    if candidate.exact_kind == "strict":
        return CandidateStrength.STRICT_EXACT
    if candidate.exact_kind == "relaxed":
        return CandidateStrength.RELAXED_EXACT
    if identifier_mismatch:
        return CandidateStrength.WEAK_SEMANTIC
    ranks = list(candidate.channel_ranks.values())
    multi_channel = len([rank for rank in ranks if rank <= MULTI_CHANNEL_RANK]) >= 2
    top_single = descriptive_input and any(rank <= STRONG_RANK for rank in ranks)
    if multi_channel or top_single:
        return CandidateStrength.STRONG_SEMANTIC
    return CandidateStrength.WEAK_SEMANTIC


def lists_other_identifiers(item: HydratedProduct, has_model: bool, has_gtin: bool) -> bool:
    kinds = {identifier.kind for identifier in item.identifiers}
    return (has_model and "model" in kinds) or (has_gtin and "gtin" in kinds)


class SearchService:
    def __init__(
        self, database: Database, adapter: RetrievalAdapter, runtime: EncoderRuntime, settings: Settings
    ) -> None:
        self._db = database
        self._adapter = adapter
        self._runtime = runtime
        self._settings = settings

    async def search(self, query: SearchQuery) -> SearchOutcome:
        trace_id = uuid.uuid4().hex
        started = time.perf_counter()
        budget_s = (query.time_budget_ms or self._settings.search_time_budget_ms) / 1000
        deadline = started + budget_s
        timings: dict[str, float] = {}
        warnings: list[str] = []
        text = compose_text_query(query)
        has_model = bool(query.model and query.model_confirmed)
        upc_key = gtin_key(query.upc) if query.upc else None
        has_gtin = bool(upc_key and upc_key.valid)
        if query.upc and not has_gtin:
            warnings.append("upc_invalid_used_as_text_only")
        planner_input = PlannerInput(
            has_text=bool(text),
            has_image=query.image is not None or query.image_vector is not None,
            has_confirmed_model=has_model,
            has_confirmed_gtin=has_gtin,
            is_receipt_line=query.is_receipt_line,
        )
        plan = make_plan(
            planner_input,
            query.strategy,
            query.policy,
            use_exact=query.ablation.use_exact,
            adaptive_weights=query.ablation.adaptive_weights,
            allow_widening=query.ablation.allow_widening,
            verify_ranking=query.ablation.verify_ranking,
        )
        top_k = max(1, min(query.top_k, self._settings.max_top_k))
        runs = [ChannelRun(name=c.name, depth=c.depth, weight=c.weight) for c in plan.channels]
        vectors = await self._encode(plan, query, text, runs, timings)
        exact_task = asyncio.create_task(self._exact(query, has_model, has_gtin, timings)) if plan.use_exact else None
        await asyncio.gather(*(self._run_channel(run, vectors, query, deadline, False) for run in runs))
        exact = ExactResult()
        exact_failed = False
        if exact_task is not None:
            try:
                exact = await asyncio.wait_for(exact_task, timeout=max(0.05, deadline - time.perf_counter()))
            except (TimeoutError, Exception) as error:
                exact_failed = True
                warnings.append("exact_lookup_failed")
                logger.warning("exact_lookup_failed", extra={"trace_id": trace_id, "error": str(error)})
        succeeded = [run for run in runs if run.status == "ok"]
        if not succeeded and (not plan.use_exact or exact_failed):
            raise AllChannelsFailed({run.name: run.status for run in runs})
        if any(run.status != "ok" for run in runs):
            warnings.append("partial_channels")
        await self._drop_stale(runs, timings)
        widening: dict[str, Any] = {"triggered": False, "reason": None, "extra_calls": 0, "latency_ms": 0.0}
        fused = self._fuse(runs)
        distinct = set(fused) | set(exact.matches)
        reason = None
        if plan.allow_widening:
            if len(distinct) < min(5, top_k):
                reason = "too_few_candidates"
            elif (
                (has_model or has_gtin)
                and plan.use_exact
                and not any(kind == "strict" for kind in exact.matches.values())
            ):
                reason = "no_exact_identifier_match"
        if reason and succeeded:
            if time.perf_counter() >= deadline:
                warnings.append("time_budget_exhausted_before_widening")
            else:
                widen_started = time.perf_counter()
                widen_depth = min(query.policy.widen_depth, self._settings.max_candidates)
                to_widen = [run for run in succeeded if run.depth < widen_depth]
                for run in to_widen:
                    run.depth = widen_depth
                await asyncio.gather(*(self._run_channel(run, vectors, query, deadline, True) for run in to_widen))
                await self._drop_stale(to_widen, timings)
                fused = self._fuse(runs)
                widening = {
                    "triggered": True,
                    "reason": reason,
                    "extra_calls": len(to_widen),
                    "latency_ms": round((time.perf_counter() - widen_started) * 1000, 2),
                }
        if exact.matches and not any(kind == "strict" for kind in exact.matches.values()):
            warnings.append("only_relaxed_identifier_matches")
        if plan.use_exact and (has_model or has_gtin) and not exact.matches:
            warnings.append("no_exact_identifier_match_showing_semantic_candidates")
        fusion_started = time.perf_counter()
        ranked_candidates = assemble_ranking(fused, exact.matches)
        timings["fusion"] = (time.perf_counter() - fusion_started) * 1000
        ranked, stale_discarded = await self._hydrate_and_verify(ranked_candidates, query, plan, top_k, timings)
        if stale_discarded:
            warnings.append("stale_or_inactive_points_discarded")
        if time.perf_counter() > deadline:
            warnings.append("time_budget_exceeded")
        if not ranked:
            warnings.append("no_results_is_not_a_safety_determination")
        timings["total"] = (time.perf_counter() - started) * 1000
        return SearchOutcome(
            trace_id=trace_id,
            plan=plan,
            channels=runs,
            exact=exact,
            ranked=ranked,
            timings_ms={k: round(v, 2) for k, v in timings.items()},
            partial=any(run.status != "ok" for run in runs) or exact_failed or "time_budget_exceeded" in warnings,
            truncated=exact.truncated,
            warnings=list(dict.fromkeys(warnings)),
            widening=widening,
            stale_discarded=stale_discarded,
            normalized_weights=self._normalized_weights(runs),
        )

    @staticmethod
    def _normalized_weights(runs: list[ChannelRun]) -> dict[str, float]:
        active = [run for run in runs if run.status == "ok"]
        total = sum(run.weight for run in active)
        if total <= 0:
            return {}
        return {run.name: round(run.weight / total, 4) for run in active}

    def _fuse(self, runs: list[ChannelRun]) -> dict[str, FusedCandidate]:
        channel_hits = {run.name: run.hits for run in runs if run.status == "ok"}
        return weighted_rrf(channel_hits, {run.name: run.weight for run in runs})

    async def _encode(
        self, plan: Plan, query: SearchQuery, text: str, runs: list[ChannelRun], timings: dict[str, float]
    ) -> dict[str, Any]:
        needed = {c.name for c in plan.channels}
        vectors: dict[str, Any] = {}

        async def timed(name: str, call: Callable[[], Awaitable[Any]]) -> None:
            started = time.perf_counter()
            try:
                vectors[name] = await call()
            except EncoderUnavailable as error:
                vectors[name] = error
            finally:
                timings[f"encode_{name}"] = (time.perf_counter() - started) * 1000

        jobs: list[Awaitable[None]] = []
        if "dense" in needed and text:
            jobs.append(timed("dense", lambda: self._runtime.dense_query(text)))
        if "sparse" in needed and text:
            jobs.append(timed("sparse", lambda: self._runtime.sparse_query(text)))
        if "vision" in needed:
            if query.image_vector is not None:
                vectors["vision"] = query.image_vector
            elif query.image is not None:
                image = query.image.image
                jobs.append(timed("vision", lambda: self._first(self._runtime.image_vectors([image]))))
        try:
            await asyncio.gather(*jobs)
        except EncoderOverloaded:
            raise
        for run in runs:
            value = vectors.get(run.name)
            if value is None:
                run.status = "no_input"
            elif isinstance(value, EncoderUnavailable):
                run.status = "encoder_failed"
                run.error = value.reason[:200]
        return vectors

    @staticmethod
    async def _first(call: Awaitable[np.ndarray]) -> np.ndarray:
        return (await call)[0]

    async def _exact(
        self, query: SearchQuery, has_model: bool, has_gtin: bool, timings: dict[str, float]
    ) -> ExactResult:
        started = time.perf_counter()
        async with self._db.session() as session:
            result = await exact_lookup(
                session,
                model=query.model if has_model else None,
                upc=query.upc if has_gtin else None,
                cap=self._settings.exact_match_cap,
                category=query.filters.category,
                date_from=query.filters.date_from,
                date_to=query.filters.date_to,
            )
        timings["exact_sql"] = (time.perf_counter() - started) * 1000
        return result

    async def _run_channel(
        self, run: ChannelRun, vectors: dict[str, Any], query: SearchQuery, deadline: float, widened: bool
    ) -> None:
        if run.status not in ("pending", "ok"):
            return
        vector = vectors.get(run.name)
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            run.status = "timeout"
            return
        started = time.perf_counter()
        try:
            hits = await asyncio.wait_for(self._channel_call(run, vector, query), timeout=remaining)
        except TimeoutError:
            run.status = "timeout" if not widened else run.status
            run.error = "time budget exceeded"
            return
        except EncoderUnavailable as error:
            run.status = "encoder_failed"
            run.error = error.reason[:200]
            return
        except Exception as error:
            if not widened:
                run.status = "failed"
            run.error = f"{type(error).__name__}"
            logger.warning("channel_failed", extra={"channel": run.name, "error": str(error)[:300]})
            return
        finally:
            run.latency_ms += (time.perf_counter() - started) * 1000
        run.raw_hits = len(hits)
        if run.name == "vision":
            hits, run.expansions = await self._image_hits_to_products(hits)
            run.hits = products_from_images(hits)
        else:
            run.hits = hits
        run.status = "ok"
        run.widened = run.widened or widened

    async def _channel_call(self, run: ChannelRun, vector: Any, query: SearchQuery) -> list[Any]:
        if run.name == "dense":
            return self._product_hits(await self._adapter.dense_search(vector, run.depth, query.filters))
        if run.name == "sparse":
            assert isinstance(vector, SparseVector)
            return self._product_hits(await self._adapter.sparse_search(vector, run.depth, query.filters))
        return await self._adapter.image_search(
            vector, run.depth, query.filters, exclude_image_ids=query.exclude_image_ids
        )

    @staticmethod
    def _product_hits(hits: list[VectorHit]) -> list[ChannelHit]:
        return [
            ChannelHit(
                product_id=hit.payload.get("product_id", hit.point_id),
                score=hit.score,
                revision=hit.payload.get("source_revision"),
            )
            for hit in hits
        ]

    async def _image_hits_to_products(self, hits: list[VectorHit]) -> tuple[list[ChannelHit], int]:
        shared_recalls = [uuid.UUID(h.payload["recall_id"]) for h in hits if not h.payload.get("product_id")]
        async with self._db.session() as session:
            expansions = await active_products_by_recall(session, list(set(shared_recalls)))
        result: list[ChannelHit] = []
        expanded = 0
        for hit in hits:
            product_id = hit.payload.get("product_id")
            revision = hit.payload.get("source_revision")
            if product_id:
                result.append(
                    ChannelHit(product_id=product_id, score=hit.score, evidence_id=hit.point_id, revision=revision)
                )
                continue
            for expanded_id in expansions.get(hit.payload["recall_id"], [])[:NOTICE_EXPANSION_LIMIT]:
                expanded += 1
                result.append(
                    ChannelHit(
                        product_id=expanded_id,
                        score=hit.score,
                        evidence_id=hit.point_id,
                        expanded_from_notice=True,
                        revision=revision,
                    )
                )
        return result, expanded

    async def _drop_stale(self, runs: list[ChannelRun], timings: dict[str, float]) -> None:
        started = time.perf_counter()
        ids = {hit.product_id for run in runs for hit in run.hits}
        if not ids:
            return
        async with self._db.session() as session:
            current = await current_revisions(session, [uuid.UUID(pid) for pid in ids])
        for run in runs:
            fresh: list[ChannelHit] = []
            for hit in run.hits:
                state = current.get(hit.product_id)
                if state is None or not state[1] or (hit.revision is not None and hit.revision != state[0]):
                    run.stale_dropped += 1
                    continue
                fresh.append(hit)
            run.hits = fresh
        timings["revision_check"] = timings.get("revision_check", 0.0) + (time.perf_counter() - started) * 1000

    async def _hydrate_and_verify(
        self,
        ranked: list[FusedCandidate],
        query: SearchQuery,
        plan: Plan,
        top_k: int,
        timings: dict[str, float],
    ) -> tuple[list[RankedResult], int]:
        window = ranked[: min(len(ranked), max(top_k * 3, top_k + 10), 90)]
        has_model = bool(query.model and query.model_confirmed)
        has_gtin = bool(query.upc and gtin_key(query.upc).valid)
        descriptive_input = (
            bool(clean_text(query.query_text)) or query.image is not None or query.image_vector is not None
        )
        if not query.hydrate:
            return [RankedResult(c, None, None, candidate_strength(c)) for c in window[:top_k]], 0
        started = time.perf_counter()
        async with self._db.session() as session:
            hydrated = await hydrate_products(session, [uuid.UUID(c.product_id) for c in window])
        timings["hydrate"] = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        facts = UserFacts(
            brand=query.brand,
            model=query.model,
            upc=query.upc,
            serial=query.serial,
            purchase_date=query.purchase_date,
            region=query.region,
            model_confirmed=query.model_confirmed,
        )
        results: list[RankedResult] = []
        stale = 0
        for candidate in window:
            item = hydrated.get(candidate.product_id)
            if item is None:
                stale += 1
                continue
            strength = candidate_strength(
                candidate,
                descriptive_input=descriptive_input,
                identifier_mismatch=candidate.exact_kind is None and lists_other_identifiers(item, has_model, has_gtin),
            )
            verification = verify(
                item.rule_specs(),
                facts,
                strength=strength,
                has_source_provenance=bool(item.recall.source_url),
            )
            results.append(RankedResult(candidate, item, verification, strength))
        if plan.verify_ranking:
            for result in results:
                status = result.verification.status if result.verification else None
                if status == MatchStatus.IDENTIFIER_CONFLICT:
                    result.candidate.tier = 3
                elif status == MatchStatus.INSUFFICIENT_EVIDENCE and result.candidate.exact_kind != "strict":
                    result.candidate.tier = 2
            results.sort(key=lambda r: (r.candidate.tier, -r.candidate.fusion_score, r.candidate.product_id))
        timings["verify"] = (time.perf_counter() - started) * 1000
        return results[:top_k], stale


def masked_facts(query: SearchQuery) -> dict[str, Any]:
    return {
        "brand": query.brand,
        "model": query.model,
        "upc": query.upc,
        "serial": mask_serial(query.serial),
        "purchase_date": query.purchase_date.isoformat() if query.purchase_date else None,
        "region": query.region,
    }


def with_strategy(query: SearchQuery, strategy: Strategy, **changes: Any) -> SearchQuery:
    return replace(query, strategy=strategy, **changes)
