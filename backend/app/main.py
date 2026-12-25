"""FastAPI application entrypoint for ResolveAI."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.health import router as health_router
from app.api.v1.assistant import router as assistant_v1_router
from app.api.v1.tickets import router as tickets_v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "ResolveAI — Autonomous IT Support Agent API. "
            "Day 1 local-development foundation (not for public deployment)."
        ),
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

    logger.info(
        "Initialized %s v%s (environment=%s)",
        settings.app_name,
        settings.app_version,
        settings.environment,
    )
    return application


app = create_app()
