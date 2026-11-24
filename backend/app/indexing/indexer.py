import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from PIL import Image
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.config import PREPROCESSING_VERSION, SCHEMA_VERSION, Settings
from app.db.models import (
    ImageEmbeddingCache,
    InventoryItem,
    Recall,
    RecallIdentifier,
    RecallImage,
    RecallProduct,
)
from app.db.session import Database
from app.embeddings.encoders import SparseVector
from app.embeddings.runtime import EncoderRuntime
from app.embeddings.text import build_inventory_text
from app.indexing.collections import DENSE, INVENTORY, RECALL_IMAGES, RECALL_PRODUCTS, SPARSE, VISION

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class IndexOutcome:
    status: str
    points_upserted: int = 0
    points_deleted: int = 0
    detail: str = ""


def sparse_model(vector: SparseVector) -> models.SparseVector:
    return models.SparseVector(indices=vector.indices, values=vector.values)


def recall_date_payload(recall: Recall) -> str | None:
    return datetime.combine(recall.recall_date, datetime.min.time(), UTC).isoformat() if recall.recall_date else None


class Indexer:
    def __init__(
        self,
        client: AsyncQdrantClient,
        database: Database,
        runtime: EncoderRuntime,
        settings: Settings,
        targets: dict[str, str] | None = None,
    ) -> None:
        self._client = client
        self._db = database
        self._runtime = runtime
        self._settings = settings
        self._targets = targets or {}

    def target(self, logical: str) -> str:
        return self._targets.get(logical, logical)

    async def index_recall(self, recall_id: uuid.UUID, revision: int) -> IndexOutcome:
        async with self._db.session() as session:
            recall = await session.get(Recall, recall_id)
            if recall is None:
                return IndexOutcome("missing")
            if recall.revision != revision:
                return IndexOutcome("stale", detail=f"current revision {recall.revision}")
            products = (
                (await session.execute(select(RecallProduct).where(RecallProduct.recall_id == recall_id)))
                .scalars()
                .all()
            )
            active = [p for p in products if p.active]
            identifiers = (
                (
                    await session.execute(
                        select(RecallIdentifier).where(RecallIdentifier.product_id.in_([p.id for p in active]))
                    )
                )
                .scalars()
                .all()
            )
            image_products = set(
                (
                    await session.execute(
                        select(RecallImage.product_id).where(
                            RecallImage.recall_id == recall_id, RecallImage.active.is_(True)
                        )
                    )
                ).scalars()
            )
        by_product: dict[uuid.UUID, list[RecallIdentifier]] = {}
        for identifier in identifiers:
            by_product.setdefault(identifier.product_id, []).append(identifier)
        points: list[models.PointStruct] = []
        if active:
            texts = [p.retrieval_text or p.name for p in active]
            dense = await self._runtime.dense_documents(texts)
            sparse = await self._runtime.sparse_documents(texts)
            for product, dense_vector, sparse_vector in zip(active, dense, sparse, strict=True):
                vector: dict[str, Any] = {DENSE: dense_vector.tolist()}
                if not sparse_vector.is_empty:
                    vector[SPARSE] = sparse_model(sparse_vector)
                product_identifiers = by_product.get(product.id, [])
                points.append(
                    models.PointStruct(
                        id=str(product.id),
                        vector=vector,
                        payload={
                            "product_id": str(product.id),
                            "recall_id": str(recall.id),
                            "recall_number": recall.recall_number,
                            "brand_norm": product.brand_norm,
                            "model_keys": sorted(
                                {i.normalized_value for i in product_identifiers if i.kind == "model"}
                                | {i.relaxed_value for i in product_identifiers if i.kind == "model"}
                            ),
                            "gtin_keys": sorted(
                                {i.gtin14 or i.normalized_value for i in product_identifiers if i.kind == "gtin"}
                            ),
                            "category": product.category,
                            "recall_date": recall_date_payload(recall),
                            "active": True,
                            "source_revision": revision,
                            "schema_version": SCHEMA_VERSION,
                            "has_images": bool(image_products)
                            and (product.id in image_products or None in image_products),
                        },
                    )
                )
            await self._client.upsert(collection_name=self.target(RECALL_PRODUCTS), points=points, wait=True)
        inactive_ids = [str(p.id) for p in products if not p.active]
        if inactive_ids:
            await self._client.delete(
                collection_name=self.target(RECALL_PRODUCTS),
                points_selector=models.PointIdsList(points=inactive_ids),
                wait=True,
            )
        async with self._db.transaction() as session:
            await session.execute(
                update(RecallProduct)
                .where(RecallProduct.id.in_([p.id for p in active]), RecallProduct.revision == revision)
                .values(indexed_revision=revision)
            )
            await session.execute(
                update(Recall)
                .where(Recall.id == recall_id, Recall.revision == revision)
                .values(indexed_revision=revision)
            )
        return IndexOutcome("indexed", points_upserted=len(points), points_deleted=len(inactive_ids))

    async def cached_image_vectors(self, images: list[tuple[str, Image.Image]]) -> dict[str, np.ndarray]:
        revision = self._settings.vision_model_revision
        hashes = sorted({sha for sha, _ in images})
        cached: dict[str, np.ndarray] = {}
        async with self._db.session() as session:
            rows = (
                (
                    await session.execute(
                        select(ImageEmbeddingCache).where(
                            ImageEmbeddingCache.sha256.in_(hashes),
                            ImageEmbeddingCache.model_revision == revision,
                            ImageEmbeddingCache.preprocessing_version == PREPROCESSING_VERSION,
                        )
                    )
                )
                .scalars()
                .all()
            )
        for row in rows:
            cached[row.sha256] = np.asarray(row.vector, dtype=np.float32)
        missing = [(sha, image) for sha, image in images if sha not in cached]
        unique_missing = list({sha: image for sha, image in missing}.items())
        if unique_missing:
            vectors = await self._runtime.image_vectors([image for _, image in unique_missing])
            async with self._db.transaction() as session:
                for (sha, _), vector in zip(unique_missing, vectors, strict=True):
                    cached[sha] = vector
                    await session.execute(
                        insert(ImageEmbeddingCache)
                        .values(
                            sha256=sha,
                            model_revision=revision,
                            preprocessing_version=PREPROCESSING_VERSION,
                            vector=[float(x) for x in vector],
                        )
                        .on_conflict_do_nothing()
                    )
        return cached

    async def index_recall_images(self, recall_id: uuid.UUID, revision: int) -> IndexOutcome:
        async with self._db.session() as session:
            recall = await session.get(Recall, recall_id)
            if recall is None:
                return IndexOutcome("missing")
            if recall.revision != revision:
                return IndexOutcome("stale", detail=f"current revision {recall.revision}")
            images = (
                (await session.execute(select(RecallImage).where(RecallImage.recall_id == recall_id))).scalars().all()
            )
            categories = {
                p.id: p.category
                for p in (
                    await session.execute(select(RecallProduct).where(RecallProduct.recall_id == recall_id))
                ).scalars()
            }
        ready = [i for i in images if i.active and i.fetch_status == "fetched" and i.local_ref and i.sha256]
        loaded: list[tuple[RecallImage, Image.Image]] = []
        for image in ready:
            path = self._settings.image_dir / (image.local_ref or "")
            try:
                with Image.open(path) as handle:
                    loaded.append((image, handle.convert("RGB")))
            except OSError as error:
                logger.warning("image_load_failed", extra={"image_id": str(image.id), "error": str(error)})
        points: list[models.PointStruct] = []
        if loaded:
            vectors = await self.cached_image_vectors([(img.sha256 or "", pil) for img, pil in loaded])
            for image, _ in loaded:
                points.append(
                    models.PointStruct(
                        id=str(image.id),
                        vector={VISION: vectors[image.sha256 or ""].tolist()},
                        payload={
                            "image_id": str(image.id),
                            "recall_id": str(recall_id),
                            "product_id": str(image.product_id) if image.product_id else None,
                            "association_status": image.association_status,
                            "active": True,
                            "source_revision": revision,
                            "schema_version": SCHEMA_VERSION,
                            "category": categories.get(image.product_id) if image.product_id else None,
                            "recall_date": recall_date_payload(recall),
                        },
                    )
                )
            await self._client.upsert(collection_name=self.target(RECALL_IMAGES), points=points, wait=True)
        stale_ids = [str(i.id) for i in images if not i.active or i.fetch_status != "fetched"]
        if stale_ids:
            await self._client.delete(
                collection_name=self.target(RECALL_IMAGES),
                points_selector=models.PointIdsList(points=stale_ids),
                wait=True,
            )
        async with self._db.transaction() as session:
            await session.execute(
                update(RecallImage)
                .where(RecallImage.id.in_([i.id for i, _ in loaded]))
                .values(indexed_revision=revision)
            )
        return IndexOutcome("indexed", points_upserted=len(points), points_deleted=len(stale_ids))

    async def index_inventory(self, item_id: uuid.UUID, revision: int) -> IndexOutcome:
        async with self._db.session() as session:
            item = await session.get(InventoryItem, item_id)
        if item is None or item.deleted_at is not None:
            await self.delete_inventory_point(item_id)
            return IndexOutcome("deleted")
        if item.revision != revision:
            return IndexOutcome("stale", detail=f"current revision {item.revision}")
        if not item.opt_in:
            await self.delete_inventory_point(item_id)
            await self._mark_inventory(item_id, revision, "not_opted_in")
            return IndexOutcome("removed_opt_out")
        text = build_inventory_text(
            name=item.name,
            brand=item.brand,
            model=item.model,
            category=item.category,
            description=item.description,
        )
        dense = await self._runtime.dense_documents([text])
        sparse = (await self._runtime.sparse_documents([text]))[0]
        vector: dict[str, Any] = {DENSE: dense[0].tolist()}
        if not sparse.is_empty:
            vector[SPARSE] = sparse_model(sparse)
        if item.image_ref and item.image_sha256:
            path = self._settings.upload_dir / item.image_ref
            try:
                with Image.open(path) as handle:
                    rgb = handle.convert("RGB")
                vectors = await self.cached_image_vectors([(item.image_sha256, rgb)])
                vector[VISION] = vectors[item.image_sha256].tolist()
            except OSError as error:
                logger.warning("inventory_image_load_failed", extra={"item_id": str(item_id), "error": str(error)})
        payload = {
            "item_id": str(item.id),
            "user_id": str(item.user_id),
            "brand_norm": item.brand_norm,
            "model_keys": sorted({k for k in (item.model_norm, item.model_relaxed) if k}),
            "gtin_keys": [item.gtin14] if item.gtin14 else [],
            "category": item.category,
            "opt_in": True,
            "item_revision": revision,
            "schema_version": SCHEMA_VERSION,
        }
        await self._client.upsert(
            collection_name=self.target(INVENTORY),
            points=[models.PointStruct(id=str(item.id), vector=vector, payload=payload)],
            wait=True,
        )
        await self._mark_inventory(item_id, revision, "indexed")
        return IndexOutcome("indexed", points_upserted=1)

    async def _mark_inventory(self, item_id: uuid.UUID, revision: int, status: str) -> None:
        async with self._db.transaction() as session:
            await session.execute(
                update(InventoryItem)
                .where(InventoryItem.id == item_id, InventoryItem.revision == revision)
                .values(index_status=status, indexed_revision=revision)
            )

    async def delete_inventory_point(self, item_id: uuid.UUID) -> None:
        await self._client.delete(
            collection_name=self.target(INVENTORY),
            points_selector=models.PointIdsList(points=[str(item_id)]),
            wait=True,
        )
