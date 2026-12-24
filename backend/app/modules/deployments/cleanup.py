"""Retention cleanup for old health checks, metric samples, and unused images."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.deployments import DeploymentState
from app.infrastructure.database.models import (
    AuditLog,
    Build,
    Deployment,
    HealthCheck,
    MetricSample,
    Project,
)
from app.providers.runtime.base import (
    ImageNotFoundError,
    ProviderRuntimeError,
    RuntimeProvider,
)

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_DAYS = 7
DEFAULT_RETAIN_RECENT_IMAGES = 5
DEFAULT_AUDIT_RETENTION_DAYS = 90


def cleanup_retention_and_images(
    db: Session,
    runtime: RuntimeProvider,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    retain_recent_images: int = DEFAULT_RETAIN_RECENT_IMAGES,
    audit_retention_days: int = DEFAULT_AUDIT_RETENTION_DAYS,
) -> dict[str, int]:
    """Delete expired health/metric/audit records and unreferenced old build images.

    Always protects:
    - Every image referenced by an active deployment (``is_active=True`` or ``RUNNING``).
    - Every image referenced by an in-flight deployment.
    - The ``retain_recent_images`` most recent successful deployments per project.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, retention_days))
    audit_cutoff = datetime.now(timezone.utc) - timedelta(
        days=max(1, audit_retention_days)
    )

    deleted_health = (
        db.execute(delete(HealthCheck).where(HealthCheck.checked_at < cutoff)).rowcount
        or 0
    )
    deleted_metrics = (
        db.execute(delete(MetricSample).where(MetricSample.collected_at < cutoff)).rowcount
        or 0
    )
    deleted_audit_logs = (
        db.execute(delete(AuditLog).where(AuditLog.created_at < audit_cutoff)).rowcount
        or 0
    )
    db.commit()

    protected_tags: set[str] = set()
    protected_statuses = (
        DeploymentState.RUNNING.value,
        DeploymentState.QUEUED.value,
        DeploymentState.VALIDATING.value,
        DeploymentState.BUILDING.value,
        DeploymentState.PUSHING_IMAGE.value,
        DeploymentState.DEPLOYING.value,
        DeploymentState.STARTING.value,
        DeploymentState.HEALTH_CHECKING.value,
        DeploymentState.ROLLING_BACK.value,
    )

    active_deployments = db.scalars(
        select(Deployment).where(
            (Deployment.is_active.is_(True))
            | (Deployment.status.in_(protected_statuses))
        )
    ).all()
    for dep in active_deployments:
        if dep.image_tag:
            protected_tags.add(dep.image_tag)

    project_ids = list(db.scalars(select(Project.id)).all())
    for project_id in project_ids:
        recent_deployments = db.scalars(
            select(Deployment)
            .where(
                Deployment.project_id == project_id,
                Deployment.status.in_(
                    (DeploymentState.RUNNING.value, DeploymentState.STOPPED.value)
                ),
                Deployment.image_tag.is_not(None),
            )
            .order_by(Deployment.version.desc(), Deployment.created_at.desc())
            .limit(max(0, retain_recent_images))
        ).all()
        for dep in recent_deployments:
            if dep.image_tag:
                protected_tags.add(dep.image_tag)

    # Also protect the most recent succeeded builds per project that haven't been deployed yet.
    candidate_images: set[str] = set()
    for project_id in project_ids:
        builds = list(
            db.scalars(
                select(Build)
                .where(
                    Build.project_id == project_id,
                    Build.status == "succeeded",
                    Build.image_tag.is_not(None),
                )
                .order_by(Build.created_at.desc(), Build.id.desc())
            ).all()
        )
        for index, build in enumerate(builds):
            if not build.image_tag:
                continue
            if index < max(0, retain_recent_images):
                protected_tags.add(build.image_tag)
            elif build.image_tag not in protected_tags:
                candidate_images.add(build.image_tag)

    removed_images = 0
    for image_tag in sorted(candidate_images):
        try:
            runtime.remove_image(image_tag, force=False)
            removed_images += 1
        except ImageNotFoundError:
            continue
        except ProviderRuntimeError as error:
            logger.warning(
                "Skipped removing image during retention cleanup",
                extra={"image_tag": image_tag, "error": str(error)},
            )

    logger.info(
        "Completed retention cleanup",
        extra={
            "deleted_health_checks": deleted_health,
            "deleted_metric_samples": deleted_metrics,
            "deleted_audit_logs": deleted_audit_logs,
            "removed_images": removed_images,
            "protected_images": len(protected_tags),
        },
    )
    return {
        "deleted_health_checks": int(deleted_health),
        "deleted_metric_samples": int(deleted_metrics),
        "deleted_audit_logs": int(deleted_audit_logs),
        "removed_images": removed_images,
        "protected_images": len(protected_tags),
    }
