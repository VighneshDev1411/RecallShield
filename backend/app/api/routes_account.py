import uuid
from datetime import UTC, datetime
from typing import Any

import orjson
from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    container_of,
    current_user,
    db_session,
    decode_cursor,
    encode_cursor,
    limiter_dependency,
    verify_origin,
)
from app.api.errors import ApiError
from app.api.routes_search import read_upload
from app.api.security import authenticate, create_session, revoke_session
from app.db.models import InventoryItem, Match, Notification, Recall, RecallProduct, User
from app.ingestion.normalize import gtin_key, mask_serial
from app.inventory.service import (
    InventoryNotFound,
    ItemFields,
    RevisionConflict,
    create_item,
    delete_item,
    owned_item,
    update_item,
)
from app.schemas.api import (
    InventoryCreate,
    InventoryItemOut,
    InventoryPage,
    InventoryPatch,
    LoginRequest,
    MatchOut,
    MatchPage,
    MeResponse,
    NotificationOut,
    NotificationPage,
    NotificationPatch,
)

router = APIRouter(prefix="/api/v1")


@router.post("/auth/login", dependencies=[Depends(verify_origin), Depends(limiter_dependency("auth_limiter"))])
async def login(
    body: LoginRequest, request: Request, response: Response, session: AsyncSession = Depends(db_session)
) -> dict[str, Any]:
    container = container_of(request)
    user = await authenticate(session, body.email, body.password)
    if user is None:
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    token, expires_at = await create_session(session, user.id, container.settings.session_ttl_hours)
    await session.commit()
    response.set_cookie(
        container.settings.session_cookie_name,
        token,
        httponly=True,
        samesite="lax",
        secure=container.settings.cookie_secure,
        expires=expires_at,
        path="/",
    )
    return {"ok": True, "email": user.email, "expires_at": expires_at}


@router.post("/auth/logout", dependencies=[Depends(verify_origin)])
async def logout(request: Request, response: Response, session: AsyncSession = Depends(db_session)) -> dict[str, bool]:
    container = container_of(request)
    token = request.cookies.get(container.settings.session_cookie_name)
    if token:
        await revoke_session(session, token)
        await session.commit()
    response.delete_cookie(container.settings.session_cookie_name, path="/")
    return {"ok": True}


@router.get("/me", response_model=MeResponse)
async def me(user: User = Depends(current_user), session: AsyncSession = Depends(db_session)) -> MeResponse:
    inventory = await session.execute(
        select(func.count()).where(InventoryItem.user_id == user.id, InventoryItem.deleted_at.is_(None))
    )
    unread = await session.execute(
        select(func.count()).where(
            Notification.user_id == user.id, Notification.read_at.is_(None), Notification.superseded_at.is_(None)
        )
    )
    return MeResponse(
        id=user.id,
        email=user.email,
        is_demo=user.is_demo,
        inventory_count=int(inventory.scalar_one()),
        unread_notifications=int(unread.scalar_one()),
    )


