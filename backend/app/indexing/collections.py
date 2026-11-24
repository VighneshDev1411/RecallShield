from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.config import DENSE_DIMENSION, SCHEMA_VERSION, TEXT_BUILDER_VERSION, VISION_DIMENSION, Settings
from app.db.models import IndexVersion
from app.db.session import Database
from app.embeddings.runtime import EncoderRuntime

RECALL_PRODUCTS = "recall_products"
RECALL_IMAGES = "recall_images"
INVENTORY = "inventory"
LOGICAL_COLLECTIONS = (RECALL_PRODUCTS, RECALL_IMAGES, INVENTORY)

DENSE = "dense"
SPARSE = "sparse"
VISION = "vision"


@dataclass(frozen=True, slots=True)
class HnswSettings:
    m: int
    ef_construct: int
    full_scan_threshold: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "m": self.m,
            "ef_construct": self.ef_construct,
            "full_scan_threshold": self.full_scan_threshold,
        }


PAYLOAD_SCHEMAS: dict[str, dict[str, models.PayloadSchemaType]] = {
    RECALL_PRODUCTS: {
        "product_id": models.PayloadSchemaType.KEYWORD,
        "recall_id": models.PayloadSchemaType.KEYWORD,
        "recall_number": models.PayloadSchemaType.KEYWORD,
        "brand_norm": models.PayloadSchemaType.KEYWORD,
        "model_keys": models.PayloadSchemaType.KEYWORD,
        "gtin_keys": models.PayloadSchemaType.KEYWORD,
        "category": models.PayloadSchemaType.KEYWORD,
        "active": models.PayloadSchemaType.BOOL,
        "source_revision": models.PayloadSchemaType.INTEGER,
        "recall_date": models.PayloadSchemaType.DATETIME,
        "has_images": models.PayloadSchemaType.BOOL,
    },
    RECALL_IMAGES: {
        "image_id": models.PayloadSchemaType.KEYWORD,
        "recall_id": models.PayloadSchemaType.KEYWORD,
        "product_id": models.PayloadSchemaType.KEYWORD,
        "association_status": models.PayloadSchemaType.KEYWORD,
        "active": models.PayloadSchemaType.BOOL,
        "source_revision": models.PayloadSchemaType.INTEGER,
        "category": models.PayloadSchemaType.KEYWORD,
        "recall_date": models.PayloadSchemaType.DATETIME,
    },
    INVENTORY: {
        "item_id": models.PayloadSchemaType.KEYWORD,
        "user_id": models.PayloadSchemaType.KEYWORD,
        "brand_norm": models.PayloadSchemaType.KEYWORD,
        "model_keys": models.PayloadSchemaType.KEYWORD,
        "gtin_keys": models.PayloadSchemaType.KEYWORD,
        "category": models.PayloadSchemaType.KEYWORD,
        "opt_in": models.PayloadSchemaType.BOOL,
        "item_revision": models.PayloadSchemaType.INTEGER,
    },
}


def vectors_config(logical: str, hnsw: HnswSettings, quantization: bool = False) -> dict[str, models.VectorParams]:
    hnsw_config = models.HnswConfigDiff(
        m=hnsw.m, ef_construct=hnsw.ef_construct, full_scan_threshold=hnsw.full_scan_threshold
    )
    quantization_config = (
        models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(type=models.ScalarType.INT8, quantile=0.99, always_ram=True)
        )
        if quantization
        else None
    )
    dense = models.VectorParams(
        size=DENSE_DIMENSION,
        distance=models.Distance.COSINE,
        hnsw_config=hnsw_config,
        quantization_config=quantization_config,
    )
    vision = models.VectorParams(
        size=VISION_DIMENSION,
        distance=models.Distance.COSINE,
        hnsw_config=hnsw_config,
        quantization_config=quantization_config,
    )
    if logical == RECALL_PRODUCTS:
        return {DENSE: dense}
    if logical == RECALL_IMAGES:
        return {VISION: vision}
    return {DENSE: dense, VISION: vision}


def sparse_config(logical: str) -> dict[str, models.SparseVectorParams] | None:
    if logical == RECALL_IMAGES:
        return None
    return {SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)}


