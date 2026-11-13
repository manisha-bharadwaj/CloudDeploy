"""FastAPI application entry point."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.modules.auth.router import router as auth_router
from app.modules.environments.router import router as environments_router
from app.modules.projects.router import router as projects_router
from app.modules.users.router import router as users_router

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Build the API application from validated settings."""
    configure_logging()
    settings = get_settings()

    application = FastAPI(title=settings.app_name, version="0.1.0")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allow_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Accept", "Content-Type", "Authorization"],
    )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(users_router)
    application.include_router(projects_router)
    application.include_router(environments_router)

    logger.info("CloudDeploy API initialized", extra={"environment": settings.environment})
    return application


app = create_app()
