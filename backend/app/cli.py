import argparse
import asyncio
import json
import logging
import sys
import uuid
from datetime import UTC, date, datetime
from typing import Any

import yaml
from qdrant_client import models
from sqlalchemy import delete, func, select

from app.api.security import hash_password
from app.config import get_settings
from app.container import Container, build_container
from app.db.models import IngestionRun, InventoryItem, Job, Notification, Recall, RecallImage, RecallProduct, User
from app.embeddings.image_input import prepare_image
from app.indexing.collections import RECALL_IMAGES, RECALL_PRODUCTS
from app.indexing.rebuild import rebuild_collection
from app.ingestion.cpsc_client import CpscClient
from app.ingestion.curated import CuratedFixtureError
from app.ingestion.parser import parse_cpsc_record
from app.inventory.service import ItemFields, create_item
from app.jobs.queue import queue_stats, requeue_dead
from app.jobs.worker import Worker, wait_for_dependencies
from app.observability.logging import configure_logging

logger = logging.getLogger("recallshield.cli")
DEMO_NAMESPACE = uuid.UUID("0b5f8c2e-91d4-4c1b-a7e0-3c6f2d9e8a41")


def emit(payload: Any) -> None:
    print(json.dumps(payload, indent=2, default=str))


def load_demo_config(container: Container) -> dict[str, Any]:
    path = container.settings.curated_dir / "demo_inventory.yaml"
    if not path.exists():
        raise SystemExit(f"Demo configuration missing: {path}")
    return yaml.safe_load(path.read_text())


async def ready(container: Container, channels: tuple[str, ...] = ("dense", "sparse", "vision")) -> None:
    await wait_for_dependencies(container)
    if channels:
        await container.runtime.load_all_async(channels)
        failed = {k: v for k, v in container.runtime.status().items() if k in channels and not v["loaded"]}
        if failed:
            raise SystemExit(f"Encoders failed to load: {failed}")
    await container.collections.ensure_collections(container.runtime)
    mismatches = await container.collections.revision_mismatches()
    if mismatches:
        raise SystemExit(f"Index/encoder revision mismatch; run rebuild-index: {mismatches}")


async def process_jobs(container: Container, job_types: list[str] | None = None) -> int:
    worker = Worker(container, job_types)
    return await worker.run(drain=True)


async def cmd_download_models(container: Container, args: argparse.Namespace) -> None:
    container.runtime.load_all()
    emit(container.runtime.status())
    if not all(v["loaded"] for v in container.runtime.status().values()):
        raise SystemExit(1)


async def cmd_acquire(container: Container, args: argparse.Namespace) -> None:
    async with CpscClient(container.settings) as client:
        path = await container.snapshots.acquire(
            client, date.fromisoformat(args.start), date.fromisoformat(args.end), date_field=args.date_field
        )
    manifest = json.loads(path.read_text())
    emit({"manifest": str(path), "record_count": manifest["record_count"], "coverage": manifest["coverage"]})
    if manifest["coverage"]["windows_failed"]:
        raise SystemExit(2)


def resolve_snapshot(container: Container, snapshot: str) -> str:
    if snapshot == "corpus":
        pointer = container.settings.manifest_dir / "CORPUS_SNAPSHOT"
        if pointer.exists():
            return pointer.read_text().strip()
        snapshot = "latest"
    if snapshot != "latest":
        return snapshot
    manifests = [p for p in container.snapshots.list_manifests() if not p.stem.startswith("cpsc-published")]
    if not manifests:
        raise SystemExit("No snapshot manifests found; run `make acquire` or restore data/manifests")
    return max(manifests, key=lambda p: json.loads(p.read_text())["acquired_at_utc"]).stem


async def cmd_ingest(container: Container, args: argparse.Namespace) -> None:
    await ready(container, () if args.no_process else ("dense", "sparse", "vision"))
    snapshot_id = resolve_snapshot(container, args.snapshot)
    snapshot = container.snapshots.load(snapshot_id)
    exclude = set(args.exclude_recall_id or [])
    if args.exclude_demo_replay:
        exclude.add(str(load_demo_config(container)["replay"]["withheld_source_id"]))
    run_id, counts = await container.ingestion.ingest_snapshot(
        snapshot, mode="snapshot_import", exclude_source_ids=frozenset(exclude)
    )
    processed = 0 if args.no_process else await process_jobs(container)
    emit({"run_id": str(run_id), "snapshot_id": snapshot_id, "counts": counts.as_dict(), "jobs_processed": processed})


async def cmd_process_jobs(container: Container, args: argparse.Namespace) -> None:
    await ready(container)
    processed = await process_jobs(container, args.types)
    async with container.database.session() as session:
        stats = await queue_stats(session)
    emit({"processed": processed, "queue": stats})


