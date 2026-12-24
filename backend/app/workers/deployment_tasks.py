"""Celery task definitions for deployment orchestration and cleanup."""

from __future__ import annotations

import logging
from uuid import UUID

from app.core.config import get_settings
from app.infrastructure.database.session import get_session_factory
from app.modules.builds.archive import ArchiveLimits
from app.modules.deployments.cleanup import cleanup_retention_and_images
from app.modules.deployments.service import (
    TransientDeploymentError,
    execute_deployment,
)
from app.providers.build.docker import LocalDockerBuildProvider
from app.providers.routing.traefik import TraefikFileRoutingProvider
from app.providers.runtime.docker import LocalDockerProvider
from app.providers.storage.local import LocalStorageProvider
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="clouddeploy.deployments.run",
    acks_late=True,
    reject_on_worker_lost=True,
)
def run_deployment_task(self, deployment_id: str) -> dict[str, str]:
    """Execute a deployment (or rollback) job with health-gated routing."""
    settings = get_settings()
    storage = LocalStorageProvider(settings.storage_local_root)
    builder = LocalDockerBuildProvider()
    runtime = LocalDockerProvider()
    routing = TraefikFileRoutingProvider(
        settings.traefik_dynamic_dir,
        http_port=settings.traefik_http_port,
    )
    limits = ArchiveLimits(
        max_files=settings.build_max_files,
        max_extracted_bytes=settings.build_max_extracted_bytes,
        max_compression_ratio=settings.build_max_compression_ratio,
        max_depth=settings.build_max_archive_depth,
    )

    session = get_session_factory()()
    try:
        deployment = execute_deployment(
            session,
            UUID(deployment_id),
            storage=storage,
            builder=builder,
            runtime=runtime,
            routing=routing,
            base_domain=settings.routing_base_domain,
            traefik_http_port=settings.traefik_http_port,
            build_timeout_seconds=settings.build_timeout_seconds,
            max_log_bytes=settings.build_max_log_bytes,
            archive_limits=limits,
            health_check_attempts=settings.health_check_startup_attempts,
            health_check_interval_seconds=settings.health_check_startup_interval_seconds,
            health_check_timeout_seconds=settings.health_check_timeout_seconds,
            max_retries=settings.deployment_max_retries,
        )
        if deployment is None:
            return {"deployment_id": deployment_id, "status": "missing"}
        return {"deployment_id": str(deployment.id), "status": deployment.status}
    except TransientDeploymentError as error:
        countdown = settings.deployment_retry_base_seconds * (2 ** self.request.retries)
        logger.warning(
            "Retrying deployment task after transient error",
            extra={
                "deployment_id": deployment_id,
                "retry": self.request.retries + 1,
                "countdown": countdown,
            },
        )
        raise self.retry(
            exc=error,
            countdown=countdown,
            max_retries=settings.deployment_max_retries,
        ) from error
    finally:
        session.close()


@celery_app.task(name="clouddeploy.deployments.cleanup")
def cleanup_retention_task() -> dict[str, int]:
    """Run retention cleanup for old health/metric samples and unused images."""
    settings = get_settings()
    runtime = LocalDockerProvider()
    session = get_session_factory()()
    try:
        return cleanup_retention_and_images(
            session,
            runtime,
            retention_days=settings.retention_days,
            retain_recent_images=settings.image_retention_count,
            audit_retention_days=settings.audit_retention_days,
        )
    finally:
        session.close()
