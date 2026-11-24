import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    IngestionQuarantine,
    IngestionRun,
    Recall,
    RecallIdentifier,
    RecallImage,
    RecallProduct,
    RecallRule,
    RecallVersion,
)
from app.db.session import Database
from app.embeddings.text import build_product_text
from app.ingestion.curated import CuratedCatalog, CuratedProduct, apply_curated_brand
from app.ingestion.identity import identifier_uuid, image_uuid, product_uuid, recall_uuid, rule_uuid
from app.ingestion.parser import ParsedProduct, ParsedRecall, QuarantineError, parse_cpsc_record
from app.ingestion.snapshot import LoadedSnapshot
from app.jobs.queue import JobType, enqueue
from app.models.domain import IdentifierProvenance, IdentifierTrust, ReviewStatus, RuleKind

logger = logging.getLogger(__name__)

AUTO_RULE_ORIGIN = "auto"
CURATED_RULE_ORIGIN = "curated"


@dataclass(slots=True)
class IngestionCounts:
    fetched: int = 0
    valid: int = 0
    quarantined: int = 0
    duplicates_collapsed: int = 0
    excluded: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    products_written: int = 0
    images_registered: int = 0
    curated_applied: int = 0
    jobs_enqueued: int = 0
    warnings: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, Any]:
        return {
            "fetched": self.fetched,
            "valid": self.valid,
            "quarantined": self.quarantined,
            "duplicates_collapsed": self.duplicates_collapsed,
            "excluded": self.excluded,
            "new": self.new,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "products_written": self.products_written,
            "images_registered": self.images_registered,
            "curated_applied": self.curated_applied,
            "jobs_enqueued": self.jobs_enqueued,
            "warnings": dict(self.warnings),
        }


def select_latest(parsed: list[ParsedRecall]) -> tuple[list[ParsedRecall], int]:
    best: dict[str, ParsedRecall] = {}
    for record in parsed:
        current = best.get(record.source_id)
        if current is None:
            best[record.source_id] = record
            continue
        candidate_key = (record.last_publish_date or datetime.min.date(), record.source_hash)
        current_key = (current.last_publish_date or datetime.min.date(), current.source_hash)
        if candidate_key > current_key:
            best[record.source_id] = record
    collapsed = len(parsed) - len(best)
    return sorted(best.values(), key=lambda r: (r.recall_date or datetime.min.date(), r.source_id)), collapsed


