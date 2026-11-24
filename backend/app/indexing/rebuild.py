import time
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from app.db.models import InventoryItem, Recall, RecallImage, RecallProduct
from app.indexing.collections import INVENTORY, RECALL_IMAGES, RECALL_PRODUCTS
from app.indexing.indexer import Indexer

if TYPE_CHECKING:
    from app.container import Container


async def expected_points(container: "Container", logical: str) -> int:
    async with container.database.session() as session:
        if logical == RECALL_PRODUCTS:
            statement = select(func.count()).where(RecallProduct.active.is_(True))
        elif logical == RECALL_IMAGES:
            statement = select(func.count()).where(RecallImage.active.is_(True), RecallImage.fetch_status == "fetched")
        else:
            statement = select(func.count()).where(InventoryItem.deleted_at.is_(None), InventoryItem.opt_in.is_(True))
        return int((await session.execute(statement)).scalar_one())


async def rebuild_collection(container: "Container", logical: str, suffix: str, *, switch: bool) -> dict[str, Any]:
    physical = f"{logical}_{suffix}"
    if await container.qdrant.collection_exists(physical):
        raise SystemExit(f"Collection {physical} already exists; choose a new suffix")
    started = time.perf_counter()
    manager = container.collections
    hnsw = manager.default_hnsw()
    await manager.create_physical(logical, physical, hnsw=hnsw)
    await manager.register(logical, physical, container.runtime, "building", hnsw)
    indexer = Indexer(
        container.qdrant, container.database, container.runtime, container.settings, targets={logical: physical}
    )
    async with container.database.session() as session:
        if logical == INVENTORY:
            entities = [
                (row.id, row.revision)
                for row in (
                    await session.execute(
                        select(InventoryItem.id, InventoryItem.revision).where(InventoryItem.deleted_at.is_(None))
                    )
                ).all()
            ]
        else:
            entities = [
                (row.id, row.revision)
                for row in (
                    await session.execute(select(Recall.id, Recall.revision).where(Recall.status == "active"))
                ).all()
            ]
    for entity_id, revision in entities:
        if logical == RECALL_PRODUCTS:
            await indexer.index_recall(entity_id, revision)
        elif logical == RECALL_IMAGES:
            await indexer.index_recall_images(entity_id, revision)
        else:
            await indexer.index_inventory(entity_id, revision)
    info = await container.qdrant.get_collection(physical)
    expected = await expected_points(container, logical)
    valid = info.points_count == expected
    previous = None
    if switch and valid:
        previous = await manager.switch_alias(logical, physical)
    return {
        "logical": logical,
        "physical": physical,
        "points": info.points_count,
        "expected": expected,
        "valid": valid,
        "switched": switch and valid,
        "previous_retained_for_rollback": previous,
        "duration_s": round(time.perf_counter() - started, 1),
    }
