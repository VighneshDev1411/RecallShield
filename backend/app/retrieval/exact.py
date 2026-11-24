import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Recall, RecallIdentifier, RecallProduct
from app.ingestion.normalize import gtin_key, model_key


@dataclass(frozen=True, slots=True)
class ExactEvidence:
    kind: str
    match_type: str
    raw_value: str
    evidence_text: str
    provenance: str
    trust: str


@dataclass(slots=True)
class ExactResult:
    matches: dict[str, str] = field(default_factory=dict)
    evidence: dict[str, list[ExactEvidence]] = field(default_factory=dict)
    truncated: bool = False
    invalid_upc: bool = False
    queried: list[str] = field(default_factory=list)


async def exact_lookup(
    session: AsyncSession,
    *,
    model: str | None,
    upc: str | None,
    cap: int,
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> ExactResult:
    result = ExactResult()
    clauses = []
    model_strict = model_relaxed = None
    gtin14 = None
    if model:
        key = model_key(model)
        if key is not None:
            model_strict, model_relaxed = key.strict, key.relaxed
            result.queried.append("model")
            clauses.append(
                and_(
                    RecallIdentifier.kind == "model",
                    or_(
                        RecallIdentifier.normalized_value == model_strict,
                        RecallIdentifier.relaxed_value == model_relaxed,
                    ),
                )
            )
    if upc:
        upc_key = gtin_key(upc)
        if upc_key.valid and upc_key.gtin14:
            gtin14 = upc_key.gtin14
            result.queried.append("gtin")
            clauses.append(and_(RecallIdentifier.kind == "gtin", RecallIdentifier.gtin14 == gtin14))
        else:
            result.invalid_upc = True
    if not clauses:
        return result
    statement = (
        select(RecallIdentifier, RecallProduct.id)
        .join(RecallProduct, RecallProduct.id == RecallIdentifier.product_id)
        .join(Recall, Recall.id == RecallProduct.recall_id)
        .where(
            or_(*clauses),
            RecallProduct.active.is_(True),
            Recall.status == "active",
            RecallIdentifier.active.is_(True),
        )
        .order_by(RecallProduct.id, RecallIdentifier.kind, RecallIdentifier.normalized_value)
        .limit(cap * 4 + 1)
    )
    if category:
        statement = statement.where(RecallProduct.category == category)
    if date_from:
        statement = statement.where(Recall.recall_date >= date_from)
    if date_to:
        statement = statement.where(Recall.recall_date <= date_to)
    rows = (await session.execute(statement)).all()
    for identifier, product_id in rows:
        pid = str(product_id)
        if identifier.kind == "model":
            match_type = "strict" if identifier.normalized_value == model_strict else "relaxed"
        else:
            match_type = "strict"
        current = result.matches.get(pid)
        if current != "strict":
            if pid not in result.matches and len(result.matches) >= cap:
                result.truncated = True
                continue
            result.matches[pid] = match_type
        result.evidence.setdefault(pid, []).append(
            ExactEvidence(
                kind=identifier.kind,
                match_type=match_type,
                raw_value=identifier.raw_value,
                evidence_text=identifier.evidence_text,
                provenance=identifier.provenance,
                trust=identifier.trust,
            )
        )
    if len(rows) > cap * 4:
        result.truncated = True
    return result


def as_uuid_list(product_ids: list[str]) -> list[uuid.UUID]:
    return [uuid.UUID(pid) for pid in product_ids]