async def upsert_user(container: Container, email: str, password: str | None) -> uuid.UUID:
    if not password:
        raise SystemExit(f"Password for {email} is not configured; run `make setup`")
    async with container.database.transaction() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(id=uuid.uuid5(DEMO_NAMESPACE, email), email=email, password_hash=hash_password(password))
            session.add(user)
        else:
            user.password_hash = hash_password(password)
        return user.id


async def cmd_seed_demo(container: Container, args: argparse.Namespace) -> None:
    await ready(container, ("dense", "sparse", "vision"))
    settings = container.settings
    config = load_demo_config(container)
    demo_id = await upsert_user(container, settings.demo_user_email, settings.demo_user_password)
    other_id = await upsert_user(container, settings.demo_second_user_email, settings.demo_second_user_password)
    owners = {"demo": demo_id, "other": other_id}
    created = 0
    for raw in config["items"]:
        item_id = uuid.uuid5(DEMO_NAMESPACE, f"item:{raw['key']}")
        image = None
        if raw.get("image"):
            path = settings.curated_dir / raw["image"]
            image = prepare_image(
                path.read_bytes(), max_bytes=settings.max_upload_bytes, max_megapixels=settings.max_image_megapixels
            )
        async with container.database.transaction() as session:
            if await session.get(InventoryItem, item_id) is not None:
                continue
            await create_item(
                session,
                settings,
                owners[raw.get("owner", "demo")],
                ItemFields(
                    name=raw["name"],
                    description=raw.get("description", ""),
                    brand=raw.get("brand"),
                    model=raw.get("model"),
                    upc=raw.get("upc"),
                    serial=raw.get("serial"),
                    purchase_date=date.fromisoformat(raw["purchase_date"]) if raw.get("purchase_date") else None,
                    category=raw.get("category"),
                    opt_in=bool(raw.get("opt_in", True)),
                ),
                image,
                synthetic=True,
                item_id=item_id,
            )
            created += 1
    processed = await process_jobs(container)
    emit(
        {
            "users": [settings.demo_user_email, settings.demo_second_user_email],
            "items_created": created,
            "jobs": processed,
        }
    )


async def notification_count(container: Container) -> int:
    async with container.database.session() as session:
        return int((await session.execute(select(func.count()).select_from(Notification))).scalar_one())


async def cmd_replay_demo(container: Container, args: argparse.Namespace) -> None:
    await ready(container)
    config = load_demo_config(container)["replay"]
    withheld = str(config["withheld_source_id"])
    snapshot_id = resolve_snapshot(container, args.snapshot)
    snapshot = container.snapshots.load(snapshot_id)
    before = await notification_count(container)
    run_id, counts = await container.ingestion.ingest_snapshot(
        snapshot, mode="historical_replay", only_source_ids=frozenset({withheld})
    )
    processed = await process_jobs(container)
    after = await notification_count(container)
    async with container.database.session() as session:
        recall = (await session.execute(select(Recall).where(Recall.source_id == withheld))).scalar_one_or_none()
    emit(
        {
            "label": "HISTORICAL REPLAY of a real past CPSC notice; not a new live recall",
            "withheld_source_id": withheld,
            "recall_title": recall.title if recall else None,
            "recall_date": recall.recall_date if recall else None,
            "run_id": str(run_id),
            "ingestion": {"new": counts.new, "updated": counts.updated, "unchanged": counts.unchanged},
            "jobs_processed": processed,
            "notifications_before": before,
            "notifications_after": after,
            "new_notifications": after - before,
        }
    )


async def cmd_reset_replay(container: Container, args: argparse.Namespace) -> None:
    await wait_for_dependencies(container)
    withheld = str(load_demo_config(container)["replay"]["withheld_source_id"])
    async with container.database.session() as session:
        recall = (await session.execute(select(Recall).where(Recall.source_id == withheld))).scalar_one_or_none()
        if recall is None:
            emit({"withheld_source_id": withheld, "removed": False, "reason": "not present"})
            return
        product_ids = [
            str(pid)
            for pid in (
                await session.execute(select(RecallProduct.id).where(RecallProduct.recall_id == recall.id))
            ).scalars()
        ]
        image_ids = [
            str(iid)
            for iid in (
                await session.execute(select(RecallImage.id).where(RecallImage.recall_id == recall.id))
            ).scalars()
        ]
    if product_ids:
        await container.qdrant.delete(
            RECALL_PRODUCTS, points_selector=models.PointIdsList(points=product_ids), wait=True
        )
    if image_ids:
        await container.qdrant.delete(RECALL_IMAGES, points_selector=models.PointIdsList(points=image_ids), wait=True)
    async with container.database.transaction() as session:
        await session.execute(delete(Job).where(Job.entity_id == recall.id))
        await session.execute(delete(Recall).where(Recall.id == recall.id))
        session.add(
            IngestionRun(
                id=uuid.uuid4(),
                source="cpsc",
                mode="replay_reset",
                status="succeeded",
                completed_at=datetime.now(UTC),
                counts_json={"removed_source_ids": [withheld], "products": len(product_ids), "images": len(image_ids)},
            )
        )
    emit({"withheld_source_id": withheld, "removed": True, "products": len(product_ids), "images": len(image_ids)})


