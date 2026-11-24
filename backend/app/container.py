from dataclasses import dataclass

import httpx
from qdrant_client import AsyncQdrantClient

from app.config import Settings, get_settings
from app.db.session import Database
from app.embeddings.runtime import EncoderRuntime
from app.indexing.collections import CollectionManager
from app.indexing.indexer import Indexer
from app.ingestion.curated import CuratedCatalog
from app.ingestion.service import IngestionService
from app.ingestion.snapshot import SnapshotStore
from app.inventory.matching import MatchingService
from app.retrieval.adapter import RetrievalAdapter
from app.retrieval.service import SearchService


@dataclass(slots=True)
class Container:
    settings: Settings
    database: Database
    qdrant: AsyncQdrantClient
    runtime: EncoderRuntime
    collections: CollectionManager
    indexer: Indexer
    adapter: RetrievalAdapter
    search: SearchService
    matching: MatchingService
    curated: CuratedCatalog
    ingestion: IngestionService
    snapshots: SnapshotStore

    async def close(self) -> None:
        self.runtime.shutdown()
        await self.qdrant.close()
        await self.database.dispose()


def make_qdrant_client(settings: Settings, timeout: int = 30) -> AsyncQdrantClient:
    return AsyncQdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
        timeout=timeout,
        limits=httpx.Limits(max_connections=64, max_keepalive_connections=16, keepalive_expiry=1.0),
    )


def build_container(settings: Settings | None = None, runtime: EncoderRuntime | None = None) -> Container:
    settings = settings or get_settings()
    database = Database(settings)
    qdrant = make_qdrant_client(settings)
    runtime = runtime or EncoderRuntime(settings=settings)
    adapter = RetrievalAdapter(qdrant, settings.hnsw_ef)
    search = SearchService(database, adapter, runtime, settings)
    curated = CuratedCatalog.load(settings.curated_dir)
    return Container(
        settings=settings,
        database=database,
        qdrant=qdrant,
        runtime=runtime,
        collections=CollectionManager(qdrant, database, settings),
        indexer=Indexer(qdrant, database, runtime, settings),
        adapter=adapter,
        search=search,
        matching=MatchingService(qdrant, database, adapter, search, settings),
        curated=curated,
        ingestion=IngestionService(database, curated),
        snapshots=SnapshotStore(settings),
    )
