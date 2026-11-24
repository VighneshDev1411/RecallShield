import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, update

from app.container import Container
from app.db.models import IngestionRun, InventoryItem, RecallImage
from app.ingestion.cpsc_client import CpscClient
from app.ingestion.images import ImageFetchError, OfficialImageFetcher
from app.jobs.queue import ClaimedJob, JobType, enqueue

logger = logging.getLogger(__name__)


class PermanentJobError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class JobResult:
    detail: dict[str, Any]


class JobHandlers:
    def __init__(self, container: Container) -> None:
        self._c = container

    async def handle(self, job: ClaimedJob) -> JobResult:
        handler = {
            JobType.INDEX_RECALL: self.index_recall,
            JobType.FETCH_RECALL_IMAGES: self.fetch_recall_images,
            JobType.INDEX_RECALL_IMAGES: self.index_recall_images,
            JobType.INDEX_INVENTORY: self.index_inventory,
            JobType.MATCH_NEW_RECALL: self.match_new_recall,
            JobType.MATCH_INVENTORY: self.match_inventory,
            JobType.DELETE_INVENTORY_INDEX: self.delete_inventory_index,
            JobType.INGEST_SNAPSHOT: self.ingest_snapshot,
        }.get(job.job_type)
        if handler is None:
            raise PermanentJobError("unsupported_job", f"No handler for {job.job_type}")
        return await handler(job)

    def _require_entity(self, job: ClaimedJob) -> tuple[uuid.UUID, int]:
        if job.entity_id is None or job.revision is None:
            raise PermanentJobError("missing_entity", "Job requires entity_id and revision")
        return job.entity_id, job.revision

    async def index_recall(self, job: ClaimedJob) -> JobResult:
        recall_id, revision = self._require_entity(job)
        outcome = await self._c.indexer.index_recall(recall_id, revision)
        if outcome.status == "indexed":
            async with self._c.database.transaction() as session:
                await enqueue(session, JobType.MATCH_NEW_RECALL, recall_id, revision, {"trigger": "text_indexed"})
        return JobResult({"status": outcome.status, "upserted": outcome.points_upserted, "detail": outcome.detail})

    async def fetch_recall_images(self, job: ClaimedJob) -> JobResult:
        recall_id, revision = self._require_entity(job)
        async with self._c.database.session() as session:
            images = (
                (
                    await session.execute(
                        select(RecallImage)
                        .where(RecallImage.recall_id == recall_id, RecallImage.active.is_(True))
                        .order_by(RecallImage.position)
                    )
                )
                .scalars()
                .all()
            )
        selected = images[: self._c.settings.image_max_per_notice]
        skipped = images[self._c.settings.image_max_per_notice :]
        fetcher = OfficialImageFetcher(self._c.settings)
        semaphore = asyncio.Semaphore(self._c.settings.image_download_concurrency)
        counts = {"fetched": 0, "failed": 0, "cached": 0, "skipped_cap": len(skipped)}

        async def fetch_one(image: RecallImage) -> None:
            if image.fetch_status == "fetched" and image.local_ref:
                counts["cached"] += 1
                return
            async with semaphore:
                try:
                    fetched = await fetcher.fetch(image.source_url)
                    values: dict[str, Any] = {
                        "fetch_status": "fetched",
                        "sha256": fetched.prepared.sha256,
                        "local_ref": fetched.local_ref,
                        "width": fetched.prepared.width,
                        "height": fetched.prepared.height,
                        "fetch_error": None,
                    }
                    counts["fetched"] += 1
                except ImageFetchError as error:
                    values = {"fetch_status": "failed", "fetch_error": f"{error.code}: {error}"[:500]}
                    counts["failed"] += 1
            async with self._c.database.transaction() as session:
                await session.execute(
                    update(RecallImage).where(RecallImage.id == image.id).values(**values, updated_at=datetime.now(UTC))
                )

        try:
            await asyncio.gather(*(fetch_one(image) for image in selected))
        finally:
            await fetcher.close()
        if skipped:
            async with self._c.database.transaction() as session:
                await session.execute(
                    update(RecallImage)
                    .where(RecallImage.id.in_([i.id for i in skipped]), RecallImage.fetch_status == "pending")
                    .values(fetch_status="skipped_cap")
                )
        async with self._c.database.transaction() as session:
            await enqueue(session, JobType.INDEX_RECALL_IMAGES, recall_id, revision)
        return JobResult(counts)

    async def index_recall_images(self, job: ClaimedJob) -> JobResult:
        recall_id, revision = self._require_entity(job)
        outcome = await self._c.indexer.index_recall_images(recall_id, revision)
        if outcome.status == "indexed" and outcome.points_upserted:
            async with self._c.database.transaction() as session:
                await enqueue(
                    session,
                    JobType.MATCH_NEW_RECALL,
                    recall_id,
                    revision,
                    {"trigger": "images_indexed"},
                    key=f"match_new_recall:{recall_id}:{revision}:images",
                )
        return JobResult({"status": outcome.status, "upserted": outcome.points_upserted})

    async def index_inventory(self, job: ClaimedJob) -> JobResult:
        item_id, revision = self._require_entity(job)
        outcome = await self._c.indexer.index_inventory(item_id, revision)
        if outcome.status in ("indexed", "removed_opt_out"):
            async with self._c.database.transaction() as session:
                await enqueue(session, JobType.MATCH_INVENTORY, item_id, revision)
        return JobResult({"status": outcome.status})

    async def match_new_recall(self, job: ClaimedJob) -> JobResult:
        recall_id, revision = self._require_entity(job)
        summary = await self._c.matching.match_new_recall(recall_id, revision, mode=job.payload.get("mode", "ann"))
        return JobResult(
            {
                "candidates": summary.candidates,
                "matches_created": summary.matches_created,
                "notifications_created": summary.notifications_created,
                "truncated": summary.truncated,
                "skipped": summary.skipped,
            }
        )

    async def match_inventory(self, job: ClaimedJob) -> JobResult:
        item_id, revision = self._require_entity(job)
        return JobResult(await self._c.matching.match_inventory(item_id, revision))

    async def delete_inventory_index(self, job: ClaimedJob) -> JobResult:
        item_id = job.entity_id
        if item_id is None:
            raise PermanentJobError("missing_entity", "Job requires entity_id")
        await self._c.indexer.delete_inventory_point(item_id)
        image_ref = job.payload.get("image_ref")
        removed = False
        if image_ref:
            async with self._c.database.session() as session:
                still_used = (
                    await session.execute(
                        select(InventoryItem.id).where(
                            InventoryItem.image_ref == image_ref, InventoryItem.deleted_at.is_(None)
                        )
                    )
                ).first()
            path = self._c.settings.upload_dir / image_ref
            if still_used is None and path.is_file():
                path.unlink()
                removed = True
        return JobResult({"status": "deleted", "image_removed": removed})

    async def ingest_snapshot(self, job: ClaimedJob) -> JobResult:
        lookback = int(job.payload.get("lookback_days", self._c.settings.scheduled_sync_lookback_days))
        end = date.today()
        start = end - timedelta(days=lookback)
        async with CpscClient(self._c.settings) as client:
            manifest = await self._c.snapshots.acquire(client, start, end, date_field="LastPublishDate")
        snapshot = self._c.snapshots.load(manifest.stem)
        if snapshot.manifest["coverage"]["windows_failed"]:
            logger.warning("live_sync_partial_coverage", extra={"snapshot_id": snapshot.snapshot_id})
        run_id, counts = await self._c.ingestion.ingest_snapshot(snapshot, mode="live_sync")
        return JobResult({"run_id": str(run_id), **counts.as_dict()})


async def maybe_schedule_sync(container: Container) -> bool:
    if not container.settings.scheduled_sync_enabled:
        return False
    interval = timedelta(hours=container.settings.ingest_interval_hours)
    async with container.database.transaction() as session:
        last = (
            await session.execute(
                select(IngestionRun.completed_at)
                .where(IngestionRun.mode == "live_sync", IngestionRun.status == "succeeded")
                .order_by(IngestionRun.completed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last is not None and datetime.now(UTC) - last < interval:
            return False
        bucket = int(datetime.now(UTC).timestamp() // interval.total_seconds())
        return await enqueue(
            session, JobType.INGEST_SNAPSHOT, None, None, {"mode": "live_sync"}, key=f"ingest_snapshot:live:{bucket}"
        )