async def cmd_retry_dead(container: Container, args: argparse.Namespace) -> None:
    async with container.database.transaction() as session:
        count = await requeue_dead(session, args.type)
    emit({"requeued": count})


async def cmd_status(container: Container, args: argparse.Namespace) -> None:
    await wait_for_dependencies(container)
    async with container.database.session() as session:
        stats = await queue_stats(session)
        counts = {
            "recalls": (await session.execute(select(func.count()).select_from(Recall))).scalar_one(),
            "products_active": (
                await session.execute(select(func.count()).where(RecallProduct.active.is_(True)))
            ).scalar_one(),
            "images_by_status": dict(
                (
                    await session.execute(
                        select(RecallImage.fetch_status, func.count()).group_by(RecallImage.fetch_status)
                    )
                ).all()
            ),
            "inventory_items": (
                await session.execute(select(func.count()).where(InventoryItem.deleted_at.is_(None)))
            ).scalar_one(),
        }
    emit({"database": counts, "queue": stats, "collections": await container.collections.collection_report()})


async def cmd_validate_curated(container: Container, args: argparse.Namespace) -> None:
    snapshot = container.snapshots.load(resolve_snapshot(container, args.snapshot))
    records = {str(r.record.get("RecallID")): r.record for r in snapshot.records}
    report: list[dict[str, Any]] = []
    failures = 0
    for source_id in container.curated.source_ids():
        notice = container.curated.for_source_id(source_id)
        record = records.get(source_id)
        if notice is None or record is None:
            failures += 1
            report.append({"source_id": source_id, "status": "missing_from_snapshot"})
            continue
        try:
            notice.validate_against(parse_cpsc_record(record))
            report.append({"source_id": source_id, "status": "ok", "title": record.get("Title", "")[:90]})
        except CuratedFixtureError as error:
            failures += 1
            report.append({"source_id": source_id, "status": "invalid", "error": str(error)})
    emit({"notices": len(report), "failures": failures, "report": report})
    if failures:
        raise SystemExit(1)


async def cmd_rebuild_index(container: Container, args: argparse.Namespace) -> None:
    await ready(container)
    result = await rebuild_collection(container, args.logical, args.suffix, switch=not args.no_switch)
    emit(result)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="recallshield")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download-models")
    acquire = sub.add_parser("acquire")
    acquire.add_argument("--start", required=True)
    acquire.add_argument("--end", default=datetime.now(UTC).date().isoformat())
    acquire.add_argument("--date-field", default="RecallDate", choices=["RecallDate", "LastPublishDate"])
    ingest = sub.add_parser("ingest")
    ingest.add_argument("--snapshot", default="corpus")
    ingest.add_argument("--exclude-recall-id", action="append")
    ingest.add_argument("--exclude-demo-replay", action="store_true")
    ingest.add_argument("--no-process", action="store_true")
    jobs = sub.add_parser("process-jobs")
    jobs.add_argument("--types", nargs="*")
    sub.add_parser("seed-demo")
    replay = sub.add_parser("replay-demo")
    replay.add_argument("--snapshot", default="corpus")
    retry = sub.add_parser("retry-dead")
    retry.add_argument("--type")
    sub.add_parser("reset-replay")
    sub.add_parser("status")
    validate = sub.add_parser("validate-curated")
    validate.add_argument("--snapshot", default="corpus")
    rebuild = sub.add_parser("rebuild-index")
    rebuild.add_argument("--logical", required=True, choices=["recall_products", "recall_images", "inventory"])
    rebuild.add_argument("--suffix", required=True)
    rebuild.add_argument("--no-switch", action="store_true")
    return parser


COMMANDS = {
    "download-models": cmd_download_models,
    "acquire": cmd_acquire,
    "ingest": cmd_ingest,
    "process-jobs": cmd_process_jobs,
    "seed-demo": cmd_seed_demo,
    "replay-demo": cmd_replay_demo,
    "retry-dead": cmd_retry_dead,
    "reset-replay": cmd_reset_replay,
    "status": cmd_status,
    "validate-curated": cmd_validate_curated,
    "rebuild-index": cmd_rebuild_index,
}


async def run(argv: list[str]) -> None:
    configure_logging("WARNING")
    args = build_parser().parse_args(argv)
    container = build_container(get_settings())
    try:
        await COMMANDS[args.command](container, args)
    finally:
        await container.close()


def main() -> None:
    asyncio.run(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