class IngestionService:
    def __init__(self, database: Database, curated: CuratedCatalog) -> None:
        self._db = database
        self._curated = curated

    async def ingest_snapshot(
        self,
        snapshot: LoadedSnapshot,
        *,
        mode: str,
        exclude_source_ids: frozenset[str] = frozenset(),
        only_source_ids: frozenset[str] | None = None,
    ) -> tuple[uuid.UUID, IngestionCounts]:
        counts = IngestionCounts(fetched=len(snapshot.records))
        async with self._db.transaction() as session:
            run = IngestionRun(
                id=uuid.uuid4(),
                source="cpsc",
                mode=mode,
                status="running",
                snapshot_hash=snapshot.manifest["snapshot_hash"],
                manifest_ref=str(snapshot.manifest_path.name),
                counts_json={},
            )
            session.add(run)
        run_id = run.id
        parsed: list[ParsedRecall] = []
        quarantine_rows: list[dict[str, Any]] = []
        for position, item in enumerate(snapshot.records):
            try:
                parsed.append(parse_cpsc_record(item.record))
            except QuarantineError as error:
                counts.quarantined += 1
                quarantine_rows.append(
                    {
                        "id": uuid.uuid4(),
                        "run_id": run_id,
                        "source_id": str(item.record.get("RecallID")) if isinstance(item.record, dict) else None,
                        "reason": str(error),
                        "record_index": position,
                    }
                )
        if quarantine_rows:
            async with self._db.transaction() as session:
                await session.execute(insert(IngestionQuarantine), quarantine_rows)
        counts.valid = len(parsed)
        latest, counts.duplicates_collapsed = select_latest(parsed)
        error_summary: str | None = None
        try:
            for record in latest:
                if record.source_id in exclude_source_ids:
                    counts.excluded += 1
                    continue
                if only_source_ids is not None and record.source_id not in only_source_ids:
                    counts.excluded += 1
                    continue
                for warning in record.warnings:
                    counts.warnings[warning] += 1
                async with self._db.transaction() as session:
                    outcome = await self.upsert_recall(session, record, run_id, counts)
                if outcome == "new":
                    counts.new += 1
                elif outcome == "updated":
                    counts.updated += 1
                else:
                    counts.unchanged += 1
            status = "succeeded"
        except Exception as error:
            status = "failed"
            error_summary = f"{type(error).__name__}: {error}"
            logger.exception("ingestion_failed", extra={"run_id": str(run_id)})
        async with self._db.transaction() as session:
            await session.execute(
                update(IngestionRun)
                .where(IngestionRun.id == run_id)
                .values(
                    status=status,
                    completed_at=datetime.now(UTC),
                    counts_json={
                        **counts.as_dict(),
                        "snapshot_id": snapshot.snapshot_id,
                        "coverage": snapshot.manifest.get("coverage", {}),
                        "excluded_source_ids": sorted(exclude_source_ids),
                    },
                    error_summary=error_summary,
                )
            )
        if status == "failed":
            raise RuntimeError(error_summary)
        return run_id, counts

    async def upsert_recall(
        self, session: AsyncSession, record: ParsedRecall, run_id: uuid.UUID, counts: IngestionCounts
    ) -> str:
        recall_id = recall_uuid(record.source, record.source_id, record.recall_number)
        existing = await session.get(Recall, recall_id, with_for_update=True)
        curated_notice = self._curated.for_source_id(record.source_id)
        if curated_notice is not None:
            curated_notice.validate_against(record)
        curated_hash = curated_notice.content_hash if curated_notice else None
        effective_hash = record.source_hash if curated_hash is None else f"{record.source_hash[:32]}{curated_hash[:32]}"
        if existing is not None and existing.source_hash == effective_hash:
            return "unchanged"
        revision = 1 if existing is None else existing.revision + 1
        raw_ref = f"snapshot:{record.source_id}"
        values = {
            "source": record.source,
            "source_id": record.source_id,
            "recall_number": record.recall_number,
            "title": record.title,
            "description": record.description,
            "source_url": record.source_url,
            "recall_date": record.recall_date,
            "last_publish_date": record.last_publish_date,
            "hazard_summary": record.hazard_summary,
            "remedy_summary": record.remedy_summary,
            "details": record.details,
            "source_hash": effective_hash,
            "revision": revision,
            "status": "active",
            "raw_ref": raw_ref,
        }
        if existing is None:
            session.add(Recall(id=recall_id, **values))
        else:
            await session.execute(
                update(Recall).where(Recall.id == recall_id).values(**values, updated_at=datetime.now(UTC))
            )
        await session.flush()
        session.add(
            RecallVersion(
                recall_id=recall_id,
                revision=revision,
                source_hash=effective_hash,
                raw_ref=raw_ref,
                normalized=record.normalized,
                ingestion_run_id=run_id,
            )
        )
        product_ids = await self._reconcile_products(session, recall_id, record, revision, counts)
        await self._reconcile_images(session, recall_id, record, product_ids, revision, counts)
        if curated_notice is not None:
            counts.curated_applied += 1
        for job_type in (JobType.INDEX_RECALL, JobType.FETCH_RECALL_IMAGES):
            if await enqueue(session, job_type, recall_id, revision, {"source_id": record.source_id}):
                counts.jobs_enqueued += 1
        return "new" if existing is None else "updated"

    async def _reconcile_products(
        self,
        session: AsyncSession,
        recall_id: uuid.UUID,
        record: ParsedRecall,
        revision: int,
        counts: IngestionCounts,
    ) -> list[uuid.UUID]:
        existing_rows = (
            await session.execute(select(RecallProduct).where(RecallProduct.recall_id == recall_id))
        ).scalars()
        existing_by_key = {row.stable_key: row for row in existing_rows}
        curated_notice = self._curated.for_source_id(record.source_id)
        product_ids: list[uuid.UUID] = []
        for index, parsed in enumerate(record.products):
            curated_product = curated_notice.product_for(index, parsed.name) if curated_notice else None
            brand, brand_provenance = apply_curated_brand(curated_notice, curated_product)
            row = existing_by_key.get(parsed.stable_key)
            product_id = row.id if row is not None else product_uuid(recall_id, parsed.stable_key)
            product_ids.append(product_id)
            retrieval_text = parsed.retrieval_text
            if curated_product is not None or brand:
                retrieval_text = curated_retrieval_text(parsed, record, brand, curated_product)
            values = {
                "recall_id": recall_id,
                "stable_key": parsed.stable_key,
                "name": parsed.name,
                "description": parsed.description,
                "category": parsed.category,
                "category_id": parsed.category_id,
                "brand": brand,
                "brand_norm": self._curated.brand_norm(brand),
                "brand_provenance": brand_provenance,
                "model_text": parsed.model_text,
                "units": parsed.units,
                "is_notice_fallback": parsed.is_notice_fallback,
                "retrieval_text": retrieval_text,
                "revision": revision,
                "active": True,
                "updated_at": datetime.now(UTC),
            }
            statement = (
                insert(RecallProduct)
                .values(id=product_id, **values)
                .on_conflict_do_update(constraint="uq_recall_products_recall_stable_key", set_=values)
            )
            await session.execute(statement)
            counts.products_written += 1
            await self._write_identifiers(session, product_id, parsed, curated_product)
            await self._write_rules(session, product_id, parsed, record, revision, curated_product)
        if record.normalized.get("Products"):
            stale_keys = set(existing_by_key) - {p.stable_key for p in record.products}
            if stale_keys:
                await session.execute(
                    update(RecallProduct)
                    .where(RecallProduct.recall_id == recall_id, RecallProduct.stable_key.in_(stale_keys))
                    .values(active=False, revision=revision, updated_at=datetime.now(UTC))
                )
        return product_ids

    async def _write_identifiers(
        self,
        session: AsyncSession,
        product_id: uuid.UUID,
        parsed: ParsedProduct,
        curated_product: CuratedProduct | None,
    ) -> None:
        await session.execute(delete(RecallIdentifier).where(RecallIdentifier.product_id == product_id))
        rows: dict[tuple[str, str], dict[str, Any]] = {}
        for identifier in parsed.identifiers:
            rows[(identifier.kind, identifier.normalized_value)] = {
                "id": identifier_uuid(product_id, identifier.kind, identifier.normalized_value),
                "product_id": product_id,
                "kind": identifier.kind,
                "raw_value": identifier.raw_value,
                "normalized_value": identifier.normalized_value,
                "relaxed_value": identifier.relaxed_value,
                "gtin14": identifier.gtin14,
                "evidence_text": identifier.evidence_text,
                "provenance": identifier.provenance.value,
                "trust": identifier.trust.value,
                "association": identifier.association,
                "active": True,
            }
        if curated_product is not None:
            for curated in curated_product.identifiers:
                rows[(curated.kind, curated.normalized_value)] = {
                    "id": identifier_uuid(product_id, curated.kind, curated.normalized_value),
                    "product_id": product_id,
                    "kind": curated.kind,
                    "raw_value": curated.raw_value,
                    "normalized_value": curated.normalized_value,
                    "relaxed_value": curated.relaxed_value,
                    "gtin14": curated.gtin14,
                    "evidence_text": curated.evidence,
                    "provenance": IdentifierProvenance.CURATED.value,
                    "trust": IdentifierTrust.REVIEWED.value,
                    "association": "product",
                    "active": True,
                }
        if rows:
            await session.execute(insert(RecallIdentifier), list(rows.values()))

    async def _write_rules(
        self,
        session: AsyncSession,
        product_id: uuid.UUID,
        parsed: ParsedProduct,
        record: ParsedRecall,
        revision: int,
        curated_product: CuratedProduct | None,
    ) -> None:
        await session.execute(delete(RecallRule).where(RecallRule.product_id == product_id))
        rows: list[dict[str, Any]] = []
        if curated_product is not None:
            for group in curated_product.groups:
                for ordinal, rule in enumerate(group.rules):
                    rows.append(
                        {
                            "id": rule_uuid(product_id, group.group_id, rule.kind, ordinal, CURATED_RULE_ORIGIN),
                            "product_id": product_id,
                            "group_id": group.group_id,
                            "kind": rule.kind,
                            "operator": rule.operator,
                            "value_json": rule.value,
                            "required": rule.required,
                            "source_excerpt": rule.excerpt,
                            "source_url": record.source_url,
                            "provenance": "curated",
                            "review_status": ReviewStatus.MANUALLY_REVIEWED.value,
                            "coverage_complete": curated_product.coverage_complete,
                            "revision": revision,
                            "active": True,
                        }
                    )
        else:
            product_models = [i for i in parsed.identifiers if i.kind == "model" and i.association == "product"]
            structured_gtins = [
                i for i in parsed.identifiers if i.kind == "gtin" and i.trust == IdentifierTrust.STRUCTURED and i.gtin14
            ]
            if product_models:
                structured = all(i.provenance == IdentifierProvenance.STRUCTURED_SOURCE for i in product_models)
                rows.append(
                    {
                        "id": rule_uuid(product_id, "auto-identity", RuleKind.MODEL_IN.value, 0, AUTO_RULE_ORIGIN),
                        "product_id": product_id,
                        "group_id": "auto-identity",
                        "kind": RuleKind.MODEL_IN.value,
                        "operator": "in",
                        "value_json": {"models": sorted({i.normalized_value for i in product_models})},
                        "required": True,
                        "source_excerpt": product_models[0].evidence_text,
                        "source_url": record.source_url,
                        "provenance": "structured_source" if structured else "prose_extraction",
                        "review_status": (
                            ReviewStatus.STRUCTURED_SOURCE.value if structured else ReviewStatus.UNREVIEWED.value
                        ),
                        "coverage_complete": False,
                        "revision": revision,
                        "active": True,
                    }
                )
            if structured_gtins:
                rows.append(
                    {
                        "id": rule_uuid(product_id, "auto-identity", RuleKind.GTIN_IN.value, 1, AUTO_RULE_ORIGIN),
                        "product_id": product_id,
                        "group_id": "auto-identity",
                        "kind": RuleKind.GTIN_IN.value,
                        "operator": "in",
                        "value_json": {"gtin14": sorted({i.gtin14 for i in structured_gtins if i.gtin14})},
                        "required": True,
                        "source_excerpt": "; ".join(i.evidence_text for i in structured_gtins)[:1000],
                        "source_url": record.source_url,
                        "provenance": "structured_source",
                        "review_status": ReviewStatus.STRUCTURED_SOURCE.value,
                        "coverage_complete": False,
                        "revision": revision,
                        "active": True,
                    }
                )
        if rows:
            await session.execute(insert(RecallRule), rows)

    async def _reconcile_images(
        self,
        session: AsyncSession,
        recall_id: uuid.UUID,
        record: ParsedRecall,
        product_ids: list[uuid.UUID],
        revision: int,
        counts: IngestionCounts,
    ) -> None:
        current_urls: set[str] = set()
        for image in record.images:
            current_urls.add(image.source_url)
            product_id = product_ids[image.product_index] if image.product_index is not None else None
            image_id = image_uuid(recall_id, image.source_url)
            values = {
                "recall_id": recall_id,
                "product_id": product_id,
                "position": image.position,
                "source_url": image.source_url,
                "caption": image.caption,
                "association_status": image.association.value,
                "revision": revision,
                "active": True,
                "updated_at": datetime.now(UTC),
            }
            await session.execute(
                insert(RecallImage)
                .values(id=image_id, fetch_status="pending", **values)
                .on_conflict_do_update(constraint="uq_recall_images_recall_url", set_=values)
            )
            counts.images_registered += 1
        if record.normalized.get("Images"):
            await session.execute(
                update(RecallImage)
                .where(RecallImage.recall_id == recall_id, RecallImage.source_url.not_in(current_urls))
                .values(active=False, revision=revision, updated_at=datetime.now(UTC))
            )


def curated_retrieval_text(
    parsed: ParsedProduct, record: ParsedRecall, brand: str | None, curated_product: CuratedProduct | None
) -> str:
    aliases = [i.raw_value for i in parsed.identifiers if i.kind == "model" and i.association == "product"]
    if curated_product is not None:
        aliases.extend(i.raw_value for i in curated_product.identifiers if i.kind == "model")
    return build_product_text(
        name=parsed.name,
        brand=brand,
        model_aliases=aliases,
        category=parsed.category,
        product_description=parsed.description,
        notice_title=record.title,
        notice_description=record.description,
    )
