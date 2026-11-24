import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job

RETRY_DELAYS_SECONDS = (5, 30, 120, 600, 600)


class JobType(StrEnum):
    INGEST_SNAPSHOT = "ingest_snapshot"
    FETCH_RECALL_IMAGES = "fetch_recall_images"
    INDEX_RECALL = "index_recall"
    INDEX_RECALL_IMAGES = "index_recall_images"
    INDEX_INVENTORY = "index_inventory"
    MATCH_NEW_RECALL = "match_new_recall"
    MATCH_INVENTORY = "match_inventory"
    DELETE_INVENTORY_INDEX = "delete_inventory_index"
    REBUILD_INDEX = "rebuild_index"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    DEAD = "dead"


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: uuid.UUID
    job_type: JobType
    entity_id: uuid.UUID | None
    revision: int | None
    attempts: int
    payload: dict[str, Any]


def dedupe_key(job_type: JobType, entity_id: uuid.UUID | str | None, revision: int | str | None) -> str:
    return f"{job_type.value}:{entity_id}:{revision}"


async def enqueue(
    session: AsyncSession,
    job_type: JobType,
    entity_id: uuid.UUID | None,
    revision: int | None,
    payload: dict[str, Any] | None = None,
    *,
    key: str | None = None,
    delay_seconds: float = 0,
) -> bool:
    statement = (
        insert(Job)
        .values(
            id=uuid.uuid4(),
            job_type=job_type.value,
            entity_id=entity_id,
            revision=revision,
            dedupe_key=key or dedupe_key(job_type, entity_id, revision),
            status=JobStatus.PENDING.value,
            payload_json=payload or {},
            available_at=func.now() + timedelta(seconds=delay_seconds),
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(Job.id)
    )
    result = await session.execute(statement)
    return result.scalar_one_or_none() is not None


async def claim_batch(
    session: AsyncSession, worker_id: str, limit: int, lease_seconds: int, job_types: list[str] | None = None
) -> list[ClaimedJob]:
    claimable = select(Job.id).where(
        ((Job.status == JobStatus.PENDING.value) & (Job.available_at <= func.now()))
        | ((Job.status == JobStatus.RUNNING.value) & (Job.lease_until < func.now()))
    )
    if job_types:
        claimable = claimable.where(Job.job_type.in_(job_types))
    claimable = claimable.order_by(Job.available_at, Job.id).limit(limit).with_for_update(skip_locked=True)
    ids = list((await session.execute(claimable)).scalars())
    if not ids:
        return []
    statement = (
        update(Job)
        .where(Job.id.in_(ids))
        .values(
            status=JobStatus.RUNNING.value,
            worker_id=worker_id,
            lease_until=func.now() + timedelta(seconds=lease_seconds),
            attempts=Job.attempts + 1,
            updated_at=func.now(),
        )
        .returning(Job.id, Job.job_type, Job.entity_id, Job.revision, Job.attempts, Job.payload_json)
    )
    rows = (await session.execute(statement)).all()
    return [
        ClaimedJob(
            id=row.id,
            job_type=JobType(row.job_type),
            entity_id=row.entity_id,
            revision=row.revision,
            attempts=row.attempts,
            payload=row.payload_json,
        )
        for row in sorted(rows, key=lambda r: str(r.id))
    ]


async def refresh_lease(session: AsyncSession, job_id: uuid.UUID, worker_id: str, lease_seconds: int) -> bool:
    result = await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.worker_id == worker_id, Job.status == JobStatus.RUNNING.value)
        .values(lease_until=func.now() + timedelta(seconds=lease_seconds), updated_at=func.now())
        .returning(Job.id)
    )
    return result.scalar_one_or_none() is not None


async def mark_succeeded(session: AsyncSession, job_id: uuid.UUID, worker_id: str) -> None:
    await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.worker_id == worker_id)
        .values(status=JobStatus.SUCCEEDED.value, lease_until=None, error_code=None, updated_at=func.now())
    )


async def mark_failed(
    session: AsyncSession,
    job_id: uuid.UUID,
    worker_id: str,
    *,
    attempts: int,
    max_attempts: int,
    error_code: str,
    error_message: str,
    transient: bool,
) -> JobStatus:
    dead = not transient or attempts >= max_attempts
    delay = RETRY_DELAYS_SECONDS[min(attempts - 1, len(RETRY_DELAYS_SECONDS) - 1)]
    status = JobStatus.DEAD if dead else JobStatus.PENDING
    await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.worker_id == worker_id)
        .values(
            status=status.value,
            lease_until=None,
            error_code=error_code[:64],
            error_message=error_message[:2000],
            available_at=func.now() + timedelta(seconds=0 if dead else delay),
            updated_at=func.now(),
        )
    )
    return status


async def release(session: AsyncSession, job_id: uuid.UUID, worker_id: str) -> None:
    await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.worker_id == worker_id, Job.status == JobStatus.RUNNING.value)
        .values(
            status=JobStatus.PENDING.value,
            lease_until=None,
            worker_id=None,
            attempts=func.greatest(Job.attempts - 1, 0),
            updated_at=func.now(),
        )
    )


async def requeue_dead(session: AsyncSession, job_type: str | None = None) -> int:
    statement = (
        update(Job)
        .where(Job.status == JobStatus.DEAD.value)
        .values(status=JobStatus.PENDING.value, attempts=0, available_at=func.now(), updated_at=func.now())
        .returning(Job.id)
    )
    if job_type:
        statement = statement.where(Job.job_type == job_type)
    return len((await session.execute(statement)).all())


async def queue_stats(session: AsyncSession) -> dict[str, Any]:
    rows = (
        await session.execute(select(Job.job_type, Job.status, func.count()).group_by(Job.job_type, Job.status))
    ).all()
    by_status: dict[str, int] = {}
    by_type: dict[str, dict[str, int]] = {}
    for job_type, status, count in rows:
        by_status[status] = by_status.get(status, 0) + count
        by_type.setdefault(job_type, {})[status] = count
    oldest = (
        await session.execute(
            text("SELECT EXTRACT(EPOCH FROM (now() - min(created_at))) FROM jobs WHERE status = 'pending'")
        )
    ).scalar_one_or_none()
    return {
        "by_status": by_status,
        "by_type": by_type,
        "dead_letters": by_status.get(JobStatus.DEAD.value, 0),
        "backlog": by_status.get(JobStatus.PENDING.value, 0) + by_status.get(JobStatus.RUNNING.value, 0),
        "oldest_pending_age_s": float(oldest) if oldest is not None else None,
        "observed_at": datetime.now(UTC).isoformat(),
    }
