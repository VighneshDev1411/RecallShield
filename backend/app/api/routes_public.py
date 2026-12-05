import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import container_of, db_session
from app.api.errors import ApiError
from app.api.routes_search import snapshot_info
from app.db.models import IngestionRun, Recall, RecallIdentifier, RecallImage, RecallProduct, RecallRule
from app.jobs.queue import queue_stats
from app.observability.metrics import METRICS
from app.schemas.api import RecallDetail, RecallFeed, RecallSummary

router = APIRouter()
STALE_AFTER_HOURS = 24 * 7
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready")
async def ready(request: Request) -> JSONResponse:
    container = container_of(request)
    checks: dict[str, Any] = {}
    ok = True
    try:
        async with container.database.session() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as error:
        ok = False
        checks["postgres"] = f"unavailable: {type(error).__name__}"
    try:
        report = await container.collections.collection_report()
        missing = [name for name, info in report.items() if info.get("alias") is None]
        checks["qdrant"] = "ok" if not missing else f"missing aliases {missing}"
        ok = ok and not missing
    except Exception as error:
        ok = False
        checks["qdrant"] = f"unavailable: {type(error).__name__}"
    encoders = container.runtime.status()
    checks["encoders"] = {
        name: "ok" if state["loaded"] else f"unavailable: {state['error']}" for name, state in encoders.items()
    }
    if not (encoders["dense"]["loaded"] and encoders["sparse"]["loaded"]):
        ok = False
    checks["degraded"] = [name for name, state in encoders.items() if not state["loaded"]]
    mismatches = getattr(request.app.state, "revision_mismatches", [])
    if mismatches:
        ok = False
        checks["index_revisions"] = mismatches
    else:
        checks["index_revisions"] = "ok"
    return JSONResponse(
        status_code=200 if ok else 503, content={"status": "ready" if ok else "not_ready", "checks": checks}
    )