async def active_match_counts(session: AsyncSession, item_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not item_ids:
        return {}
    rows = await session.execute(
        select(Match.item_id, func.count())
        .where(Match.item_id.in_(item_ids), Match.superseded_at.is_(None))
        .group_by(Match.item_id)
    )
    return {item_id: int(count) for item_id, count in rows.all()}


def item_out(item: InventoryItem, matches: int) -> InventoryItemOut:
    return InventoryItemOut(
        id=item.id,
        name=item.name,
        description=item.description,
        brand=item.brand,
        model=item.model,
        upc=item.upc,
        upc_valid=gtin_key(item.upc).valid if item.upc else None,
        serial_masked=mask_serial(item.serial),
        has_serial=bool(item.serial),
        purchase_date=item.purchase_date,
        category=item.category,
        has_image=bool(item.image_ref),
        image_url=f"/api/v1/inventory/{item.id}/image" if item.image_ref else None,
        opt_in=item.opt_in,
        is_synthetic=item.is_synthetic,
        revision=item.revision,
        index_status=item.index_status,
        indexed_revision=item.indexed_revision,
        active_matches=matches,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def parse_json_form(raw: str | None, model: type[InventoryCreate] | type[InventoryPatch]) -> Any:
    if raw is None:
        raise ApiError(422, "validation_error", "Missing item field")
    try:
        return model.model_validate(orjson.loads(raw))
    except orjson.JSONDecodeError as error:
        raise ApiError(400, "bad_request", "item must be valid JSON") from error
    except ValidationError as error:
        raise ApiError(422, "validation_error", "Invalid item", {"issues": orjson.loads(error.json())}) from error


@router.get("/inventory", response_model=InventoryPage)
async def list_inventory(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> InventoryPage:
    statement = select(InventoryItem).where(InventoryItem.user_id == user.id, InventoryItem.deleted_at.is_(None))
    position = decode_cursor(cursor)
    if position:
        statement = statement.where(
            or_(
                InventoryItem.created_at < position[0],
                and_(InventoryItem.created_at == position[0], InventoryItem.id < position[1]),
            )
        )
    rows = (
        (
            await session.execute(
                statement.order_by(InventoryItem.created_at.desc(), InventoryItem.id.desc()).limit(limit + 1)
            )
        )
        .scalars()
        .all()
    )
    page = rows[:limit]
    counts = await active_match_counts(session, [item.id for item in page])
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return InventoryPage(items=[item_out(item, counts.get(item.id, 0)) for item in page], next_cursor=next_cursor)


@router.post("/inventory", status_code=201, response_model=InventoryItemOut, dependencies=[Depends(verify_origin)])
async def create_inventory(
    request: Request,
    item: str = Form(...),
    image: UploadFile | None = File(default=None),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> InventoryItemOut:
    container = container_of(request)
    payload: InventoryCreate = parse_json_form(item, InventoryCreate)
    prepared = await read_upload(image, container)
    created = await create_item(
        session,
        container.settings,
        user.id,
        ItemFields(**payload.model_dump()),
        prepared,
    )
    await session.commit()
    await session.refresh(created)
    return item_out(created, 0)


@router.get("/inventory/{item_id}", response_model=InventoryItemOut)
async def get_inventory(
    item_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(db_session)
) -> InventoryItemOut:
    try:
        item = await owned_item(session, user.id, item_id)
    except InventoryNotFound as error:
        raise ApiError(404, "not_found", "Item not found") from error
    counts = await active_match_counts(session, [item.id])
    return item_out(item, counts.get(item.id, 0))


@router.patch("/inventory/{item_id}", response_model=InventoryItemOut, dependencies=[Depends(verify_origin)])
async def patch_inventory(
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> InventoryItemOut:
    container = container_of(request)
    content_type = request.headers.get("content-type", "")
    image = None
    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw = form.get("item")
        payload: InventoryPatch = parse_json_form(raw if isinstance(raw, str) else None, InventoryPatch)
        upload = form.get("image")
        image = await read_upload(upload if isinstance(upload, UploadFile) else None, container)
    else:
        try:
            payload = InventoryPatch.model_validate(orjson.loads(await request.body()))
        except orjson.JSONDecodeError as error:
            raise ApiError(400, "bad_request", "Body must be valid JSON") from error
        except ValidationError as error:
            raise ApiError(422, "validation_error", "Invalid item", {"issues": orjson.loads(error.json())}) from error
    if_match = request.headers.get("if-match")
    expected = payload.expected_revision
    if expected is None and if_match:
        try:
            expected = int(if_match.strip('"W/'))
        except ValueError as error:
            raise ApiError(400, "bad_request", "If-Match must be a revision number") from error
    if expected is None:
        raise ApiError(422, "validation_error", "expected_revision or If-Match is required")
    changes = payload.model_dump(exclude_unset=True, exclude={"expected_revision"})
    try:
        item = await update_item(session, container.settings, user.id, item_id, changes, expected, image)
    except InventoryNotFound as error:
        raise ApiError(404, "not_found", "Item not found") from error
    except RevisionConflict as error:
        raise ApiError(409, "revision_conflict", str(error), {"current_revision": error.current}) from error
    await session.commit()
    await session.refresh(item)
    counts = await active_match_counts(session, [item.id])
    return item_out(item, counts.get(item.id, 0))


@router.delete("/inventory/{item_id}", status_code=204, dependencies=[Depends(verify_origin)])
async def delete_inventory(
    item_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(db_session)
) -> Response:
    try:
        await delete_item(session, user.id, item_id)
    except InventoryNotFound as error:
        raise ApiError(404, "not_found", "Item not found") from error
    await session.commit()
    return Response(status_code=204)


@router.get("/inventory/{item_id}/image")
async def inventory_image(
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> FileResponse:
    container = container_of(request)
    try:
        item = await owned_item(session, user.id, item_id)
    except InventoryNotFound as error:
        raise ApiError(404, "not_found", "Item not found") from error
    if not item.image_ref:
        raise ApiError(404, "not_found", "No image")
    path = (container.settings.upload_dir / item.image_ref).resolve()
    if not path.is_relative_to(container.settings.upload_dir.resolve()) or not path.is_file():
        raise ApiError(404, "not_found", "No image")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


@router.get("/inventory/{item_id}/matches", response_model=MatchPage)
async def item_matches(
    item_id: uuid.UUID,
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    include_superseded: bool = True,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> MatchPage:
    try:
        await owned_item(session, user.id, item_id)
    except InventoryNotFound as error:
        raise ApiError(404, "not_found", "Item not found") from error
    statement = (
        select(Match, Recall, RecallProduct)
        .join(Recall, Recall.id == Match.recall_id)
        .join(RecallProduct, RecallProduct.id == Match.product_id)
        .where(Match.item_id == item_id)
    )
    if not include_superseded:
        statement = statement.where(Match.superseded_at.is_(None))
    position = decode_cursor(cursor)
    if position:
        statement = statement.where(
            or_(Match.created_at < position[0], and_(Match.created_at == position[0], Match.id < position[1]))
        )
    rows = (await session.execute(statement.order_by(Match.created_at.desc(), Match.id.desc()).limit(limit + 1))).all()
    page = rows[:limit]
    items = [
        MatchOut(
            id=match.id,
            recall_id=recall.id,
            product_id=product.id,
            recall_title=recall.title,
            product_name=product.name,
            source_url=recall.source_url,
            recall_date=recall.recall_date,
            recall_revision=match.recall_revision,
            item_revision=match.item_revision,
            status=match.status,
            direction=match.direction,
            candidate_strength=match.candidate_strength,
            evidence=match.evidence_json,
            trace=match.retrieval_trace_json,
            superseded=match.superseded_at is not None,
            created_at=match.created_at,
        )
        for match, recall, product in page
    ]
    next_cursor = encode_cursor(page[-1][0].created_at, page[-1][0].id) if len(rows) > limit else None
    return MatchPage(items=items, next_cursor=next_cursor)


@router.get("/notifications", response_model=NotificationPage)
async def notifications(
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    unread: bool = False,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> NotificationPage:
    statement = (
        select(Notification, Match, Recall, RecallProduct, InventoryItem)
        .join(Match, Match.id == Notification.match_id)
        .join(Recall, Recall.id == Notification.recall_id)
        .join(RecallProduct, RecallProduct.id == Match.product_id)
        .join(InventoryItem, InventoryItem.id == Notification.item_id)
        .where(Notification.user_id == user.id, InventoryItem.deleted_at.is_(None))
    )
    if unread:
        statement = statement.where(Notification.read_at.is_(None))
    position = decode_cursor(cursor)
    if position:
        statement = statement.where(
            or_(
                Notification.created_at < position[0],
                and_(Notification.created_at == position[0], Notification.id < position[1]),
            )
        )
    rows = (
        await session.execute(
            statement.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit + 1)
        )
    ).all()
    page = rows[:limit]
    unread_count = (
        await session.execute(
            select(func.count()).where(
                Notification.user_id == user.id, Notification.read_at.is_(None), Notification.superseded_at.is_(None)
            )
        )
    ).scalar_one()
    items = [
        NotificationOut(
            id=note.id,
            status=note.status,
            read=note.read_at is not None,
            created_at=note.created_at,
            superseded=note.superseded_at is not None,
            item_id=item.id,
            item_name=item.name,
            item_is_synthetic=item.is_synthetic,
            recall_id=recall.id,
            recall_title=recall.title,
            recall_number=recall.recall_number,
            source_url=recall.source_url,
            recall_date=recall.recall_date,
            product_name=product.name,
            candidate_strength=match.candidate_strength,
            evidence=match.evidence_json,
        )
        for note, match, recall, product, item in page
    ]
    next_cursor = encode_cursor(page[-1][0].created_at, page[-1][0].id) if len(rows) > limit else None
    return NotificationPage(items=items, next_cursor=next_cursor, unread_count=int(unread_count))


@router.patch("/notifications/{notification_id}", dependencies=[Depends(verify_origin)])
async def patch_notification(
    notification_id: uuid.UUID,
    body: NotificationPatch,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(db_session),
) -> dict[str, Any]:
    result = await session.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.user_id == user.id)
        .values(read_at=datetime.now(UTC) if body.read else None)
        .returning(Notification.id)
    )
    if result.scalar_one_or_none() is None:
        raise ApiError(404, "not_found", "Notification not found")
    await session.commit()
    return {"id": notification_id, "read": body.read}
