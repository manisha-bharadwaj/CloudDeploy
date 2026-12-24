"""FastAPI application entry point."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import SecurityAndLimitsMiddleware
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.builds.router import router as builds_router
from app.modules.deployments.router import router as deployments_router
from app.modules.env_vars.router import router as env_vars_router
from app.modules.environments.router import router as environments_router
from app.modules.github.router import router as github_router
from app.modules.projects.router import router as projects_router
from app.modules.users.router import router as users_router

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Build the API application from validated settings."""
    configure_logging()
    settings = get_settings()

    application = FastAPI(title=settings.app_name, version="0.1.0")
    application.add_middleware(SecurityAndLimitsMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_allow_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Accept", "Content-Type", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(users_router)
    application.include_router(audit_router)
    application.include_router(projects_router)
    application.include_router(environments_router)
    application.include_router(env_vars_router)
    application.include_router(builds_router)
    application.include_router(deployments_router)
    application.include_router(github_router)

    logger.info("CloudDeploy API initialized", extra={"environment": settings.environment})
    return application


app = create_app()
