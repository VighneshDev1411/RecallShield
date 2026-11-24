import asyncio
import time
import uuid
from typing import Any

import orjson
import pytesseract
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import container_of, db_session, limiter_dependency, verify_origin
from app.api.errors import ApiError
from app.container import Container
from app.db.models import IngestionRun, RecallImage
from app.embeddings.image_input import ImageRejected, PreparedImage, prepare_image
from app.embeddings.runtime import EncoderOverloaded
from app.ingestion.extraction import extract_gtin_identifiers, extract_model_identifiers
from app.observability.metrics import METRICS
from app.retrieval.adapter import SearchFilters
from app.retrieval.planner import Strategy
from app.retrieval.service import AllChannelsFailed, RankedResult, SearchOutcome, SearchQuery, masked_facts
from app.schemas.api import OcrResponse, OcrSuggestion, SearchMetadata, SearchResponse, SourceSnapshot

router = APIRouter(prefix="/api/v1")
PUBLIC_STRATEGIES = frozenset({Strategy.ADAPTIVE})
SNAPSHOT_CACHE_SECONDS = 30.0
IMAGE_ERROR_STATUS = {"too_large": 413, "too_many_pixels": 413, "unsupported_media": 415, "mime_mismatch": 415}


async def read_upload(upload: UploadFile | None, container: Container) -> PreparedImage | None:
    if upload is None or not upload.filename:
        return None
    limit = container.settings.max_upload_bytes
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(1 << 16):
        total += len(chunk)
        if total > limit:
            raise ApiError(413, "payload_too_large", f"Image exceeds {container.settings.max_upload_mb} MB")
        chunks.append(chunk)
    data = b"".join(chunks)
    try:
        return prepare_image(data, max_bytes=limit, max_megapixels=container.settings.max_image_megapixels)
    except ImageRejected as error:
        raise ApiError(IMAGE_ERROR_STATUS.get(error.code, 422), error.code, str(error)) from error
    finally:
        data = b""
        chunks.clear()


