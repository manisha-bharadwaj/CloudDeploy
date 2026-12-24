"""Deployment orchestration, routing, rollback, logs, and monitoring service."""

from __future__ import annotations

import logging
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.deployments import (
    ACTIVE_IN_FLIGHT_STATES,
    TERMINAL_STATES,
    DeploymentState,
    parse_deployment_state,
    validate_transition,
)
from app.domain.exceptions import (
    DeploymentConflictError,
    DeploymentNotFoundError,
    InvalidSourceArchiveError,
    ProjectDeprecatedError,
    QuotaExceededError,
    SecretConfigurationError,
)
from app.modules.env_vars.service import (
    decrypt_environment_variables,
    get_environment_secret_values,
)
from app.infrastructure.database.models import (
    Build,
    Deployment,
    DeploymentEvent,
    Domain,
    Environment,
    HealthCheck,
    MetricSample,
    Project,
)
from app.modules.builds.archive import ArchiveLimits, extract_source_archive
from app.providers.build.base import (
    BuildExecutionError,
    BuildProvider,
    BuildSpec,
    BuildTimeoutError,
    BuildUnavailableError,
    BuildValidationError,
    redact_build_logs,
)
from app.providers.routing.base import (
    RouteSpec,
    RoutingError,
    RoutingProvider,
    build_application_url,
    generate_hostname,
)
from app.providers.runtime.base import (
    ContainerNotFoundError,
    ContainerSpec,
    HealthCheckResult,
    ImageNotFoundError,
    LogOptions,
    ProviderRuntimeError,
    RuntimeProvider,
    RuntimeUnavailableError,
)
from app.providers.storage.base import (
    StorageError,
    StorageNotFoundError,
    StorageProvider,
)

logger = logging.getLogger(__name__)

DEFAULT_DEPLOYMENT_LIST_LIMIT = 50
MAX_DEPLOYMENT_LIST_LIMIT = 100
DEFAULT_APP_NETWORK = "clouddeploy-apps"
_ERROR_SUMMARY_MAX_CHARS = 1000
_IN_FLIGHT_VALUES = tuple(state.value for state in ACTIVE_IN_FLIGHT_STATES)


class TransientDeploymentError(Exception):
    """Raised when a transient provider outage should be retried by the worker."""


def _safe_error_text(message: str, extra_secrets: tuple[str, ...] = ()) -> str:
    cleaned = redact_build_logs(message, extra_secrets=extra_secrets).strip()
    if len(cleaned) <= _ERROR_SUMMARY_MAX_CHARS:
        return cleaned
    return cleaned[: _ERROR_SUMMARY_MAX_CHARS - 3] + "..."


def route_key_for(project: Project, environment: Environment) -> str:
    """Return a stable, DNS/file-safe route key for a project environment."""
    return f"{project.slug[:48]}-{environment.name}-{environment.id.hex[:8]}"


def _find_route_key_for_deployment(
    db: Session, deployment: Deployment
) -> str | None:
    project = db.get(Project, deployment.project_id)
    environment = db.get(Environment, deployment.environment_id)
    if project is None or environment is None:
        return None
    meta = deployment.provider_metadata or {}
    if meta.get("route_key"):
        return str(meta["route_key"])
    return route_key_for(project, environment)