@router.get("/api/v1/recalls", response_model=RecallFeed)
async def recall_feed(
    limit: int = Query(default=12, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10000),
    session: AsyncSession = Depends(db_session),
) -> RecallFeed:
    active = Recall.status == "active"
    total = (await session.execute(select(func.count()).select_from(Recall).where(active))).scalar_one()
    recalls = (
        (
            await session.execute(
                select(Recall)
                .where(active)
                .order_by(Recall.recall_date.desc().nulls_last(), Recall.source_id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    ids = [recall.id for recall in recalls]
    covers: dict[uuid.UUID, uuid.UUID] = {}
    counts: dict[uuid.UUID, int] = {}
    if ids:
        image_rows = await session.execute(
            select(RecallImage.recall_id, RecallImage.id)
            .where(RecallImage.recall_id.in_(ids), RecallImage.fetch_status == "fetched", RecallImage.active.is_(True))
            .order_by(RecallImage.recall_id, RecallImage.position)
        )
        for recall_id, image_id in image_rows.all():
            covers.setdefault(recall_id, image_id)
        count_rows = await session.execute(
            select(RecallProduct.recall_id, func.count())
            .where(RecallProduct.recall_id.in_(ids), RecallProduct.active.is_(True))
            .group_by(RecallProduct.recall_id)
        )
        counts = {recall_id: count for recall_id, count in count_rows.all()}
    items = [
        RecallSummary(
            id=recall.id,
            source_id=recall.source_id,
            recall_number=recall.recall_number,
            title=recall.title,
            recall_date=recall.recall_date,
            hazard_summary=recall.hazard_summary,
            image_url=f"/api/v1/images/{covers[recall.id]}" if recall.id in covers else None,
            product_count=counts.get(recall.id, 0),
        )
        for recall in recalls
    ]
    next_offset = offset + len(items) if offset + len(items) < total else None
    return RecallFeed(items=items, next_offset=next_offset, total=total)


@router.get("/api/v1/recalls/{recall_id}", response_model=RecallDetail)
async def recall_detail(
    recall_id: uuid.UUID, request: Request, session: AsyncSession = Depends(db_session)
) -> RecallDetail:
    recall = await session.get(Recall, recall_id)
    if recall is None:
        raise ApiError(404, "not_found", "Recall not found")
    products = (
        (
            await session.execute(
                select(RecallProduct).where(RecallProduct.recall_id == recall_id).order_by(RecallProduct.name)
            )
        )
        .scalars()
        .all()
    )
    product_ids = [p.id for p in products]
    identifiers = (
        (await session.execute(select(RecallIdentifier).where(RecallIdentifier.product_id.in_(product_ids))))
        .scalars()
        .all()
    )
    rules = (await session.execute(select(RecallRule).where(RecallRule.product_id.in_(product_ids)))).scalars().all()
    images = (
        (
            await session.execute(
                select(RecallImage).where(RecallImage.recall_id == recall_id).order_by(RecallImage.position)
            )
        )
        .scalars()
        .all()
    )
    snapshot = await snapshot_info(request)
    return RecallDetail(
        id=recall.id,
        source=recall.source,
        source_id=recall.source_id,
        recall_number=recall.recall_number,
        title=recall.title,
        description=recall.description,
        source_url=recall.source_url,
        recall_date=recall.recall_date,
        last_publish_date=recall.last_publish_date,
        hazard_summary=recall.hazard_summary,
        remedy_summary=recall.remedy_summary,
        details=recall.details,
        revision=recall.revision,
        indexed_revision=recall.indexed_revision,
        last_synced_at=snapshot.last_ingested_at,
        products=[
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "category": p.category,
                "brand": p.brand,
                "model_text": p.model_text,
                "units": p.units,
                "is_notice_fallback": p.is_notice_fallback,
                "active": p.active,
                "identifiers": [
                    {
                        "kind": i.kind,
                        "raw_value": i.raw_value,
                        "normalized_value": i.normalized_value,
                        "evidence_text": i.evidence_text,
                        "provenance": i.provenance,
                        "trust": i.trust,
                        "association": i.association,
                    }
                    for i in identifiers
                    if i.product_id == p.id
                ],
                "rules": [
                    {
                        "id": r.id,
                        "group_id": r.group_id,
                        "kind": r.kind,
                        "operator": r.operator,
                        "value": r.value_json,
                        "required": r.required,
                        "source_excerpt": r.source_excerpt,
                        "provenance": r.provenance,
                        "review_status": r.review_status,
                        "coverage_complete": r.coverage_complete,
                    }
                    for r in rules
                    if r.product_id == p.id and r.active
                ],
            }
            for p in products
        ],
        images=[
            {
                "id": i.id,
                "url": f"/api/v1/images/{i.id}" if i.fetch_status == "fetched" else None,
                "source_url": i.source_url,
                "caption": i.caption,
                "association_status": i.association_status,
                "fetch_status": i.fetch_status,
                "product_id": i.product_id,
            }
            for i in images
            if i.active
        ],
    )


@router.get("/api/v1/system/status")
async def system_status(request: Request, session: AsyncSession = Depends(db_session)) -> dict[str, Any]:
    container = container_of(request)
    snapshot = await snapshot_info(request)
    recalls = (await session.execute(select(func.count()).select_from(Recall))).scalar_one()
    products = (await session.execute(select(func.count()).where(RecallProduct.active.is_(True)))).scalar_one()
    unindexed = (
        await session.execute(
            select(func.count()).where(
                RecallProduct.active.is_(True),
                (RecallProduct.indexed_revision.is_(None)) | (RecallProduct.indexed_revision != RecallProduct.revision),
            )
        )
    ).scalar_one()
    images = dict(
        (
            await session.execute(
                select(RecallImage.fetch_status, func.count())
                .where(RecallImage.active.is_(True))
                .group_by(RecallImage.fetch_status)
            )
        ).all()
    )
    curated = (
        await session.execute(
            select(func.count(func.distinct(RecallRule.product_id))).where(RecallRule.provenance == "curated")
        )
    ).scalar_one()
    date_range = (await session.execute(select(func.min(Recall.recall_date), func.max(Recall.recall_date)))).one()
    last_runs = (
        (await session.execute(select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(5))).scalars().all()
    )
    jobs = await queue_stats(session)
    age_hours = (
        (datetime.now(UTC) - snapshot.last_ingested_at).total_seconds() / 3600 if snapshot.last_ingested_at else None
    )
    return {
        "source": "U.S. Consumer Product Safety Commission recalls API (saferproducts.gov)",
        "snapshot": snapshot.model_dump(),
        "freshness": {
            "age_hours": round(age_hours, 1) if age_hours is not None else None,
            "stale": age_hours is None or age_hours > STALE_AFTER_HOURS,
        },
        "corpus": {
            "recalls": recalls,
            "active_products": products,
            "products_pending_index": unindexed,
            "images_by_fetch_status": images,
            "products_with_reviewed_rules": curated,
            "recall_date_min": date_range[0],
            "recall_date_max": date_range[1],
        },
        "recent_ingestions": [
            {
                "mode": run.mode,
                "status": run.status,
                "started_at": run.started_at,
                "completed_at": run.completed_at,
                "counts": {k: v for k, v in run.counts_json.items() if k not in ("excluded_source_ids", "coverage")},
            }
            for run in last_runs
        ],
        "jobs": {"backlog": jobs["backlog"], "dead_letters": jobs["dead_letters"], "by_status": jobs["by_status"]},
        "encoders": {
            name: {"loaded": s["loaded"], "model": s["model"]} for name, s in container.runtime.status().items()
        },
        "metrics": METRICS.snapshot(),
        "disclaimer": "Search results are discovery assistance, not official determinations. "
        "Absence of a match does not establish that a product is safe.",
    }


def runs_dir(request: Request) -> Path:
    return container_of(request).settings.artifact_dir / "runs"


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def run_summary(path: Path) -> dict[str, Any] | None:
    manifest = read_json(path / "manifest.json")
    if manifest is None:
        return None
    aggregate = read_json(path / "aggregate.json") or {}
    return {
        "run_id": path.name,
        "run_type": manifest.get("run_type"),
        "status": manifest.get("status"),
        "created_at": manifest.get("created_at"),
        "dataset_hash": manifest.get("dataset_hash"),
        "corpus_fingerprint": manifest.get("corpus_fingerprint"),
        "protocol": manifest.get("protocol"),
        "split": manifest.get("split"),
        "label": manifest.get("label"),
        "headline": aggregate.get("headline"),
    }


@router.get("/api/v1/research/runs")
async def research_runs(request: Request) -> dict[str, Any]:
    directory = runs_dir(request)
    runs = []
    if directory.exists():
        for path in sorted(directory.iterdir(), reverse=True):
            if path.is_dir() and not path.name.startswith("."):
                summary = run_summary(path)
                if summary and summary["status"] in ("completed", "partial", "failed"):
                    runs.append(summary)
    return {"runs": runs}


@router.get("/api/v1/research/runs/{run_id}")
async def research_run(run_id: str, request: Request) -> dict[str, Any]:
    if not RUN_ID_PATTERN.match(run_id):
        raise ApiError(404, "not_found", "Run not found")
    path = runs_dir(request) / run_id
    manifest = read_json(path / "manifest.json")
    if manifest is None:
        raise ApiError(404, "not_found", "Run not found")
    plots = sorted(p.name for p in (path / "plots").glob("*.png")) if (path / "plots").exists() else []
    return {
        "run_id": run_id,
        "manifest": manifest,
        "config": read_json(path / "config.json"),
        "aggregate": read_json(path / "aggregate.json"),
        "plots": plots,
        "has_report": (path / "report.md").exists(),
    }


@router.get("/api/v1/research/runs/{run_id}/plots/{name}")
async def research_plot(run_id: str, name: str, request: Request) -> FileResponse:
    if not RUN_ID_PATTERN.match(run_id) or not re.fullmatch(r"[A-Za-z0-9_.\-]+\.png", name):
        raise ApiError(404, "not_found", "Plot not found")
    path = runs_dir(request) / run_id / "plots" / name
    if not path.is_file():
        raise ApiError(404, "not_found", "Plot not found")
    return FileResponse(path)


@router.get("/api/v1/research/runs/{run_id}/report")
async def research_report(run_id: str, request: Request) -> FileResponse:
    if not RUN_ID_PATTERN.match(run_id):
        raise ApiError(404, "not_found", "Report not found")
    path = runs_dir(request) / run_id / "report.md"
    if not path.is_file():
        raise ApiError(404, "not_found", "Report not found")
    return FileResponse(path, media_type="text/markdown")
