import asyncio
import logging
import os
import signal
import socket
import time
from contextlib import suppress

from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

from app.config import get_settings
from app.container import Container, build_container
from app.embeddings.runtime import EncoderOverloaded, EncoderUnavailable
from app.ingestion.curated import CuratedFixtureError
from app.jobs.handlers import JobHandlers, PermanentJobError, maybe_schedule_sync
from app.jobs.queue import ClaimedJob, JobStatus, claim_batch, mark_failed, mark_succeeded, refresh_lease, release
from app.observability.logging import configure_logging

logger = logging.getLogger("recallshield.worker")
TRANSIENT_ERRORS = (
    OperationalError,
    DBAPIError,
    ResponseHandlingException,
    UnexpectedResponse,
    EncoderUnavailable,
    EncoderOverloaded,
    ConnectionError,
    TimeoutError,
    OSError,
)
PERMANENT_ERRORS = (PermanentJobError, CuratedFixtureError)


def classify(error: BaseException) -> tuple[str, bool]:
    if isinstance(error, PermanentJobError):
        return error.code, False
    if isinstance(error, PERMANENT_ERRORS):
        return type(error).__name__, False
    if isinstance(error, TRANSIENT_ERRORS):
        return type(error).__name__, True
    return type(error).__name__, True


class Worker:
    def __init__(self, container: Container, job_types: list[str] | None = None) -> None:
        self._c = container
        self._job_types = job_types
        self.worker_id = f"{socket.gethostname()}-{os.getpid()}"
        self._stop = asyncio.Event()
        self.processed = 0

    def request_stop(self) -> None:
        self._stop.set()

    async def _heartbeat(self, job: ClaimedJob) -> None:
        interval = max(5, self._c.settings.job_lease_seconds // 3)
        while True:
            await asyncio.sleep(interval)
            async with self._c.database.transaction() as session:
                await refresh_lease(session, job.id, self.worker_id, self._c.settings.job_lease_seconds)

    async def process(self, job: ClaimedJob, handlers: JobHandlers) -> None:
        heartbeat = asyncio.create_task(self._heartbeat(job))
        started = time.perf_counter()
        try:
            result = await handlers.handle(job)
        except asyncio.CancelledError:
            async with self._c.database.transaction() as session:
                await release(session, job.id, self.worker_id)
            raise
        except Exception as error:
            code, transient = classify(error)
            async with self._c.database.transaction() as session:
                status = await mark_failed(
                    session,
                    job.id,
                    self.worker_id,
                    attempts=job.attempts,
                    max_attempts=self._c.settings.job_max_attempts,
                    error_code=code,
                    error_message=str(error),
                    transient=transient,
                )
            log = logger.error if status == JobStatus.DEAD else logger.warning
            log(
                "job_failed",
                extra={
                    "job_id": str(job.id),
                    "job_type": job.job_type.value,
                    "attempt": job.attempts,
                    "error_code": code,
                    "next_status": status.value,
                },
            )
            return
        finally:
            heartbeat.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat
        async with self._c.database.transaction() as session:
            await mark_succeeded(session, job.id, self.worker_id)
        self.processed += 1
        logger.info(
            "job_succeeded",
            extra={
                "job_id": str(job.id),
                "job_type": job.job_type.value,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "result": result.detail,
            },
        )

    async def run(self, *, drain: bool = False, max_idle_cycles: int = 3) -> int:
        handlers = JobHandlers(self._c)
        idle = 0
        last_schedule_check = 0.0
        while not self._stop.is_set():
            if not drain and time.monotonic() - last_schedule_check > 60:
                last_schedule_check = time.monotonic()
                try:
                    if await maybe_schedule_sync(self._c):
                        logger.info("scheduled_sync_enqueued")
                except Exception as error:
                    logger.warning("schedule_check_failed", extra={"error": str(error)})
            try:
                async with self._c.database.transaction() as session:
                    jobs = await claim_batch(
                        session,
                        self.worker_id,
                        self._c.settings.job_batch_size,
                        self._c.settings.job_lease_seconds,
                        self._job_types,
                    )
            except TRANSIENT_ERRORS as error:
                logger.warning("claim_failed", extra={"error": str(error)})
                await asyncio.sleep(self._c.settings.worker_poll_seconds * 2)
                continue
            if not jobs:
                idle += 1
                if drain and idle >= max_idle_cycles:
                    break
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=self._c.settings.worker_poll_seconds)
                continue
            idle = 0
            for position, job in enumerate(jobs):
                if self._stop.is_set():
                    async with self._c.database.transaction() as session:
                        for remaining in jobs[position:]:
                            await release(session, remaining.id, self.worker_id)
                    break
                await self.process(job, handlers)
        return self.processed


async def wait_for_dependencies(container: Container, attempts: int = 60) -> None:
    for attempt in range(attempts):
        try:
            async with container.database.session() as session:
                await session.execute(text("SELECT 1"))
            await container.qdrant.get_collections()
            return
        except Exception as error:
            logger.warning("dependency_wait", extra={"attempt": attempt, "error": str(error)[:200]})
            await asyncio.sleep(2)
    raise RuntimeError("PostgreSQL or Qdrant did not become available")


async def main() -> None:
    configure_logging()
    settings = get_settings()
    container = build_container(settings)
    worker = Worker(container)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, worker.request_stop)
    try:
        await wait_for_dependencies(container)
        await container.runtime.load_all_async()
        logger.info("encoders_loaded", extra={"status": container.runtime.status()})
        await container.collections.ensure_collections(container.runtime)
        mismatches = await container.collections.revision_mismatches()
        if mismatches:
            raise SystemExit(f"Index/encoder revision mismatch; rebuild required: {mismatches}")
        logger.info("worker_started", extra={"worker_id": worker.worker_id})
        processed = await worker.run()
        logger.info("worker_stopped", extra={"processed": processed})
    finally:
        await container.close()


if __name__ == "__main__":
    asyncio.run(main())
