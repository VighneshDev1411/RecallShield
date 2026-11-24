import base64
import uuid
from collections.abc import AsyncIterator
from datetime import datetime

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import ApiError
from app.api.security import SlidingWindowLimiter, resolve_session
from app.container import Container
from app.db.models import User

STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CLIENT_HEADER = "x-recallshield-client"


def container_of(request: Request) -> Container:
    return request.app.state.container


async def db_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with container_of(request).database.session() as session:
        yield session


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def current_user(request: Request, session: AsyncSession = Depends(db_session)) -> User:
    container = container_of(request)
    token = request.cookies.get(container.settings.session_cookie_name)
    if not token:
        raise ApiError(401, "unauthenticated", "Sign in required")
    user = await resolve_session(session, token)
    if user is None:
        raise ApiError(401, "unauthenticated", "Session expired or invalid")
    return user


def allowed_origins(container: Container) -> set[str]:
    return set(container.settings.frontend_origins)


def verify_origin(request: Request) -> None:
    if request.method not in STATE_CHANGING:
        return
    origin = request.headers.get("origin")
    container = container_of(request)
    if origin is not None:
        if origin.rstrip("/") not in allowed_origins(container):
            raise ApiError(403, "forbidden", "Cross-origin request rejected")
        return
    if request.headers.get(CLIENT_HEADER) != "1":
        raise ApiError(403, "forbidden", "Missing same-origin client header")


def limiter_dependency(limiter_name: str):
    async def check(request: Request) -> None:
        limiter: SlidingWindowLimiter = getattr(request.app.state, limiter_name)
        allowed, retry_after = limiter.allow(client_ip(request))
        if not allowed:
            raise ApiError(
                429,
                "rate_limited",
                "Too many requests; slow down",
                headers={"Retry-After": str(max(1, int(retry_after)))},
            )

    return check


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{row_id}".encode()).decode()


def decode_cursor(cursor: str | None) -> tuple[datetime, uuid.UUID] | None:
    if not cursor:
        return None
    try:
        created, row_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|", 1)
        return datetime.fromisoformat(created), uuid.UUID(row_id)
    except (ValueError, UnicodeDecodeError) as error:
        raise ApiError(422, "validation_error", "Invalid cursor") from error