def record_event(
    db: Session,
    deployment: Deployment,
    *,
    event_type: str,
    message: str,
    from_status: str | None = None,
    to_status: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> DeploymentEvent:
    event = DeploymentEvent(
        deployment_id=deployment.id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        message=message[:500],
        event_metadata=metadata,
        correlation_id=deployment.correlation_id,
    )
    db.add(event)
    return event


def transition_deployment(
    db: Session,
    deployment: Deployment,
    target_state: DeploymentState,
    *,
    event_type: str,
    message: str,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> Deployment:
    """Validate and persist a deployment state transition with a timestamped event."""
    current = parse_deployment_state(deployment.status)
    validate_transition(current, target_state)

    now = datetime.now(timezone.utc)
    deployment.status = target_state.value
    if target_state == DeploymentState.VALIDATING and deployment.started_at is None:
        deployment.started_at = now
    if target_state in TERMINAL_STATES:
        deployment.completed_at = now

    db.add(deployment)
    record_event(
        db,
        deployment,
        event_type=event_type,
        from_status=current.value,
        to_status=target_state.value,
        message=message,
        metadata=metadata,
    )
    if commit:
        db.commit()
        db.refresh(deployment)
    return deployment


def _next_version(db: Session, project_id: UUID, environment_id: UUID) -> int:
    max_version = db.scalar(
        select(func.max(Deployment.version)).where(
            Deployment.project_id == project_id,
            Deployment.environment_id == environment_id,
        )
    )
    return int(max_version or 0) + 1


def _upsert_domain(
    db: Session,
    *,
    project_id: UUID,
    environment_id: UUID,
    hostname: str,
    url: str,
    active_deployment_id: UUID | None,
    routing_status: str,
) -> Domain:
    domain = db.scalar(
        select(Domain).where(
            Domain.project_id == project_id,
            Domain.environment_id == environment_id,
        )
    )
    if domain is None:
        domain = Domain(
            project_id=project_id,
            environment_id=environment_id,
            hostname=hostname,
            url=url,
            active_deployment_id=active_deployment_id,
            routing_status=routing_status,
        )
    else:
        domain.hostname = hostname
        domain.url = url
        domain.active_deployment_id = active_deployment_id
        domain.routing_status = routing_status
    db.add(domain)
    return domain


def create_deployment(
    db: Session,
    *,
    project: Project,
    environment: Environment,
    owner_id: UUID,
    build: Build,
    idempotency_key: str | None = None,
    max_active_deployments_per_user: int | None = None,
    max_in_flight_deployments_per_user: int | None = None,
) -> tuple[Deployment, bool]:
    """Create a queued deployment record with idempotency, deprecation, and quota checks."""
    if idempotency_key:
        existing = db.scalar(
            select(Deployment).where(
                Deployment.project_id == project.id,
                Deployment.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing, False

    if project.status == "deprecated":
        raise ProjectDeprecatedError(
            "Cannot create deployments for a deprecated project."
        )

    if project.runtime_provider != "docker":
        raise DeploymentConflictError(
            f"Runtime provider '{project.runtime_provider}' is not supported yet."
        )

    in_flight = db.scalar(
        select(Deployment).where(
            Deployment.project_id == project.id,
            Deployment.environment_id == environment.id,
            Deployment.status.in_(_IN_FLIGHT_VALUES),
        )
    )
    if in_flight is not None:
        raise DeploymentConflictError(
            "Another deployment is already in progress for this project and environment."
        )

    if max_in_flight_deployments_per_user is not None:
        user_in_flight = db.scalar(
            select(func.count(Deployment.id)).where(
                Deployment.owner_id == owner_id,
                Deployment.status.in_(_IN_FLIGHT_VALUES),
            )
        ) or 0
        if user_in_flight >= max_in_flight_deployments_per_user:
            raise QuotaExceededError(
                f"Concurrent deployment quota reached (limit: {max_in_flight_deployments_per_user})."
            )

    if max_active_deployments_per_user is not None:
        replacing_active = db.scalar(
            select(Deployment.id).where(
                Deployment.project_id == project.id,
                Deployment.environment_id == environment.id,
                Deployment.is_active.is_(True),
            )
        )
        if replacing_active is None:
            user_active = db.scalar(
                select(func.count(Deployment.id)).where(
                    Deployment.owner_id == owner_id,
                    Deployment.is_active.is_(True),
                )
            ) or 0
            if user_active >= max_active_deployments_per_user:
                raise QuotaExceededError(
                    f"Active deployment quota reached (limit: {max_active_deployments_per_user})."
                )

    next_version = _next_version(db, project.id, environment.id)
    deployment = Deployment(
        project_id=project.id,
        environment_id=environment.id,
        build_id=build.id,
        owner_id=owner_id,
        version=next_version,
        status=DeploymentState.QUEUED.value,
        runtime_provider=project.runtime_provider,
        image_tag=build.image_tag,
        image_digest=build.image_digest,
        idempotency_key=idempotency_key,
        correlation_id=f"dep_{uuid.uuid4().hex}",
    )
    db.add(deployment)
    try:
        db.flush()
        record_event(
            db,
            deployment,
            event_type="DEPLOYMENT_REQUESTED",
            from_status=None,
            to_status=DeploymentState.QUEUED.value,
            message=f"Deployment v{next_version} queued for environment '{environment.name}'.",
            metadata={"version": next_version, "build_id": str(build.id)},
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if idempotency_key:
            existing = db.scalar(
                select(Deployment).where(
                    Deployment.project_id == project.id,
                    Deployment.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing, False
        raise DeploymentConflictError(
            "A deployment conflict occurred while creating the deployment."
        ) from error

    db.refresh(deployment)
    return deployment, True


def create_rollback_deployment(
    db: Session,
    *,
    target_deployment: Deployment,
    project: Project,
    environment: Environment,
    owner_id: UUID,
    runtime: RuntimeProvider,
    idempotency_key: str | None = None,
    max_in_flight_deployments_per_user: int | None = None,
) -> tuple[Deployment, bool]:
    """Queue a rollback deployment reusing a previously successful image.

    Verifies that the target image still exists on the runtime host without
    rebuilding source or modifying the currently active deployment.
    """
    if idempotency_key:
        existing = db.scalar(
            select(Deployment).where(
                Deployment.project_id == project.id,
                Deployment.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing, False

    if project.status == "deprecated":
        raise ProjectDeprecatedError(
            "Cannot roll back deployments for a deprecated project."
        )

    if max_in_flight_deployments_per_user is not None:
        user_in_flight = db.scalar(
            select(func.count(Deployment.id)).where(
                Deployment.owner_id == owner_id,
                Deployment.status.in_(_IN_FLIGHT_VALUES),
            )
        ) or 0
        if user_in_flight >= max_in_flight_deployments_per_user:
            raise QuotaExceededError(
                f"Concurrent deployment quota reached (limit: {max_in_flight_deployments_per_user})."
            )

    if target_deployment.is_active and target_deployment.status == DeploymentState.RUNNING.value:
        raise DeploymentConflictError(
            "Target deployment is already the active running deployment."
        )

    if target_deployment.status not in (
        DeploymentState.RUNNING.value,
        DeploymentState.STOPPED.value,
    ):
        raise DeploymentConflictError(
            f"Cannot roll back to deployment in status '{target_deployment.status}'."
        )

    if not target_deployment.image_tag:
        raise DeploymentConflictError(
            "Target deployment has no retained image tag to roll back to."
        )

    # Confirm the target image is still present on the Docker host.
    try:
        image_info = runtime.inspect_image(target_deployment.image_tag)
    except ImageNotFoundError as error:
        raise DeploymentConflictError(
            f"Retained image '{target_deployment.image_tag}' is no longer available on the runtime host."
        ) from error
    except ProviderRuntimeError as error:
        raise DeploymentConflictError(
            f"Unable to verify retained image '{target_deployment.image_tag}': {error}"
        ) from error

    in_flight = db.scalar(
        select(Deployment).where(
            Deployment.project_id == project.id,
            Deployment.environment_id == environment.id,
            Deployment.status.in_(_IN_FLIGHT_VALUES),
        )
    )
    if in_flight is not None:
        raise DeploymentConflictError(
            "Another deployment is already in progress for this project and environment."
        )

    next_version = _next_version(db, project.id, environment.id)
    digest = (
        target_deployment.image_digest
        or (image_info.repo_digests[0] if image_info.repo_digests else image_info.image_id)
    )
    deployment = Deployment(
        project_id=project.id,
        environment_id=environment.id,
        build_id=target_deployment.build_id,
        owner_id=owner_id,
        version=next_version,
        status=DeploymentState.QUEUED.value,
        runtime_provider=project.runtime_provider,
        image_tag=target_deployment.image_tag,
        image_digest=digest,
        idempotency_key=idempotency_key,
        correlation_id=f"rb_{uuid.uuid4().hex}",
        rollback_from_deployment_id=target_deployment.id,
    )
    db.add(deployment)
    try:
        db.flush()
        record_event(
            db,
            deployment,
            event_type="ROLLBACK_REQUESTED",
            from_status=None,
            to_status=DeploymentState.QUEUED.value,
            message=f"Rollback v{next_version} requested from deployment v{target_deployment.version}.",
            metadata={
                "version": next_version,
                "rollback_from_deployment_id": str(target_deployment.id),
                "rollback_from_version": target_deployment.version,
                "image_tag": target_deployment.image_tag,
            },
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if idempotency_key:
            existing = db.scalar(
                select(Deployment).where(
                    Deployment.project_id == project.id,
                    Deployment.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing, False
        raise DeploymentConflictError(
            "A deployment conflict occurred while scheduling rollback."
        ) from error

    db.refresh(deployment)
    return deployment, True


def attach_task_id(db: Session, deployment: Deployment, task_id: str) -> Deployment:
    deployment.task_id = task_id
    db.add(deployment)
    db.commit()
    db.refresh(deployment)
    return deployment


def list_project_deployments(
    db: Session,
    project_id: UUID,
    owner_id: UUID,
    *,
    environment_id: UUID | None = None,
    limit: int = DEFAULT_DEPLOYMENT_LIST_LIMIT,
    offset: int = 0,
) -> list[Deployment]:
    bounded_limit = max(1, min(limit, MAX_DEPLOYMENT_LIST_LIMIT))
    bounded_offset = max(0, offset)
    statement = select(Deployment).where(
        Deployment.project_id == project_id,
        Deployment.owner_id == owner_id,
    )
    if environment_id is not None:
        statement = statement.where(Deployment.environment_id == environment_id)
    return list(
        db.scalars(
            statement.order_by(Deployment.created_at.desc(), Deployment.id.desc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
    )


def get_deployment(db: Session, deployment_id: UUID, owner_id: UUID) -> Deployment:
    deployment = db.scalar(
        select(Deployment)
        .join(Project, Project.id == Deployment.project_id)
        .where(
            Deployment.id == deployment_id,
            Deployment.owner_id == owner_id,
            Project.owner_id == owner_id,
        )
    )
    if deployment is None:
        raise DeploymentNotFoundError("Deployment not found")
    return deployment


def list_deployment_events(
    db: Session,
    deployment_id: UUID,
    *,
    limit: int = 200,
    offset: int = 0,
) -> list[DeploymentEvent]:
    bounded_limit = max(1, min(limit, 500))
    bounded_offset = max(0, offset)
    return list(
        db.scalars(
            select(DeploymentEvent)
            .where(DeploymentEvent.deployment_id == deployment_id)
            .order_by(DeploymentEvent.created_at.asc(), DeploymentEvent.id.asc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
    )


def list_project_routes(
    db: Session, project_id: UUID, owner_id: UUID
) -> list[Domain]:
    return list(
        db.scalars(
            select(Domain)
            .join(Project, Project.id == Domain.project_id)
            .where(Domain.project_id == project_id, Project.owner_id == owner_id)
            .order_by(Domain.created_at.asc(), Domain.id.asc())
        ).all()
    )


def request_cancellation(db: Session, deployment: Deployment) -> Deployment:
    current = parse_deployment_state(deployment.status)
    if current in TERMINAL_STATES or current == DeploymentState.RUNNING:
        raise DeploymentConflictError(
            f"Cannot cancel deployment in state '{current.value}'."
        )
    if current == DeploymentState.CANCEL_REQUESTED:
        return deployment

    deployment.cancel_requested = True
    if current == DeploymentState.QUEUED:
        return transition_deployment(
            db,
            deployment,
            DeploymentState.CANCELLED,
            event_type="DEPLOYMENT_CANCELLED",
            message="Deployment cancelled before execution started.",
        )

    return transition_deployment(
        db,
        deployment,
        DeploymentState.CANCEL_REQUESTED,
        event_type="DEPLOYMENT_CANCEL_REQUESTED",
        message="Cancellation requested by user.",
    )


def _check_cancelled(db: Session, deployment: Deployment) -> bool:
    db.refresh(deployment)
    if deployment.cancel_requested:
        current = parse_deployment_state(deployment.status)
        if current != DeploymentState.CANCELLED:
            transition_deployment(
                db,
                deployment,
                DeploymentState.CANCELLED,
                event_type="DEPLOYMENT_CANCELLED",
                message="Deployment cancelled at safe checkpoint.",
            )
        return True
    return False


def _fail_deployment(
    db: Session,
    deployment: Deployment,
    message: str,
    *,
    event_type: str = "DEPLOYMENT_FAILED",
    metadata: dict[str, Any] | None = None,
    extra_secrets: tuple[str, ...] = (),
) -> Deployment:
    safe_msg = _safe_error_text(message, extra_secrets=extra_secrets)
    deployment.error_summary = safe_msg
    return transition_deployment(
        db,
        deployment,
        DeploymentState.FAILED,
        event_type=event_type,
        message=safe_msg[:500],
        metadata=metadata,
    )


def _record_transient_retry(
    db: Session,
    deployment: Deployment,
    error_message: str,
    max_retries: int,
) -> bool:
    safe_msg = _safe_error_text(error_message)
    if deployment.retry_count >= max_retries:
        return False
    deployment.retry_count += 1
    db.add(deployment)
    record_event(
        db,
        deployment,
        event_type="DEPLOYMENT_RETRY_SCHEDULED",
        from_status=deployment.status,
        to_status=deployment.status,
        message=f"Transient error (retry {deployment.retry_count}/{max_retries}): {safe_msg[:300]}",
        metadata={"retry_count": deployment.retry_count, "max_retries": max_retries},
    )
    db.commit()
    db.refresh(deployment)
    return True


def _persist_health_check(
    db: Session, deployment_id: UUID, result: HealthCheckResult
) -> HealthCheck:
    record = HealthCheck(
        deployment_id=deployment_id,
        status="healthy" if result.healthy else "unhealthy",
        http_status_code=result.status_code,
        response_time_ms=result.latency_ms,
        detail=_safe_error_text(result.detail)[:500],
        checked_at=result.checked_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def _persist_metrics_best_effort(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
    restart_count: int = 0,
) -> MetricSample | None:
    container_id = (deployment.provider_metadata or {}).get("container_id")
    if not container_id:
        return None
    try:
        snapshot = runtime.get_container_stats(str(container_id))
    except ProviderRuntimeError:
        return None

    sample = MetricSample(
        deployment_id=deployment.id,
        cpu_percent=snapshot.cpu_percent,
        memory_usage_bytes=snapshot.memory_usage_bytes,
        memory_limit_bytes=snapshot.memory_limit_bytes,
        memory_percent=snapshot.memory_percent,
        pids=snapshot.pids,
        restart_count=restart_count,
        collected_at=snapshot.collected_at,
    )
    db.add(sample)
    db.commit()
    db.refresh(sample)
    return sample


def _wait_for_health(
    runtime: RuntimeProvider,
    container_id: str,
    port: int,
    path: str,
    *,
    attempts: int,
    interval_seconds: float,
    timeout_seconds: int,
) -> HealthCheckResult:
    last_result: HealthCheckResult | None = None
    max_attempts = max(1, attempts)
    for attempt in range(max_attempts):
        result = runtime.check_http_health(
            container_id, port, path, timeout_seconds=timeout_seconds
        )
        last_result = result
        if result.healthy:
            return result
        if attempt + 1 < max_attempts and interval_seconds > 0:
            time.sleep(interval_seconds)
    assert last_result is not None
    return last_result


def _build_from_source(
    db: Session,
    deployment: Deployment,
    project: Project,
    build: Build,
    storage: StorageProvider,
    builder: BuildProvider,
    *,
    build_timeout_seconds: int,
    max_log_bytes: int,
    archive_limits: ArchiveLimits,
) -> None:
    transition_deployment(
        db,
        deployment,
        DeploymentState.BUILDING,
        event_type="BUILD_STARTED",
        message=f"Building image '{build.image_tag or project.slug}'.",
        metadata={"build_id": str(build.id)},
    )
    build.status = "building"
    db.add(build)
    db.commit()

    with tempfile.TemporaryDirectory(prefix="clouddeploy-dep-src-") as tmp_dir:
        archive_path = Path(tmp_dir) / "source.zip"
        storage.get_object(build.source_storage_key, archive_path)
        with extract_source_archive(
            archive_path,
            dockerfile_path=build.dockerfile_path,
            limits=archive_limits,
        ) as extracted:
            image_tag = (
                build.image_tag
                or f"clouddeploy/{project.slug}:build-{build.id.hex[:12]}"
            )
            spec = BuildSpec(
                context_dir=extracted.context_dir,
                dockerfile_rel_path=extracted.dockerfile_rel_path,
                image_tag=image_tag,
                timeout_seconds=build_timeout_seconds,
                max_log_bytes=max_log_bytes,
                labels={
                    "clouddeploy.project_id": str(project.id),
                    "clouddeploy.build_id": str(build.id),
                    "clouddeploy.deployment_id": str(deployment.id),
                },
            )
            result = builder.build_image(spec)

    build.status = "succeeded"
    build.image_tag = result.image_tag
    build.image_id = result.image_id
    build.image_digest = result.image_digest
    build.duration_ms = result.duration_ms
    build.log_output = result.logs
    build.log_truncated = result.log_truncated
    build.error_summary = None
    build.completed_at = datetime.now(timezone.utc)

    deployment.image_tag = result.image_tag
    deployment.image_digest = result.image_digest
    db.add(build)
    db.add(deployment)
    record_event(
        db,
        deployment,
        event_type="BUILD_COMPLETED",
        from_status=DeploymentState.BUILDING.value,
        to_status=DeploymentState.BUILDING.value,
        message=f"Image built: {result.image_tag}.",
        metadata={"image_tag": result.image_tag, "duration_ms": result.duration_ms},
    )
    db.commit()
    db.refresh(deployment)


def _replace_previous_active(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
) -> None:
    """Stop and deactivate prior active deployments after new route is active."""
    previous = list(
        db.scalars(
            select(Deployment).where(
                Deployment.project_id == deployment.project_id,
                Deployment.environment_id == deployment.environment_id,
                Deployment.id != deployment.id,
                Deployment.is_active.is_(True),
            )
        ).all()
    )
    for old in previous:
        old_meta = dict(old.provider_metadata or {})
        old_container_id = old_meta.get("container_id")
        if old_container_id:
            try:
                runtime.stop_container(str(old_container_id))
            except (ContainerNotFoundError, ProviderRuntimeError) as error:
                logger.warning(
                    "Could not stop replaced container",
                    extra={
                        "deployment_id": str(old.id),
                        "error": str(error),
                    },
                )
        old.is_active = False
        old.routing_status = "inactive"
        old_state = parse_deployment_state(old.status)
        if old_state == DeploymentState.RUNNING:
            old.status = DeploymentState.STOPPED.value
            old.completed_at = datetime.now(timezone.utc)
            record_event(
                db,
                old,
                event_type="DEPLOYMENT_REPLACED",
                from_status=DeploymentState.RUNNING.value,
                to_status=DeploymentState.STOPPED.value,
                message=f"Replaced by deployment v{deployment.version}.",
                metadata={"replaced_by": str(deployment.id)},
            )
        db.add(old)
    if previous:
        db.commit()


def execute_deployment(
    db: Session,
    deployment_id: UUID,
    *,
    storage: StorageProvider,
    builder: BuildProvider,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
    base_domain: str = "apps.localhost",
    traefik_http_port: int = 8081,
    build_timeout_seconds: int = 600,
    max_log_bytes: int = 512 * 1024,
    archive_limits: ArchiveLimits | None = None,
    health_check_attempts: int = 10,
    health_check_interval_seconds: float = 1.0,
    health_check_timeout_seconds: int = 5,
    max_retries: int = 2,
) -> Deployment | None:
    """Execute one deployment asynchronously with health-gated route activation."""
    deployment = db.scalar(
        select(Deployment).where(Deployment.id == deployment_id).with_for_update()
    )
    if deployment is None:
        logger.warning(
            "Deployment task received for missing deployment",
            extra={"deployment_id": str(deployment_id)},
        )
        return None

    current = parse_deployment_state(deployment.status)
    if current in TERMINAL_STATES or current == DeploymentState.RUNNING:
        return deployment

    if deployment.cancel_requested:
        return transition_deployment(
            db,
            deployment,
            DeploymentState.CANCELLED,
            event_type="DEPLOYMENT_CANCELLED",
            message="Deployment cancelled before execution.",
        )

    is_rollback = deployment.rollback_from_deployment_id is not None

    if current == DeploymentState.QUEUED:
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.VALIDATING,
            event_type="VALIDATION_STARTED",
            message=(
                "Validating rollback target image."
                if is_rollback
                else "Validating project, environment, and build source."
            ),
        )

    project = db.get(Project, deployment.project_id)
    environment = db.get(Environment, deployment.environment_id)
    build = db.get(Build, deployment.build_id) if deployment.build_id else None

    if project is None or environment is None:
        return _fail_deployment(
            db, deployment, "Project or environment record no longer exists."
        )
    if not is_rollback and build is None:
        return _fail_deployment(db, deployment, "Build record no longer exists.")

    if _check_cancelled(db, deployment):
        return deployment

    # Step A: Build image only when not rolling back and build hasn't succeeded yet.
    if not is_rollback and build is not None and build.status != "succeeded":
        try:
            _build_from_source(
                db,
                deployment,
                project,
                build,
                storage,
                builder,
                build_timeout_seconds=build_timeout_seconds,
                max_log_bytes=max_log_bytes,
                archive_limits=archive_limits or ArchiveLimits(),
            )
        except BuildUnavailableError as error:
            if _record_transient_retry(db, deployment, str(error), max_retries):
                raise TransientDeploymentError(str(error)) from error
            build.status = "failed"
            build.error_summary = _safe_error_text(str(error))
            db.add(build)
            db.commit()
            return _fail_deployment(db, deployment, str(error))
        except (BuildTimeoutError, BuildExecutionError, BuildValidationError) as error:
            build.status = (
                "timed_out" if isinstance(error, BuildTimeoutError) else "failed"
            )
            build.duration_ms = getattr(error, "duration_ms", None)
            build.log_output = getattr(error, "logs", "") or None
            build.log_truncated = bool(getattr(error, "log_truncated", False))
            build.error_summary = _safe_error_text(str(error))
            build.completed_at = datetime.now(timezone.utc)
            db.add(build)
            db.commit()
            return _fail_deployment(db, deployment, str(error))
        except (InvalidSourceArchiveError, StorageError) as error:
            build.status = "failed"
            build.error_summary = _safe_error_text(str(error))
            build.completed_at = datetime.now(timezone.utc)
            db.add(build)
            db.commit()
            return _fail_deployment(db, deployment, str(error))

    if _check_cancelled(db, deployment):
        return deployment

    if not deployment.image_tag and build is not None:
        deployment.image_tag = build.image_tag
    if not deployment.image_digest and build is not None:
        deployment.image_digest = build.image_digest
    if not deployment.image_tag:
        return _fail_deployment(db, deployment, "Deployment has no image tag to run.")

    # Step B: Create restricted container on clouddeploy-apps bridge network.
    current = parse_deployment_state(deployment.status)
    if current in (DeploymentState.VALIDATING, DeploymentState.BUILDING):
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.DEPLOYING,
            event_type="RUNTIME_DEPLOY_STARTED",
            message=f"Creating container for image '{deployment.image_tag}'.",
        )

    metadata = dict(deployment.provider_metadata or {})
    container_id = metadata.get("container_id")
    container_name = (
        metadata.get("container_name")
        or f"cd-{project.slug[:24]}-v{deployment.version}-{deployment.id.hex[:8]}"
    )

    secret_values: tuple[str, ...] = ()
    try:
        if not container_id:
            env_vars, secret_values = decrypt_environment_variables(db, environment.id)
            container_env = dict(env_vars)
            container_env.setdefault("PORT", str(project.application_port))
            network_id = runtime.ensure_network(DEFAULT_APP_NETWORK)
            runtime.inspect_image(deployment.image_tag)
            spec = ContainerSpec(
                name=container_name,
                image=deployment.image_tag,
                container_port=project.application_port,
                env_vars=container_env,
                network_name=DEFAULT_APP_NETWORK,
                labels={
                    "clouddeploy.project_id": str(project.id),
                    "clouddeploy.environment_id": str(environment.id),
                    "clouddeploy.deployment_id": str(deployment.id),
                    "clouddeploy.version": str(deployment.version),
                },
            )
            container_id = runtime.create_container(spec)
            metadata.update(
                {
                    "container_id": container_id,
                    "container_name": container_name,
                    "network": DEFAULT_APP_NETWORK,
                    "network_id": network_id,
                }
            )
            deployment.provider_metadata = metadata
            record_event(
                db,
                deployment,
                event_type="RUNTIME_RESOURCE_CREATED",
                from_status=deployment.status,
                to_status=deployment.status,
                message=f"Container '{container_name}' created.",
                metadata={
                    "container_id": container_id[:12],
                    "network": DEFAULT_APP_NETWORK,
                    "env_var_count": len(container_env),
                },
            )
            db.add(deployment)
            db.commit()
            db.refresh(deployment)
    except SecretConfigurationError:
        return _fail_deployment(
            db,
            deployment,
            "Failed to decrypt environment variable configuration.",
        )
    except RuntimeUnavailableError as error:
        if _record_transient_retry(db, deployment, str(error), max_retries):
            raise TransientDeploymentError(str(error)) from error
        return _fail_deployment(db, deployment, str(error), extra_secrets=secret_values)
    except (ImageNotFoundError, ProviderRuntimeError) as error:
        return _fail_deployment(db, deployment, str(error), extra_secrets=secret_values)

    if _check_cancelled(db, deployment):
        try:
            runtime.remove_container(str(container_id), force=True)
        except Exception:
            pass
        return deployment

    # Step C: Start container and inspect runtime state.
    current = parse_deployment_state(deployment.status)
    if current == DeploymentState.DEPLOYING:
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.STARTING,
            event_type="CONTAINER_STARTING",
            message=f"Starting container '{container_name}'.",
        )

    try:
        runtime.start_container(str(container_id))
        status = runtime.inspect_container(str(container_id))
    except RuntimeUnavailableError as error:
        if _record_transient_retry(db, deployment, str(error), max_retries):
            raise TransientDeploymentError(str(error)) from error
        return _fail_deployment(db, deployment, str(error))
    except ProviderRuntimeError as error:
        try:
            runtime.remove_container(str(container_id), force=True)
        except Exception:
            pass
        return _fail_deployment(db, deployment, str(error))

    if not status.running:
        try:
            runtime.remove_container(str(container_id), force=True)
        except Exception:
            pass
        return _fail_deployment(
            db,
            deployment,
            f"Container exited immediately after start (state={status.state}, exit_code={status.exit_code}).",
        )

    # Step D: Run HTTP health check BEFORE activating or switching traffic.
    current = parse_deployment_state(deployment.status)
    if current == DeploymentState.STARTING:
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.HEALTH_CHECKING,
            event_type="HEALTH_CHECK_STARTED",
            message=f"Checking HTTP health at port {project.application_port}{project.health_check_path}.",
        )

    health_result = _wait_for_health(
        runtime,
        str(container_id),
        project.application_port,
        project.health_check_path,
        attempts=health_check_attempts,
        interval_seconds=health_check_interval_seconds,
        timeout_seconds=health_check_timeout_seconds,
    )
    _persist_health_check(db, deployment.id, health_result)

    if not health_result.healthy:
        try:
            runtime.remove_container(str(container_id), force=True)
        except Exception:
            pass
        deployment.routing_status = "inactive"
        return _fail_deployment(
            db,
            deployment,
            f"Health check failed: {health_result.detail}",
            event_type="HEALTH_CHECK_FAILED",
            metadata={
                "status_code": health_result.status_code,
                "path": project.health_check_path,
            },
        )

    record_event(
        db,
        deployment,
        event_type="HEALTH_CHECK_PASSED",
        from_status=deployment.status,
        to_status=deployment.status,
        message=f"Health check passed ({health_result.detail}).",
        metadata={
            "status_code": health_result.status_code,
            "latency_ms": health_result.latency_ms,
        },
    )

    if _check_cancelled(db, deployment):
        try:
            runtime.remove_container(str(container_id), force=True)
        except Exception:
            pass
        return deployment

    # Step E: Activate Traefik route only after health check passes.
    hostname = generate_hostname(
        project.slug,
        environment.name,
        base_domain,
        collision_seed=f"{project.id}:{environment.id}",
    )
    url = build_application_url(hostname, traefik_http_port)
    route_key = route_key_for(project, environment)

    if routing is not None:
        try:
            route_status = routing.activate_route(
                RouteSpec(
                    route_key=route_key,
                    hostname=hostname,
                    target_host=container_name,
                    target_port=project.application_port,
                )
            )
            url = route_status.url
        except RoutingError as error:
            try:
                runtime.remove_container(str(container_id), force=True)
            except Exception:
                pass
            deployment.routing_status = "failed"
            return _fail_deployment(
                db,
                deployment,
                f"Failed to activate route '{hostname}': {error}",
                event_type="ROUTE_ACTIVATION_FAILED",
            )

    metadata["container_state"] = status.state
    metadata["restart_count"] = status.restart_count
    metadata["route_key"] = route_key
    deployment.provider_metadata = metadata
    deployment.hostname = hostname
    deployment.url = url
    deployment.routing_status = "active" if routing is not None else "inactive"
    deployment.is_active = True

    _upsert_domain(
        db,
        project_id=project.id,
        environment_id=environment.id,
        hostname=hostname,
        url=url,
        active_deployment_id=deployment.id,
        routing_status=deployment.routing_status,
    )
    record_event(
        db,
        deployment,
        event_type="ROUTE_ACTIVATED",
        from_status=deployment.status,
        to_status=deployment.status,
        message=f"Route activated at {url}.",
        metadata={"hostname": hostname, "url": url, "route_key": route_key},
    )
    deployment = transition_deployment(
        db,
        deployment,
        DeploymentState.RUNNING,
        event_type="ROLLBACK_COMPLETED" if is_rollback else "DEPLOYMENT_RUNNING",
        message=(
            f"Rollback v{deployment.version} is healthy and active at {url}."
            if is_rollback
            else f"Deployment v{deployment.version} is healthy and active at {url}."
        ),
        metadata={"container_id": str(container_id)[:12], "hostname": hostname},
    )

    _replace_previous_active(db, deployment, runtime)
    _persist_metrics_best_effort(
        db, deployment, runtime, restart_count=status.restart_count
    )
    return deployment


def stop_deployment(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
) -> Deployment:
    """Stop a running deployment and deactivate its route if active."""
    current = parse_deployment_state(deployment.status)
    if current != DeploymentState.RUNNING:
        raise DeploymentConflictError(
            f"Only RUNNING deployments can be stopped (current: {current.value})."
        )

    deployment = transition_deployment(
        db,
        deployment,
        DeploymentState.STOPPING,
        event_type="DEPLOYMENT_STOPPING",
        message=f"Stopping deployment v{deployment.version}.",
    )

    was_active = deployment.is_active
    route_key = _find_route_key_for_deployment(db, deployment)
    if was_active and routing is not None and route_key:
        try:
            routing.deactivate_route(route_key)
        except RoutingError as error:
            logger.warning(
                "Failed to deactivate route during stop",
                extra={"deployment_id": str(deployment.id), "error": str(error)},
            )
        record_event(
            db,
            deployment,
            event_type="ROUTE_REMOVED",
            from_status=deployment.status,
            to_status=deployment.status,
            message=f"Route '{deployment.hostname or route_key}' deactivated.",
        )

    if was_active:
        domain = db.scalar(
            select(Domain).where(
                Domain.project_id == deployment.project_id,
                Domain.environment_id == deployment.environment_id,
                Domain.active_deployment_id == deployment.id,
            )
        )
        if domain is not None:
            domain.active_deployment_id = None
            domain.routing_status = "removed"
            db.add(domain)

    container_id = (deployment.provider_metadata or {}).get("container_id")
    if container_id:
        try:
            runtime.stop_container(str(container_id))
        except ContainerNotFoundError:
            pass
        except ProviderRuntimeError as error:
            return _fail_deployment(
                db, deployment, f"Failed to stop container: {error}"
            )

    deployment.is_active = False
    deployment.routing_status = "removed" if was_active else "inactive"
    return transition_deployment(
        db,
        deployment,
        DeploymentState.STOPPED,
        event_type="DEPLOYMENT_STOPPED",
        message=f"Deployment v{deployment.version} stopped.",
    )


def restart_deployment(
    db: Session,
    deployment: Deployment,
    project: Project,
    environment: Environment,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
    *,
    base_domain: str = "apps.localhost",
    traefik_http_port: int = 8081,
    health_check_attempts: int = 5,
    health_check_interval_seconds: float = 1.0,
    health_check_timeout_seconds: int = 5,
) -> Deployment:
    """Restart a RUNNING or STOPPED deployment container and verify health."""
    if project.status == "deprecated":
        raise ProjectDeprecatedError(
            "Cannot restart deployments for a deprecated project."
        )
    current = parse_deployment_state(deployment.status)
    if current not in (DeploymentState.RUNNING, DeploymentState.STOPPED):
        raise DeploymentConflictError(
            f"Cannot restart deployment in state '{current.value}'."
        )

    metadata = dict(deployment.provider_metadata or {})
    container_id = metadata.get("container_id")
    container_name = metadata.get("container_name")
    if not container_id:
        raise DeploymentConflictError(
            "Deployment has no container reference to restart."
        )

    try:
        runtime.restart_container(str(container_id))
        status = runtime.inspect_container(str(container_id))
    except ContainerNotFoundError as error:
        raise DeploymentConflictError(
            "Container no longer exists on the runtime host. Create a new deployment instead."
        ) from error
    except ProviderRuntimeError as error:
        raise DeploymentConflictError(f"Failed to restart container: {error}") from error

    health_result = _wait_for_health(
        runtime,
        str(container_id),
        project.application_port,
        project.health_check_path,
        attempts=health_check_attempts,
        interval_seconds=health_check_interval_seconds,
        timeout_seconds=health_check_timeout_seconds,
    )
    _persist_health_check(db, deployment.id, health_result)

    metadata["container_state"] = status.state
    metadata["restart_count"] = status.restart_count
    deployment.provider_metadata = metadata

    if not status.running or not health_result.healthy:
        if deployment.is_active and routing is not None:
            route_key = _find_route_key_for_deployment(db, deployment)
            if route_key:
                try:
                    routing.deactivate_route(route_key)
                except RoutingError:
                    pass
        deployment.is_active = False
        deployment.routing_status = "inactive"
        return _fail_deployment(
            db,
            deployment,
            f"Restart failed health verification: {health_result.detail}",
            event_type="HEALTH_CHECK_FAILED",
        )

    hostname = deployment.hostname or generate_hostname(
        project.slug,
        environment.name,
        base_domain,
        collision_seed=f"{project.id}:{environment.id}",
    )
    url = deployment.url or build_application_url(hostname, traefik_http_port)
    route_key = metadata.get("route_key") or route_key_for(project, environment)

    if routing is not None and container_name:
        route_status = routing.activate_route(
            RouteSpec(
                route_key=route_key,
                hostname=hostname,
                target_host=str(container_name),
                target_port=project.application_port,
            )
        )
        url = route_status.url
        deployment.routing_status = "active"

    metadata["route_key"] = route_key
    deployment.provider_metadata = metadata
    deployment.hostname = hostname
    deployment.url = url
    deployment.is_active = True

    _upsert_domain(
        db,
        project_id=project.id,
        environment_id=environment.id,
        hostname=hostname,
        url=url,
        active_deployment_id=deployment.id,
        routing_status=deployment.routing_status,
    )
    if current == DeploymentState.STOPPED:
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.STARTING,
            event_type="CONTAINER_STARTING",
            message=f"Restarting deployment v{deployment.version}.",
        )
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.RUNNING,
            event_type="DEPLOYMENT_RESTARTED",
            message=f"Deployment v{deployment.version} restarted and healthy.",
        )
    else:
        record_event(
            db,
            deployment,
            event_type="DEPLOYMENT_RESTARTED",
            from_status=current.value,
            to_status=current.value,
            message=f"Deployment v{deployment.version} restarted and healthy.",
        )
        db.add(deployment)
        db.commit()
        db.refresh(deployment)

    _replace_previous_active(db, deployment, runtime)
    _persist_metrics_best_effort(
        db, deployment, runtime, restart_count=status.restart_count
    )
    return deployment


def delete_deployment(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
) -> Deployment:
    """Remove a deployment's container and route (if active) and mark DELETED."""
    current = parse_deployment_state(deployment.status)
    if current == DeploymentState.DELETED:
        return deployment
    if current in ACTIVE_IN_FLIGHT_STATES and current != DeploymentState.DELETING:
        raise DeploymentConflictError(
            f"Cancel or wait for deployment in state '{current.value}' before deleting."
        )

    if current != DeploymentState.DELETING:
        deployment = transition_deployment(
            db,
            deployment,
            DeploymentState.DELETING,
            event_type="DEPLOYMENT_DELETING",
            message=f"Deleting deployment v{deployment.version} resources.",
        )

    was_active = deployment.is_active
    route_key = _find_route_key_for_deployment(db, deployment)
    if was_active and routing is not None and route_key:
        try:
            routing.deactivate_route(route_key)
        except RoutingError as error:
            logger.warning(
                "Could not deactivate route during deletion",
                extra={"deployment_id": str(deployment.id), "error": str(error)},
            )
        record_event(
            db,
            deployment,
            event_type="ROUTE_REMOVED",
            from_status=deployment.status,
            to_status=deployment.status,
            message=f"Route '{deployment.hostname or route_key}' removed.",
        )

    domain = db.scalar(
        select(Domain).where(Domain.active_deployment_id == deployment.id)
    )
    if domain is not None:
        domain.active_deployment_id = None
        domain.routing_status = "removed"
        db.add(domain)

    container_id = (deployment.provider_metadata or {}).get("container_id")
    if container_id:
        try:
            runtime.remove_container(str(container_id), force=True)
        except ContainerNotFoundError:
            pass
        except ProviderRuntimeError as error:
            logger.warning(
                "Could not remove container during deployment deletion",
                extra={"deployment_id": str(deployment.id), "error": str(error)},
            )

    deployment.is_active = False
    deployment.routing_status = "removed" if was_active else "inactive"
    return transition_deployment(
        db,
        deployment,
        DeploymentState.DELETED,
        event_type="DEPLOYMENT_DELETED",
        message=f"Deployment v{deployment.version} deleted.",
    )


def _cleanup_deployments_list(
    deployments: list[Deployment],
    domains: list[Domain],
    project: Project | None,
    environments_by_id: dict[UUID, Environment],
    runtime: RuntimeProvider,
    routing: RoutingProvider | None,
) -> tuple[int, int]:
    containers_removed = 0
    routes_removed = 0
    if not deployments and not domains:
        return containers_removed, routes_removed
    route_keys: set[str] = set()
    for dep in deployments:
        meta = dep.provider_metadata or {}
        if meta.get("route_key"):
            route_keys.add(str(meta["route_key"]))
        container_id = meta.get("container_id")
        if container_id:
            try:
                runtime.remove_container(str(container_id), force=True)
                containers_removed += 1
            except ContainerNotFoundError:
                pass
            except ProviderRuntimeError as error:
                logger.warning(
                    "Cleanup skipped container removal",
                    extra={"deployment_id": str(dep.id), "error": str(error)},
                )
    if project is not None:
        for domain in domains:
            env = environments_by_id.get(domain.environment_id)
            if env is not None:
                route_keys.add(route_key_for(project, env))
    if routing is not None:
        for key in route_keys:
            try:
                routing.deactivate_route(key)
                routes_removed += 1
            except RoutingError as error:
                logger.warning(
                    "Cleanup skipped route removal",
                    extra={"route_key": key, "error": str(error)},
                )
    return containers_removed, routes_removed


def stop_project_active_deployments(
    db: Session,
    project: Project,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
) -> int:
    """Stop active/running deployments and deactivate routes for deprecation.

    Preserves all database records, build metadata, and deployment history.
    """
    active_deployments = list(
        db.scalars(
            select(Deployment).where(
                Deployment.project_id == project.id,
                (Deployment.is_active.is_(True))
                | (Deployment.status == DeploymentState.RUNNING.value),
            )
        ).all()
    )
    stopped = 0
    for dep in active_deployments:
        if dep.status == DeploymentState.RUNNING.value:
            stop_deployment(db, dep, runtime, routing)
            record_event(
                db,
                dep,
                event_type="PROJECT_DEPRECATED",
                from_status=DeploymentState.STOPPED.value,
                to_status=DeploymentState.STOPPED.value,
                message=f"Deployment v{dep.version} stopped because project was deprecated.",
            )
            db.commit()
            stopped += 1
        elif dep.is_active:
            dep.is_active = False
            dep.routing_status = "removed"
            db.add(dep)
            db.commit()
    return stopped


def cleanup_project_resources(
    db: Session,
    project: Project,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
    storage: StorageProvider | None = None,
) -> dict[str, int]:
    """Remove containers, Traefik routes, stored source archives, and unused images for a project.

    Strictly scoped to ``project.id``: refuses to delete archives outside
    ``projects/{project.id}/`` and skips images referenced by any other project.
    """
    deployments = list(
        db.scalars(select(Deployment).where(Deployment.project_id == project.id)).all()
    )
    domains = list(
        db.scalars(select(Domain).where(Domain.project_id == project.id)).all()
    )
    builds = list(
        db.scalars(select(Build).where(Build.project_id == project.id)).all()
    )
    envs = {
        env.id: env
        for env in db.scalars(
            select(Environment).where(Environment.project_id == project.id)
        ).all()
    }
    containers_removed, routes_removed = _cleanup_deployments_list(
        deployments, domains, project, envs, runtime, routing
    )

    archives_removed = 0
    archives_failed = 0
    expected_prefix = f"projects/{project.id}/"
    if storage is not None:
        seen_keys: set[str] = set()
        for build in builds:
            key = build.source_storage_key
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            if not key.startswith(expected_prefix):
                logger.warning(
                    "Refusing to delete archive outside project namespace",
                    extra={"project_id": str(project.id), "storage_key": key},
                )
                archives_failed += 1
                continue
            try:
                storage.delete_object(key)
                archives_removed += 1
            except StorageNotFoundError:
                continue
            except StorageError as error:
                archives_failed += 1
                logger.warning(
                    "Cleanup skipped source archive deletion",
                    extra={"project_id": str(project.id), "storage_key": key, "error": str(error)},
                )

    candidate_images: set[str] = set()
    for build in builds:
        if build.image_tag:
            candidate_images.add(build.image_tag)
    for dep in deployments:
        if dep.image_tag:
            candidate_images.add(dep.image_tag)

    images_removed = 0
    if candidate_images:
        other_build_tags = set(
            db.scalars(
                select(Build.image_tag).where(
                    Build.project_id != project.id,
                    Build.image_tag.in_(candidate_images),
                )
            ).all()
        )
        other_dep_tags = set(
            db.scalars(
                select(Deployment.image_tag).where(
                    Deployment.project_id != project.id,
                    Deployment.image_tag.in_(candidate_images),
                )
            ).all()
        )
        shared_tags = {t for t in (other_build_tags | other_dep_tags) if t}
        for image_tag in sorted(candidate_images - shared_tags):
            try:
                runtime.remove_image(image_tag, force=False)
                images_removed += 1
            except ImageNotFoundError:
                continue
            except ProviderRuntimeError as error:
                logger.warning(
                    "Cleanup skipped image removal",
                    extra={"project_id": str(project.id), "image_tag": image_tag, "error": str(error)},
                )

    return {
        "containers_removed": containers_removed,
        "routes_removed": routes_removed,
        "archives_removed": archives_removed,
        "archives_failed": archives_failed,
        "images_removed": images_removed,
    }


def cleanup_environment_resources(
    db: Session,
    environment: Environment,
    runtime: RuntimeProvider,
    routing: RoutingProvider | None = None,
) -> None:
    """Remove all containers and Traefik routes belonging to an environment."""
    project = db.get(Project, environment.project_id)
    deployments = list(
        db.scalars(
            select(Deployment).where(Deployment.environment_id == environment.id)
        ).all()
    )
    domains = list(
        db.scalars(
            select(Domain).where(Domain.environment_id == environment.id)
        ).all()
    )
    _cleanup_deployments_list(
        deployments, domains, project, {environment.id: environment}, runtime, routing
    )


def get_deployment_logs(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
    *,
    source: str = "all",
    tail: int = 200,
    offset: int = 0,
    limit: int = 200,
) -> dict[str, Any]:
    """Return bounded, redacted build and/or runtime container logs."""
    secret_values = get_environment_secret_values(db, deployment.environment_id)
    lines: list[str] = []
    truncated = False

    if source in ("all", "build") and deployment.build_id is not None:
        build = db.get(Build, deployment.build_id)
        if build is not None and build.log_output:
            safe_build = redact_build_logs(
                build.log_output, extra_secrets=secret_values
            )
            for line in safe_build.splitlines():
                lines.append(f"[build] {line}" if source == "all" else line)
            truncated = truncated or bool(build.log_truncated)

    if source in ("all", "runtime"):
        container_id = (deployment.provider_metadata or {}).get("container_id")
        if container_id:
            try:
                raw_lines = runtime.get_logs(
                    str(container_id),
                    LogOptions(tail=max(1, min(tail, 2000)), timestamps=True),
                )
                for line in raw_lines:
                    safe_line = redact_build_logs(line, extra_secrets=secret_values)
                    lines.append(f"[runtime] {safe_line}" if source == "all" else safe_line)
            except (ContainerNotFoundError, ProviderRuntimeError) as error:
                lines.append(
                    f"[runtime] Unavailable: {redact_build_logs(str(error), extra_secrets=secret_values)}"
                )

    total_lines = len(lines)
    bounded_offset = max(0, offset)
    bounded_limit = max(1, min(limit, 1000))
    page = lines[bounded_offset : bounded_offset + bounded_limit]
    if bounded_offset + bounded_limit < total_lines:
        truncated = True
    return {
        "deployment_id": deployment.id,
        "source": source,
        "lines": page,
        "total_lines": total_lines,
        "offset": bounded_offset,
        "limit": bounded_limit,
        "truncated": truncated,
    }


def _parse_uptime_seconds(started_at: str | None) -> int | None:
    if not started_at or started_at.startswith("0001-01-01"):
        return None
    normalized = started_at.strip().replace("Z", "+00:00")
    # Truncate nanoseconds to microseconds for Python 3.11 datetime.fromisoformat.
    if "." in normalized:
        head, tail = normalized.split(".", 1)
        tz_pos = max(tail.find("+"), tail.find("-"))
        if tz_pos != -1:
            frac = tail[:tz_pos][:6]
            normalized = f"{head}.{frac}{tail[tz_pos:]}"
        else:
            normalized = f"{head}.{tail[:6]}"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0, int((datetime.now(timezone.utc) - parsed).total_seconds()))


def get_deployment_health(
    db: Session,
    deployment: Deployment,
    project: Project,
    runtime: RuntimeProvider,
    *,
    live: bool = True,
    timeout_seconds: int = 5,
) -> dict[str, Any]:
    """Inspect container status, uptime, crash state, and HTTP health checks."""
    container_id = (deployment.provider_metadata or {}).get("container_id")
    container_state: str | None = None
    container_running = False
    restart_count = int((deployment.provider_metadata or {}).get("restart_count", 0) or 0)
    uptime_seconds: int | None = None
    exit_code: int | None = None
    crashed = False

    if container_id and live:
        try:
            status = runtime.inspect_container(str(container_id))
            container_state = status.state
            container_running = status.running
            restart_count = status.restart_count
            exit_code = status.exit_code
            if status.running:
                uptime_seconds = _parse_uptime_seconds(status.started_at)
                result = runtime.check_http_health(
                    str(container_id),
                    project.application_port,
                    project.health_check_path,
                    timeout_seconds=timeout_seconds,
                )
                _persist_health_check(db, deployment.id, result)
            else:
                if status.exit_code not in (None, 0) or status.state in (
                    "exited",
                    "dead",
                    "oomkilled",
                ):
                    crashed = deployment.status == DeploymentState.RUNNING.value or (
                        status.exit_code not in (None, 0)
                    )
                if crashed and deployment.status == DeploymentState.RUNNING.value:
                    already_logged = db.scalar(
                        select(DeploymentEvent.id).where(
                            DeploymentEvent.deployment_id == deployment.id,
                            DeploymentEvent.event_type == "CONTAINER_CRASHED",
                        )
                    )
                    if already_logged is None:
                        record_event(
                            db,
                            deployment,
                            event_type="CONTAINER_CRASHED",
                            from_status=deployment.status,
                            to_status=deployment.status,
                            message=(
                                f"Container stopped unexpectedly "
                                f"(state={status.state}, exit_code={status.exit_code})."
                            ),
                            metadata={
                                "state": status.state,
                                "exit_code": status.exit_code,
                                "restart_count": status.restart_count,
                            },
                        )
                        db.commit()
                _persist_health_check(
                    db,
                    deployment.id,
                    HealthCheckResult(
                        healthy=False,
                        status_code=None,
                        latency_ms=None,
                        detail=f"Container is not running (state={status.state}, exit_code={status.exit_code})",
                        checked_at=datetime.now(timezone.utc),
                    ),
                )
        except (ContainerNotFoundError, ProviderRuntimeError) as error:
            container_state = "unavailable"
            container_running = False
            _persist_health_check(
                db,
                deployment.id,
                HealthCheckResult(
                    healthy=False,
                    status_code=None,
                    latency_ms=None,
                    detail=f"Runtime inspection failed: {error}",
                    checked_at=datetime.now(timezone.utc),
                ),
            )
    elif container_id:
        container_state = (deployment.provider_metadata or {}).get("container_state")
        container_running = deployment.status == DeploymentState.RUNNING.value

    recent = list(
        db.scalars(
            select(HealthCheck)
            .where(HealthCheck.deployment_id == deployment.id)
            .order_by(HealthCheck.checked_at.desc(), HealthCheck.id.desc())
            .limit(20)
        ).all()
    )
    return {
        "deployment_id": deployment.id,
        "deployment_status": deployment.status,
        "container_state": container_state,
        "container_running": container_running,
        "restart_count": restart_count,
        "uptime_seconds": uptime_seconds,
        "exit_code": exit_code,
        "crashed": crashed,
        "health_check_path": project.health_check_path,
        "latest_check": recent[0] if recent else None,
        "recent_checks": recent,
    }


def get_deployment_metrics(
    db: Session,
    deployment: Deployment,
    runtime: RuntimeProvider,
    *,
    live: bool = True,
) -> dict[str, Any]:
    """Optionally collect a fresh CPU/memory snapshot and return recent samples."""
    if live and deployment.status == DeploymentState.RUNNING.value:
        restart_count = int(
            (deployment.provider_metadata or {}).get("restart_count", 0) or 0
        )
        container_id = (deployment.provider_metadata or {}).get("container_id")
        if container_id:
            try:
                restart_count = runtime.inspect_container(str(container_id)).restart_count
            except ProviderRuntimeError:
                pass
        _persist_metrics_best_effort(db, deployment, runtime, restart_count=restart_count)

    samples = list(
        db.scalars(
            select(MetricSample)
            .where(MetricSample.deployment_id == deployment.id)
            .order_by(MetricSample.collected_at.desc(), MetricSample.id.desc())
            .limit(30)
        ).all()
    )
    return {
        "deployment_id": deployment.id,
        "latest": samples[0] if samples else None,
        "samples": samples,
    }


def get_project_health_summary(db: Session, project: Project) -> dict[str, Any]:
    """Build per-environment health, route, and latest metric summary."""
    environments = list(
        db.scalars(
            select(Environment)
            .where(Environment.project_id == project.id)
            .order_by(Environment.created_at.asc(), Environment.id.asc())
        ).all()
    )
    summaries: list[dict[str, Any]] = []
    for env in environments:
        domain = db.scalar(
            select(Domain).where(
                Domain.project_id == project.id,
                Domain.environment_id == env.id,
            )
        )
        active = db.scalar(
            select(Deployment)
            .where(
                Deployment.project_id == project.id,
                Deployment.environment_id == env.id,
                Deployment.is_active.is_(True),
            )
            .order_by(Deployment.version.desc())
        )
        latest_health: HealthCheck | None = None
        latest_metric: MetricSample | None = None
        if active is not None:
            latest_health = db.scalar(
                select(HealthCheck)
                .where(HealthCheck.deployment_id == active.id)
                .order_by(HealthCheck.checked_at.desc(), HealthCheck.id.desc())
            )
            latest_metric = db.scalar(
                select(MetricSample)
                .where(MetricSample.deployment_id == active.id)
                .order_by(MetricSample.collected_at.desc(), MetricSample.id.desc())
            )
        summaries.append(
            {
                "environment_id": env.id,
                "environment_name": env.name,
                "active_deployment_id": active.id if active else None,
                "active_version": active.version if active else None,
                "deployment_status": active.status if active else None,
                "hostname": (domain.hostname if domain else None)
                or (active.hostname if active else None),
                "url": (domain.url if domain else None)
                or (active.url if active else None),
                "routing_status": domain.routing_status if domain else "inactive",
                "health_status": latest_health.status if latest_health else "unknown",
                "http_status_code": latest_health.http_status_code if latest_health else None,
                "response_time_ms": latest_health.response_time_ms if latest_health else None,
                "last_checked_at": latest_health.checked_at if latest_health else None,
                "cpu_percent": latest_metric.cpu_percent if latest_metric else None,
                "memory_percent": latest_metric.memory_percent if latest_metric else None,
                "restart_count": latest_metric.restart_count if latest_metric else 0,
            }
        )
    return {"project_id": project.id, "environments": summaries}


def reconcile_stale_deployments(
    db: Session,
    *,
    stale_after_seconds: int = 900,
) -> list[Deployment]:
    """Mark in-flight deployments inactive past ``stale_after_seconds`` as FAILED."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
    stale = list(
        db.scalars(
            select(Deployment).where(
                Deployment.status.in_(_IN_FLIGHT_VALUES),
                Deployment.updated_at < cutoff,
            )
        ).all()
    )
    reconciled: list[Deployment] = []
    for deployment in stale:
        reconciled.append(
            _fail_deployment(
                db,
                deployment,
                f"Deployment marked failed by stale-job reconciliation (inactive > {stale_after_seconds}s).",
                event_type="DEPLOYMENT_STALE_RECONCILED",
            )
        )
    return reconciled
