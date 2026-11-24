import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import InventoryItem, Match, Notification
from app.embeddings.image_input import PreparedImage
from app.ingestion.normalize import clean_text, gtin_key, model_key, normalize_brand
from app.ingestion.snapshot import atomic_write_bytes
from app.jobs.queue import JobType, enqueue

EDITABLE_FIELDS = frozenset(
    {"name", "description", "brand", "model", "upc", "serial", "purchase_date", "category", "opt_in"}
)


class InventoryNotFound(LookupError):
    pass


class RevisionConflict(RuntimeError):
    def __init__(self, current: int) -> None:
        super().__init__(f"Revision conflict; current revision is {current}")
        self.current = current


@dataclass(frozen=True, slots=True)
class ItemFields:
    name: str
    description: str = ""
    brand: str | None = None
    model: str | None = None
    upc: str | None = None
    serial: str | None = None
    purchase_date: date | None = None
    category: str | None = None
    opt_in: bool = False


def derived_identity(brand: str | None, model: str | None, upc: str | None) -> dict[str, Any]:
    model_value = model_key(model) if model else None
    upc_value = gtin_key(upc) if upc else None
    return {
        "brand_norm": normalize_brand(brand),
        "model_norm": model_value.strict if model_value else None,
        "model_relaxed": model_value.relaxed if model_value else None,
        "gtin14": upc_value.gtin14 if upc_value and upc_value.valid else None,
    }


def store_private_image(settings: Settings, user_id: uuid.UUID, prepared: PreparedImage) -> str:
    relative = f"{user_id}/{prepared.sha256}.jpg"
    target = settings.upload_dir / relative
    if not target.exists():
        atomic_write_bytes(target, prepared.clean_bytes)
    return relative


async def owned_item(
    session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID, *, lock: bool = False
) -> InventoryItem:
    statement = select(InventoryItem).where(
        InventoryItem.id == item_id, InventoryItem.user_id == user_id, InventoryItem.deleted_at.is_(None)
    )
    if lock:
        statement = statement.with_for_update()
    item = (await session.execute(statement)).scalar_one_or_none()
    if item is None:
        raise InventoryNotFound(str(item_id))
    return item


async def create_item(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    fields: ItemFields,
    image: PreparedImage | None = None,
    *,
    synthetic: bool = False,
    item_id: uuid.UUID | None = None,
) -> InventoryItem:
    image_ref = store_private_image(settings, user_id, image) if image else None
    item = InventoryItem(
        id=item_id or uuid.uuid4(),
        user_id=user_id,
        name=clean_text(fields.name)[:120],
        description=clean_text(fields.description)[:500],
        brand=clean_text(fields.brand) or None,
        model=clean_text(fields.model) or None,
        upc=clean_text(fields.upc) or None,
        serial=(fields.serial or "").strip() or None,
        purchase_date=fields.purchase_date,
        category=clean_text(fields.category) or None,
        image_ref=image_ref,
        image_sha256=image.sha256 if image else None,
        opt_in=fields.opt_in,
        is_synthetic=synthetic,
        revision=1,
        index_status="pending",
        **derived_identity(fields.brand, fields.model, fields.upc),
    )
    session.add(item)
    await session.flush()
    await enqueue(session, JobType.INDEX_INVENTORY, item.id, 1)
    return item


async def update_item(
    session: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    changes: dict[str, Any],
    expected_revision: int,
    image: PreparedImage | None = None,
) -> InventoryItem:
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise ValueError(f"Unknown fields: {sorted(unknown)}")
    item = await owned_item(session, user_id, item_id, lock=True)
    if item.revision != expected_revision:
        raise RevisionConflict(item.revision)
    for key, value in changes.items():
        if key in {"name", "description", "brand", "model", "upc", "category"} and value is not None:
            value = clean_text(value) or (None if key not in {"name", "description"} else "")
        if key == "serial" and value is not None:
            value = value.strip() or None
        setattr(item, key, value)
    if image is not None:
        item.image_ref = store_private_image(settings, user_id, image)
        item.image_sha256 = image.sha256
    for key, value in derived_identity(item.brand, item.model, item.upc).items():
        setattr(item, key, value)
    item.revision += 1
    item.index_status = "pending"
    item.updated_at = datetime.now(UTC)
    await session.flush()
    await enqueue(session, JobType.INDEX_INVENTORY, item.id, item.revision)
    return item


async def delete_item(session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID) -> None:
    item = await owned_item(session, user_id, item_id, lock=True)
    image_ref = item.image_ref
    await session.execute(delete(Notification).where(Notification.item_id == item.id))
    await session.execute(delete(Match).where(Match.item_id == item.id))
    await session.execute(
        update(InventoryItem)
        .where(InventoryItem.id == item.id)
        .values(
            deleted_at=datetime.now(UTC),
            revision=item.revision + 1,
            serial=None,
            image_ref=None,
            image_sha256=None,
            opt_in=False,
            index_status="deleted",
            updated_at=datetime.now(UTC),
        )
    )
    await enqueue(
        session,
        JobType.DELETE_INVENTORY_INDEX,
        item.id,
        item.revision + 1,
        {"image_ref": image_ref},
    )
