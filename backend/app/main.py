"""FastAPI application entrypoint for ResolveAI."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app.api.health import router as health_router
from app.api.v1.assistant import router as assistant_v1_router
from app.api.v1.tickets import router as tickets_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.services.embedding_service import get_embedding_provider
from app.services.llm_service import get_llm_provider

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Pre-warm embedding model on startup and clean up reusable clients on shutdown."""
    startup_start = time.perf_counter()
    application.state.embedding_prewarm_failed = False
    application.state.embedding_prewarm_ms = None

    if settings.prewarm_embeddings:
        try:
            init_ms = get_embedding_provider().warmup()
            application.state.embedding_prewarm_ms = init_ms
            logger.info(
                "Pre-warmed embedding model %s in %.2f ms",
                settings.embedding_model_name,
                init_ms,
            )
        except Exception as exc:
            application.state.embedding_prewarm_failed = True
            logger.error(
                "Embedding model pre-warming failed (%s)",
                type(exc).__name__,
            )

    total_startup_ms = round((time.perf_counter() - startup_start) * 1000.0, 2)
    application.state.startup_ms = total_startup_ms
    logger.info("Application startup lifecycle completed in %.2f ms", total_startup_ms)

    try:
        yield
    finally:
        get_llm_provider().close()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "ResolveAI — Autonomous IT Support Agent API. "
            "Day 1 local-development foundation (not for public deployment)."
        ),
        lifespan=lifespan,
    )

    @application.exception_handler(SQLAlchemyError)
    def sqlalchemy_exception_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.error(
            "Unhandled database error on %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal database error occurred."},
        )

    application.include_router(health_router)
    application.include_router(tickets_v1_router, prefix="/api/v1")
    application.include_router(assistant_v1_router, prefix="/api/v1")
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @application.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        """Serve the ResolveAI single-page helpdesk interface."""
        return FileResponse(STATIC_DIR / "index.html")

    logger.info(
        "Initialized %s v%s (environment=%s)",
        settings.app_name,
        settings.app_version,
        settings.environment,
    )
    return application


app = create_app()
