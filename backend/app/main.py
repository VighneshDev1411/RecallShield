import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import error_response, install_error_handlers
from app.api.routes_account import router as account_router
from app.api.routes_public import router as public_router
from app.api.routes_search import router as search_router
from app.api.security import SlidingWindowLimiter
from app.config import Settings, get_settings
from app.container import Container, build_container
from app.embeddings.runtime import EncoderRuntime
from app.observability.logging import configure_logging
from app.observability.metrics import METRICS

logger = logging.getLogger("recallshield.api")
REQUEST_OVERHEAD_BYTES = 1024 * 1024


def create_app(
    settings: Settings | None = None, runtime: EncoderRuntime | None = None, load_encoders: bool = True
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container: Container = build_container(settings, runtime)
        app.state.container = container
        app.state.revision_mismatches = []
        try:
            if load_encoders:
                await container.runtime.load_all_async()
                logger.info("encoders_warm", extra={"timings_ms": await container.runtime.warm_up()})
            logger.info("encoders", extra={"status": container.runtime.status()})
            try:
                await container.collections.ensure_collections(container.runtime)
                app.state.revision_mismatches = await container.collections.revision_mismatches()
                if app.state.revision_mismatches:
                    logger.error("index_revision_mismatch", extra={"problems": app.state.revision_mismatches})
            except Exception as error:
                logger.error("collection_setup_failed", extra={"error": str(error)[:300]})
            yield
        finally:
            await container.close()

    app = FastAPI(
        title="RecallShield API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.app_env != "production" else None,
    )
    app.state.search_limiter = SlidingWindowLimiter(settings.rate_limit_search_per_minute)
    app.state.auth_limiter = SlidingWindowLimiter(settings.rate_limit_auth_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "If-Match", "X-RecallShield-Client"],
        expose_headers=["X-Trace-Id"],
    )

    @app.middleware("http")
    async def trace_and_guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        trace_id = uuid.uuid4().hex
        request.state.trace_id = trace_id
        started = time.perf_counter()
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes + REQUEST_OVERHEAD_BYTES:
            response: Response = error_response(request, 413, "payload_too_large", "Request body is too large")
        else:
            response = await call_next(request)
        duration = (time.perf_counter() - started) * 1000
        response.headers["X-Trace-Id"] = trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        METRICS.observe(f"http:{route_path}", duration)
        if response.status_code >= 500:
            METRICS.increment("http_5xx")
        logger.info(
            "request",
            extra={
                "trace_id": trace_id,
                "method": request.method,
                "route": route_path,
                "status": response.status_code,
                "duration_ms": round(duration, 2),
                **getattr(request.state, "log_extra", {}),
            },
        )
        return response

    install_error_handlers(app)
    app.include_router(public_router)
    app.include_router(search_router)
    app.include_router(account_router)
    return app
