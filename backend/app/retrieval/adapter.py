from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from qdrant_client import AsyncQdrantClient, models

from app.embeddings.encoders import SparseVector
from app.indexing.collections import DENSE, INVENTORY, RECALL_IMAGES, RECALL_PRODUCTS, SPARSE, VISION


@dataclass(frozen=True, slots=True)
class SearchFilters:
    category: str | None = None
    date_from: date | None = None
    date_to: date | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
        }


@dataclass(frozen=True, slots=True)
class VectorHit:
    point_id: str
    score: float
    payload: dict[str, Any]


def recall_filter(filters: SearchFilters | None, extra: Sequence[models.Condition] = ()) -> models.Filter:
    must: list[models.Condition] = [models.FieldCondition(key="active", match=models.MatchValue(value=True))]
    must.extend(extra)
    if filters is not None:
        if filters.category:
            must.append(models.FieldCondition(key="category", match=models.MatchValue(value=filters.category)))
        if filters.date_from or filters.date_to:
            must.append(
                models.FieldCondition(
                    key="recall_date",
                    range=models.DatetimeRange(
                        gte=datetime.combine(filters.date_from, datetime.min.time(), UTC)
                        if filters.date_from
                        else None,
                        lte=datetime.combine(filters.date_to, datetime.max.time(), UTC) if filters.date_to else None,
                    ),
                )
            )
    return models.Filter(must=must)


def to_hits(points: Sequence[models.ScoredPoint]) -> list[VectorHit]:
    return [VectorHit(point_id=str(p.id), score=float(p.score), payload=dict(p.payload or {})) for p in points]


class RetrievalAdapter:
    def __init__(self, client: AsyncQdrantClient, hnsw_ef: int) -> None:
        self._client = client
        self._hnsw_ef = hnsw_ef

    def _params(self, exact: bool, hnsw_ef: int | None) -> models.SearchParams:
        return models.SearchParams(hnsw_ef=hnsw_ef or self._hnsw_ef, exact=exact)

    async def dense_search(
        self,
        vector: np.ndarray,
        limit: int,
        filters: SearchFilters | None = None,
        *,
        exact: bool = False,
        hnsw_ef: int | None = None,
        collection: str = RECALL_PRODUCTS,
        query_filter: models.Filter | None = None,
    ) -> list[VectorHit]:
        response = await self._client.query_points(
            collection_name=collection,
            query=vector.tolist(),
            using=DENSE,
            limit=limit,
            query_filter=query_filter or recall_filter(filters),
            search_params=self._params(exact, hnsw_ef),
            with_payload=True,
        )
        return to_hits(response.points)

    async def sparse_search(
        self,
        vector: SparseVector,
        limit: int,
        filters: SearchFilters | None = None,
        *,
        collection: str = RECALL_PRODUCTS,
        query_filter: models.Filter | None = None,
    ) -> list[VectorHit]:
        if vector.is_empty:
            return []
        response = await self._client.query_points(
            collection_name=collection,
            query=models.SparseVector(indices=vector.indices, values=vector.values),
            using=SPARSE,
            limit=limit,
            query_filter=query_filter or recall_filter(filters),
            with_payload=True,
        )
        return to_hits(response.points)

    async def image_search(
        self,
        vector: np.ndarray,
        limit: int,
        filters: SearchFilters | None = None,
        *,
        exact: bool = False,
        hnsw_ef: int | None = None,
        exclude_image_ids: Sequence[str] = (),
        collection: str = RECALL_IMAGES,
        query_filter: models.Filter | None = None,
    ) -> list[VectorHit]:
        if query_filter is None:
            query_filter = recall_filter(filters)
            if exclude_image_ids:
                query_filter.must_not = [models.HasIdCondition(has_id=list(exclude_image_ids))]
        response = await self._client.query_points(
            collection_name=collection,
            query=vector.tolist(),
            using=VISION,
            limit=limit,
            query_filter=query_filter,
            search_params=self._params(exact, hnsw_ef),
            with_payload=True,
        )
        return to_hits(response.points)

    async def scroll(
        self,
        collection: str,
        scroll_filter: models.Filter | None,
        limit: int,
        offset: Any = None,
        with_vectors: bool = False,
    ) -> tuple[list[models.Record], Any]:
        return await self._client.scroll(
            collection_name=collection,
            scroll_filter=scroll_filter,
            limit=limit,
            offset=offset,
            with_payload=True,
            with_vectors=with_vectors,
        )

    async def inventory_dense(
        self,
        vector: np.ndarray,
        limit: int,
        *,
        exact: bool = False,
        hnsw_ef: int | None = None,
        user_ids: Sequence[str] | None = None,
    ) -> list[VectorHit]:
        return await self.dense_search(
            vector,
            limit,
            exact=exact,
            hnsw_ef=hnsw_ef,
            collection=INVENTORY,
            query_filter=inventory_filter(user_ids),
        )

    async def inventory_sparse(
        self, vector: SparseVector, limit: int, *, user_ids: Sequence[str] | None = None
    ) -> list[VectorHit]:
        return await self.sparse_search(vector, limit, collection=INVENTORY, query_filter=inventory_filter(user_ids))

    async def inventory_vision(
        self,
        vector: np.ndarray,
        limit: int,
        *,
        exact: bool = False,
        hnsw_ef: int | None = None,
        user_ids: Sequence[str] | None = None,
    ) -> list[VectorHit]:
        return await self.image_search(
            vector,
            limit,
            exact=exact,
            hnsw_ef=hnsw_ef,
            collection=INVENTORY,
            query_filter=inventory_filter(user_ids),
        )


def inventory_filter(user_ids: Sequence[str] | None) -> models.Filter:
    must: list[models.Condition] = [models.FieldCondition(key="opt_in", match=models.MatchValue(value=True))]
    if user_ids is not None:
        must.append(models.FieldCondition(key="user_id", match=models.MatchAny(any=list(user_ids))))
    return models.Filter(must=must)