async def snapshot_info(request: Request) -> SourceSnapshot:
    cache = getattr(request.app.state, "snapshot_cache", None)
    now = time.monotonic()
    if cache and now - cache[0] < SNAPSHOT_CACHE_SECONDS:
        return cache[1]
    container = container_of(request)
    async with container.database.session() as session:
        run = (
            await session.execute(
                select(IngestionRun)
                .where(IngestionRun.status == "succeeded")
                .order_by(IngestionRun.completed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    info = SourceSnapshot(
        snapshot_id=run.counts_json.get("snapshot_id") if run else None,
        snapshot_hash=run.snapshot_hash if run else None,
        last_ingested_at=run.completed_at if run else None,
        coverage=run.counts_json.get("coverage") if run else None,
    )
    request.app.state.snapshot_cache = (now, info)
    return info


def image_url(image: RecallImage | None) -> str | None:
    return f"/api/v1/images/{image.id}" if image is not None else None


def serialize_result(result: RankedResult, exact_evidence: list[Any]) -> dict[str, Any]:
    hydrated = result.hydrated
    assert hydrated is not None and result.verification is not None
    image = hydrated.best_image()
    candidate = result.candidate
    return {
        "recall_id": hydrated.recall.id,
        "product_id": hydrated.product.id,
        "recall_number": hydrated.recall.recall_number,
        "title": hydrated.product.name,
        "notice_title": hydrated.recall.title,
        "brand": hydrated.product.brand,
        "model_display": hydrated.model_display(),
        "image_url": image_url(image),
        "image_association": image.association_status if image else None,
        "image_expanded_from_notice": "vision" in candidate.channel_ranks
        and image is not None
        and image.product_id is None,
        "source_url": hydrated.recall.source_url,
        "recall_date": hydrated.recall.recall_date,
        "hazard_summary": hydrated.recall.hazard_summary[:600],
        "remedy_summary": hydrated.recall.remedy_summary[:600],
        "fusion_score": round(candidate.fusion_score, 6),
        "channel_ranks": candidate.channel_ranks,
        "channel_scores": {k: round(v, 5) for k, v in candidate.channel_scores.items()},
        "exact_match": candidate.exact_kind,
        "exact_evidence": [
            {
                "kind": e.kind,
                "match_type": e.match_type,
                "raw_value": e.raw_value,
                "evidence_text": e.evidence_text[:400],
                "provenance": e.provenance,
                "trust": e.trust,
            }
            for e in exact_evidence
        ],
        "match_status": result.verification.status.value,
        "candidate_strength": result.strength.value,
        "evidence": [row.as_dict() for row in result.verification.evidence],
        "missing_fields": list(result.verification.missing_fields),
        "tier": candidate.tier,
    }


def serialize_outcome(outcome: SearchOutcome, query: SearchQuery, snapshot: SourceSnapshot) -> dict[str, Any]:
    return {
        "trace_id": outcome.trace_id,
        "strategy": outcome.plan.strategy.value,
        "planner_branch": outcome.plan.branch.value,
        "channels": [run.as_dict() for run in outcome.channels],
        "normalized_weights": outcome.normalized_weights,
        "filters_applied": {**query.filters.as_dict(), "explicit_only": True},
        "timings_ms": outcome.timings_ms,
        "partial": outcome.partial,
        "truncated": outcome.truncated,
        "warnings": outcome.warnings,
        "widening": outcome.widening,
        "exact": {
            "queried": outcome.exact.queried,
            "matches": len(outcome.exact.matches),
            "strict": sum(1 for v in outcome.exact.matches.values() if v == "strict"),
            "relaxed": sum(1 for v in outcome.exact.matches.values() if v == "relaxed"),
            "truncated": outcome.exact.truncated,
            "invalid_upc": outcome.exact.invalid_upc,
        },
        "stale_discarded": outcome.stale_discarded,
        "source_snapshot": snapshot,
        "facts_used": masked_facts(query),
        "results": [
            serialize_result(r, outcome.exact.evidence.get(r.candidate.product_id, []))
            for r in outcome.ranked
            if r.hydrated is not None and r.verification is not None
        ],
    }


@router.post(
    "/search",
    response_model=SearchResponse,
    dependencies=[Depends(verify_origin), Depends(limiter_dependency("search_limiter"))],
)
async def search(
    request: Request, metadata: str = Form(...), image: UploadFile | None = File(default=None)
) -> dict[str, Any]:
    container = container_of(request)
    try:
        payload = SearchMetadata.model_validate(orjson.loads(metadata))
    except orjson.JSONDecodeError as error:
        raise ApiError(400, "bad_request", "metadata must be valid JSON") from error
    except ValidationError as error:
        raise ApiError(
            422, "validation_error", "Invalid search metadata", {"issues": orjson.loads(error.json())}
        ) from error
    if payload.strategy not in PUBLIC_STRATEGIES and not container.settings.demo_mode:
        raise ApiError(403, "forbidden", "Baseline strategies are available only in research mode")
    prepared = await read_upload(image, container)
    confirmed_model = payload.confirmed_model
    model_confirmed = True
    if not confirmed_model and payload.suggested_model:
        confirmed_model, model_confirmed = payload.suggested_model, False
    has_modality = (
        bool(payload.query_text)
        or prepared is not None
        or any((payload.confirmed_model, payload.confirmed_upc, payload.confirmed_brand, payload.suggested_model))
    )
    if not has_modality:
        raise ApiError(422, "validation_error", "Provide a description, a photo, or a confirmed identifier")
    query = SearchQuery(
        query_text=payload.query_text,
        image=prepared,
        brand=payload.confirmed_brand,
        model=confirmed_model,
        upc=payload.confirmed_upc,
        serial=payload.confirmed_serial,
        purchase_date=payload.purchase_date,
        region=payload.region,
        model_confirmed=model_confirmed,
        filters=SearchFilters(category=payload.category_filter, date_from=payload.date_from, date_to=payload.date_to),
        top_k=min(payload.top_k, container.settings.max_top_k),
        strategy=payload.strategy,
        is_receipt_line=payload.receipt_line,
    )
    started = time.perf_counter()
    try:
        outcome = await container.search.search(query)
    except AllChannelsFailed as error:
        METRICS.increment("search_failed_all_channels")
        raise ApiError(
            503,
            "dependency_unavailable",
            "Search is temporarily unavailable; no result was produced",
            {"channels": error.statuses},
        ) from error
    except EncoderOverloaded as error:
        METRICS.increment("search_overloaded")
        raise ApiError(503, "encoder_overloaded", str(error), headers={"Retry-After": "2"}) from error
    METRICS.observe("search_total", (time.perf_counter() - started) * 1000)
    METRICS.increment("search_partial" if outcome.partial else "search_ok")
    request.state.log_extra = {
        "candidates": len(outcome.ranked),
        "branch": outcome.plan.branch.value,
        "partial": outcome.partial,
    }
    return serialize_outcome(outcome, query, await snapshot_info(request))


@router.post(
    "/ocr",
    response_model=OcrResponse,
    dependencies=[Depends(verify_origin), Depends(limiter_dependency("search_limiter"))],
)
async def ocr(request: Request, image: UploadFile = File(...)) -> OcrResponse:
    container = container_of(request)
    prepared = await read_upload(image, container)
    assert prepared is not None
    try:
        text = await asyncio.get_running_loop().run_in_executor(
            container.runtime.executor, lambda: pytesseract.image_to_string(prepared.image, timeout=15)
        )
    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, RuntimeError, OSError):
        return OcrResponse(
            available=False, lines=[], suggestions=[], note="OCR is unavailable; visual search still works"
        )
    lines = [line.strip() for line in text.splitlines() if line.strip()][:40]
    joined = " \n ".join(lines)
    suggestions = [
        OcrSuggestion(kind="model", value=item.raw_value, evidence=item.evidence_text[:160])
        for item in extract_model_identifiers(joined)
    ] + [
        OcrSuggestion(kind="upc", value=item.raw_value, evidence=item.evidence_text[:160])
        for item in extract_gtin_identifiers(joined)
    ]
    return OcrResponse(
        available=True,
        lines=lines,
        suggestions=suggestions[:12],
        note="OCR text is a suggestion only. Confirm any identifier before it is used as evidence.",
    )


@router.get("/images/{image_id}")
async def official_image(image_id: uuid.UUID, request: Request, session=Depends(db_session)) -> FileResponse:
    container = container_of(request)
    image = await session.get(RecallImage, image_id)
    if image is None or image.fetch_status != "fetched" or not image.local_ref:
        raise ApiError(404, "not_found", "Image not available")
    path = (container.settings.image_dir / image.local_ref).resolve()
    if not path.is_relative_to(container.settings.image_dir.resolve()) or not path.is_file():
        raise ApiError(404, "not_found", "Image not available")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400", "X-Source-Url": image.source_url})