class CollectionManager:
    def __init__(self, client: AsyncQdrantClient, database: Database, settings: Settings) -> None:
        self._client = client
        self._db = database
        self._settings = settings

    def default_hnsw(self) -> HnswSettings:
        return HnswSettings(m=self._settings.hnsw_m, ef_construct=self._settings.hnsw_ef_construct)

    async def alias_target(self, logical: str) -> str | None:
        aliases = await self._client.get_aliases()
        for alias in aliases.aliases:
            if alias.alias_name == logical:
                return alias.collection_name
        return None

    async def create_physical(
        self,
        logical: str,
        physical: str,
        *,
        hnsw: HnswSettings | None = None,
        quantization: bool = False,
        payload_schema: dict[str, models.PayloadSchemaType] | None = None,
    ) -> None:
        hnsw = hnsw or self.default_hnsw()
        await self._client.create_collection(
            collection_name=physical,
            vectors_config=vectors_config(logical, hnsw, quantization),
            sparse_vectors_config=sparse_config(logical),
            hnsw_config=models.HnswConfigDiff(
                m=hnsw.m, ef_construct=hnsw.ef_construct, full_scan_threshold=hnsw.full_scan_threshold
            ),
            on_disk_payload=False,
        )
        for field_name, schema in (payload_schema or PAYLOAD_SCHEMAS[logical]).items():
            await self._client.create_payload_index(
                collection_name=physical, field_name=field_name, field_schema=schema, wait=True
            )

    async def register(
        self, logical: str, physical: str, runtime: EncoderRuntime | None, status: str, hnsw: HnswSettings
    ) -> None:
        encoders = self.expected_encoders()
        if runtime is not None:
            for channel, info in runtime.infos().items():
                if info is not None:
                    encoders[channel] = {
                        "model": info.name,
                        "revision": info.revision,
                        "preprocessing": info.preprocessing,
                    }
        values = {
            "logical_name": logical,
            "schema_version": SCHEMA_VERSION,
            "encoders": {**encoders, "text_builder": TEXT_BUILDER_VERSION},
            "hnsw": hnsw.as_dict(),
            "status": status,
        }
        async with self._db.transaction() as session:
            await session.execute(
                insert(IndexVersion)
                .values(collection_name=physical, **values)
                .on_conflict_do_update(index_elements=["collection_name"], set_=values)
            )

    def expected_encoders(self) -> dict[str, dict[str, str]]:
        return {
            "dense": {"model": self._settings.dense_model, "revision": self._settings.dense_model_revision},
            "sparse": {
                "model": self._settings.sparse_model,
                "revision": self._settings.sparse_model_revision,
            },
            "vision": {
                "model": self._settings.vision_model,
                "revision": self._settings.vision_model_revision,
            },
        }

    async def ensure_collections(self, runtime: EncoderRuntime | None = None) -> dict[str, str]:
        targets: dict[str, str] = {}
        for logical in LOGICAL_COLLECTIONS:
            target = await self.alias_target(logical)
            if target is None:
                physical = self._settings.collection_name(logical)
                if not await self._client.collection_exists(physical):
                    await self.create_physical(logical, physical)
                await self._client.update_collection_aliases(
                    change_aliases_operations=[
                        models.CreateAliasOperation(
                            create_alias=models.CreateAlias(collection_name=physical, alias_name=logical)
                        )
                    ]
                )
                await self.register(logical, physical, runtime, "active", self.default_hnsw())
                async with self._db.transaction() as session:
                    await session.execute(
                        update(IndexVersion)
                        .where(IndexVersion.collection_name == physical)
                        .values(activated_at=datetime.now(UTC))
                    )
                target = physical
            targets[logical] = target
        return targets

    async def switch_alias(self, logical: str, new_physical: str) -> str | None:
        previous = await self.alias_target(logical)
        operations: list[Any] = []
        if previous is not None:
            operations.append(models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=logical)))
        operations.append(
            models.CreateAliasOperation(
                create_alias=models.CreateAlias(collection_name=new_physical, alias_name=logical)
            )
        )
        await self._client.update_collection_aliases(change_aliases_operations=operations)
        async with self._db.transaction() as session:
            if previous is not None:
                await session.execute(
                    update(IndexVersion).where(IndexVersion.collection_name == previous).values(status="retained")
                )
            await session.execute(
                update(IndexVersion)
                .where(IndexVersion.collection_name == new_physical)
                .values(status="active", activated_at=datetime.now(UTC))
            )
        return previous

    async def revision_mismatches(self) -> list[str]:
        expected = self.expected_encoders()
        problems: list[str] = []
        async with self._db.session() as session:
            rows = (await session.execute(select(IndexVersion).where(IndexVersion.status == "active"))).scalars().all()
        for row in rows:
            if row.schema_version != SCHEMA_VERSION:
                problems.append(f"{row.collection_name}: schema_version {row.schema_version} != {SCHEMA_VERSION}")
            for channel, spec in expected.items():
                recorded = row.encoders.get(channel)
                if recorded and recorded.get("revision") != spec["revision"]:
                    problems.append(
                        f"{row.collection_name}: {channel} revision {recorded.get('revision')} != {spec['revision']}"
                    )
        return problems

    async def collection_report(self) -> dict[str, Any]:
        report: dict[str, Any] = {}
        for logical in LOGICAL_COLLECTIONS:
            target = await self.alias_target(logical)
            if target is None:
                report[logical] = {"alias": None}
                continue
            info = await self._client.get_collection(target)
            report[logical] = {
                "alias": target,
                "status": str(info.status.value if hasattr(info.status, "value") else info.status),
                "optimizer_status": str(info.optimizer_status),
                "points_count": info.points_count,
                "indexed_vectors_count": info.indexed_vectors_count,
                "segments_count": info.segments_count,
            }
        return report
