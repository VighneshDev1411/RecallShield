import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import InventoryItem, Match, Notification
from app.models.domain import CandidateStrength, MatchStatus, VerificationResult

ALERTABLE_STATUSES = frozenset({MatchStatus.CRITERIA_MATCHED, MatchStatus.NEEDS_VERIFICATION})
ALERTABLE_STRENGTHS = frozenset({CandidateStrength.STRICT_EXACT})
PERSISTED_STRENGTHS = frozenset(
    {CandidateStrength.STRICT_EXACT, CandidateStrength.RELAXED_EXACT, CandidateStrength.STRONG_SEMANTIC}
)


@dataclass(frozen=True, slots=True)
class PersistOutcome:
    match_id: uuid.UUID | None
    match_created: bool
    notification_created: bool
    skipped_reason: str | None = None


def notification_key(
    item_id: uuid.UUID, recall_id: uuid.UUID, recall_revision: int, status: str, signature: str
) -> str:
    return hashlib.sha256(f"{item_id}|{recall_id}|{recall_revision}|{status}|{signature}".encode()).hexdigest()


def alert_eligible(status: MatchStatus, strength: CandidateStrength, opt_in: bool) -> bool:
    return opt_in and status in ALERTABLE_STATUSES and strength in ALERTABLE_STRENGTHS


async def persist_match(
    session: AsyncSession,
    *,
    item_id: uuid.UUID,
    item_revision: int,
    product_id: uuid.UUID,
    recall_id: uuid.UUID,
    recall_revision: int,
    verification: VerificationResult,
    strength: CandidateStrength,
    direction: str,
    trace: dict[str, Any],
) -> PersistOutcome:
    item = (
        await session.execute(select(InventoryItem).where(InventoryItem.id == item_id).with_for_update())
    ).scalar_one_or_none()
    if item is None or item.deleted_at is not None:
        return PersistOutcome(None, False, False, "item_deleted")
    if item.revision != item_revision:
        return PersistOutcome(None, False, False, "stale_item_revision")
    if strength not in PERSISTED_STRENGTHS:
        return PersistOutcome(None, False, False, "weak_candidate")
    evidence = [row.as_dict() for row in verification.evidence]
    inserted = await session.execute(
        insert(Match)
        .values(
            id=uuid.uuid4(),
            item_id=item_id,
            product_id=product_id,
            recall_id=recall_id,
            recall_revision=recall_revision,
            item_revision=item_revision,
            status=verification.status.value,
            direction=direction,
            candidate_strength=strength.value,
            criteria_signature=verification.criteria_signature,
            evidence_json=evidence,
            retrieval_trace_json=trace,
        )
        .on_conflict_do_nothing(constraint="uq_matches_item_product_revisions")
        .returning(Match.id)
    )
    match_id = inserted.scalar_one_or_none()
    created = match_id is not None
    if match_id is None:
        match_id = (
            await session.execute(
                select(Match.id).where(
                    Match.item_id == item_id,
                    Match.product_id == product_id,
                    Match.recall_revision == recall_revision,
                    Match.item_revision == item_revision,
                )
            )
        ).scalar_one()
    await session.execute(
        update(Match)
        .where(
            Match.item_id == item_id,
            Match.product_id == product_id,
            Match.id != match_id,
            Match.superseded_at.is_(None),
        )
        .values(superseded_at=datetime.now(UTC), updated_at=datetime.now(UTC))
    )
    if not alert_eligible(verification.status, strength, item.opt_in):
        return PersistOutcome(match_id, created, False, None if created else "already_recorded")
    existing = (
        (
            await session.execute(
                select(Notification).where(
                    and_(
                        Notification.item_id == item_id,
                        Notification.recall_id == recall_id,
                        Notification.superseded_at.is_(None),
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    if any(n.status == verification.status.value for n in existing):
        return PersistOutcome(match_id, created, False, "notice_already_alerted")
    if existing:
        await session.execute(
            update(Notification)
            .where(Notification.id.in_([n.id for n in existing]))
            .values(superseded_at=datetime.now(UTC))
        )
    key = notification_key(
        item_id, recall_id, recall_revision, verification.status.value, verification.criteria_signature
    )
    notified = await session.execute(
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=item.user_id,
            match_id=match_id,
            item_id=item_id,
            recall_id=recall_id,
            dedupe_key=key,
            status=verification.status.value,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(Notification.id)
    )
    return PersistOutcome(match_id, created, notified.scalar_one_or_none() is not None)
