import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Recall, RecallIdentifier, RecallImage, RecallProduct, RecallRule
from app.models.domain import ReviewStatus, RuleKind, RuleSpec


@dataclass(slots=True)
class HydratedProduct:
    product: RecallProduct
    recall: Recall
    identifiers: list[RecallIdentifier] = field(default_factory=list)
    rules: list[RecallRule] = field(default_factory=list)
    images: list[RecallImage] = field(default_factory=list)

    def rule_specs(self) -> list[RuleSpec]:
        return [
            RuleSpec(
                rule_id=str(rule.id),
                group_id=rule.group_id,
                kind=RuleKind(rule.kind),
                operator=rule.operator,
                value=rule.value_json,
                required=rule.required,
                review_status=ReviewStatus(rule.review_status),
                source_excerpt=rule.source_excerpt,
                source_url=rule.source_url,
                coverage_complete=rule.coverage_complete,
            )
            for rule in self.rules
            if rule.active
        ]

    def best_image(self) -> RecallImage | None:
        fetched = [i for i in self.images if i.active and i.fetch_status == "fetched"]
        exact = [i for i in fetched if i.product_id == self.product.id]
        pool = exact or [i for i in fetched if i.product_id is None or i.product_id == self.product.id]
        return min(pool, key=lambda i: i.position) if pool else None

    def model_display(self, limit: int = 6) -> list[str]:
        ordered = sorted(
            (i for i in self.identifiers if i.kind == "model"),
            key=lambda i: (i.provenance != "curated", i.association != "product", i.raw_value),
        )
        return list(dict.fromkeys(i.raw_value for i in ordered))[:limit]


async def current_revisions(session: AsyncSession, product_ids: list[uuid.UUID]) -> dict[str, tuple[int, bool]]:
    if not product_ids:
        return {}
    rows = (
        await session.execute(
            select(RecallProduct.id, Recall.revision, RecallProduct.active, Recall.status)
            .join(Recall, Recall.id == RecallProduct.recall_id)
            .where(RecallProduct.id.in_(product_ids))
        )
    ).all()
    return {str(pid): (revision, active and status == "active") for pid, revision, active, status in rows}


async def active_products_by_recall(session: AsyncSession, recall_ids: list[uuid.UUID]) -> dict[str, list[str]]:
    if not recall_ids:
        return {}
    rows = (
        await session.execute(
            select(RecallProduct.recall_id, RecallProduct.id)
            .where(RecallProduct.recall_id.in_(recall_ids), RecallProduct.active.is_(True))
            .order_by(RecallProduct.recall_id, RecallProduct.id)
        )
    ).all()
    grouped: dict[str, list[str]] = defaultdict(list)
    for recall_id, product_id in rows:
        grouped[str(recall_id)].append(str(product_id))
    return grouped


async def hydrate_products(session: AsyncSession, product_ids: list[uuid.UUID]) -> dict[str, HydratedProduct]:
    if not product_ids:
        return {}
    rows = (
        await session.execute(
            select(RecallProduct, Recall)
            .join(Recall, Recall.id == RecallProduct.recall_id)
            .where(RecallProduct.id.in_(product_ids))
        )
    ).all()
    hydrated = {
        str(product.id): HydratedProduct(product=product, recall=recall)
        for product, recall in rows
        if product.active and recall.status == "active"
    }
    ids = [uuid.UUID(pid) for pid in hydrated]
    recall_ids = list({h.recall.id for h in hydrated.values()})
    for identifier in (
        await session.execute(select(RecallIdentifier).where(RecallIdentifier.product_id.in_(ids)))
    ).scalars():
        hydrated[str(identifier.product_id)].identifiers.append(identifier)
    for rule in (await session.execute(select(RecallRule).where(RecallRule.product_id.in_(ids)))).scalars():
        hydrated[str(rule.product_id)].rules.append(rule)
    images_by_recall: dict[uuid.UUID, list[RecallImage]] = defaultdict(list)
    for image in (await session.execute(select(RecallImage).where(RecallImage.recall_id.in_(recall_ids)))).scalars():
        images_by_recall[image.recall_id].append(image)
    for item in hydrated.values():
        item.images = images_by_recall.get(item.recall.id, [])
    return hydrated
