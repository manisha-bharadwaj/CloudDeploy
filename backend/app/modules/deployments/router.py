"""Deployment routes: create, history, events/SSE, rollback, stop/restart/delete, logs, health, metrics, and routes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.deployments import TERMINAL_STATES, DeploymentState, parse_deployment_state
from app.domain.exceptions import (
    BuildNotFoundError,
    DeploymentConflictError,
    DeploymentNotFoundError,
    EnvironmentNotFoundError,
    ProjectDeprecatedError,
    ProjectNotFoundError,
    QuotaExceededError,
)
from app.infrastructure.database.models import Build, User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.builds.service import get_build as get_build_service
from app.modules.env_vars.service import get_environment_secret_values
from app.providers.build.base import redact_build_logs
from app.providers.runtime.base import (
    ContainerNotFoundError,
    LogOptions,
    ProviderRuntimeError,
    RuntimeProvider,
)
from app.modules.deployments.schemas import (
    DeploymentCreateRequest,
    DeploymentDetail,
    DeploymentEventResponse,
    DeploymentHealthResponse,
    DeploymentLogsResponse,
    DeploymentMetricsResponse,
    DeploymentSummary,
    DomainRouteResponse,
    ProjectHealthSummaryResponse,
    RollbackRequest,
)
from app.modules.deployments.service import (
    attach_task_id,
    create_deployment as create_deployment_service,
    create_rollback_deployment as create_rollback_deployment_service,
    delete_deployment as delete_deployment_service,
    get_deployment as get_deployment_service,
    get_deployment_health as get_deployment_health_service,
    get_deployment_logs as get_deployment_logs_service,
    get_deployment_metrics as get_deployment_metrics_service,
    get_project_health_summary as get_project_health_summary_service,
    list_deployment_events as list_deployment_events_service,
    list_project_deployments as list_project_deployments_service,
    list_project_routes as list_project_routes_service,
    request_cancellation,
    restart_deployment as restart_deployment_service,
    stop_deployment as stop_deployment_service,
    transition_deployment,
)
from app.modules.environments.service import get_environment_for_owner
from app.modules.projects.service import get_project as get_project_service
from app.providers.routing.base import RoutingProvider
from app.providers.routing.traefik import TraefikFileRoutingProvider
from app.providers.runtime.base import RuntimeProvider
from app.providers.runtime.docker import LocalDockerProvider

router = APIRouter(prefix="/api/v1", tags=["deployments"])

EnqueueDeploymentFn = Callable[[str], str]


def _enqueue_deployment_celery(deployment_id: str) -> str:
    from app.workers.deployment_tasks import run_deployment_task

    async_result = run_deployment_task.delay(deployment_id)
    return str(async_result.id)


def get_deployment_enqueuer() -> EnqueueDeploymentFn:
    """Return the callable used to enqueue deployment jobs onto Celery/Redis."""
    return _enqueue_deployment_celery


def get_runtime_provider() -> RuntimeProvider:
    """Return the local Docker runtime provider."""
    return LocalDockerProvider()


def get_routing_provider() -> RoutingProvider:
    """Return the local Traefik file-based routing provider."""
    settings = get_settings()
    return TraefikFileRoutingProvider(
        settings.traefik_dynamic_dir,
        http_port=settings.traefik_http_port,
    )


def _detail_with_events(db: Session, deployment) -> DeploymentDetail:
    events = list_deployment_events_service(db, deployment.id)
    detail = DeploymentDetail.model_validate(deployment)
    detail.events = [DeploymentEventResponse.model_validate(e) for e in events]
    return detail


@router.post(
    "/projects/{project_id}/deployments",
    response_model=DeploymentDetail,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_deployment(
    project_id: UUID,
    payload: DeploymentCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    enqueue: Annotated[EnqueueDeploymentFn, Depends(get_deployment_enqueuer)],
) -> DeploymentDetail:
    """Create a deployment record and enqueue it on the background worker."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        environment = get_environment_for_owner(
            db, payload.environment_id, current_user.id
        )
    except EnvironmentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    if environment.project_id != project.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Environment not found"
        )

    try:
        build = get_build_service(db, payload.build_id, current_user.id)
    except BuildNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    if build.project_id != project.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Build not found"
        )

    settings = get_settings()
    try:
        deployment, created = create_deployment_service(
            db,
            project=project,
            environment=environment,
            owner_id=current_user.id,
            build=build,
            idempotency_key=payload.idempotency_key,
            max_active_deployments_per_user=settings.max_active_deployments_per_user,
            max_in_flight_deployments_per_user=settings.max_in_flight_deployments_per_user,
        )
    except (DeploymentConflictError, ProjectDeprecatedError, QuotaExceededError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    if created:
        try:
            task_id = enqueue(str(deployment.id))
            deployment = attach_task_id(db, deployment, task_id)
        except Exception as error:
            deployment.error_summary = "Background worker queue is unavailable."
            transition_deployment(
                db,
                deployment,
                DeploymentState.FAILED,
                event_type="QUEUE_ENQUEUE_FAILED",
                message="Failed to enqueue deployment job onto background worker queue.",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Deployment created, but background worker queue is unavailable.",
            ) from error
        record_audit_event(
            db,
            user_id=current_user.id,
            action="deployment.created",
            resource_type="deployment",
            resource_id=str(deployment.id),
            ip_address=extract_client_ip(request),
            detail={
                "project_id": str(project.id),
                "environment_id": str(environment.id),
                "version": deployment.version,
            },
        )

    return _detail_with_events(db, deployment)


@router.get(
    "/projects/{project_id}/deployments", response_model=list[DeploymentSummary]
)
def list_deployments(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    environment_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DeploymentSummary]:
    """List deployment history for an owned project."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    deployments = list_project_deployments_service(
        db,
        project.id,
        current_user.id,
        environment_id=environment_id,
        limit=limit,
        offset=offset,
    )
    return [DeploymentSummary.model_validate(d) for d in deployments]


@router.get("/projects/{project_id}/routes", response_model=list[DomainRouteResponse])
def list_routes(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DomainRouteResponse]:
    """List generated hostname routes for an owned project."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    routes = list_project_routes_service(db, project.id, current_user.id)
    return [DomainRouteResponse.model_validate(route) for route in routes]


@router.get(
    "/projects/{project_id}/health", response_model=ProjectHealthSummaryResponse
)
def read_project_health(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectHealthSummaryResponse:
    """Return per-environment route, health check, and resource summary."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    return ProjectHealthSummaryResponse.model_validate(
        get_project_health_summary_service(db, project)
    )


@router.get("/deployments/{deployment_id}", response_model=DeploymentDetail)
def read_deployment(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DeploymentDetail:
    """Return deployment status, routing info, and persisted lifecycle events."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    return _detail_with_events(db, deployment)


@router.get(
    "/deployments/{deployment_id}/events",
    response_model=list[DeploymentEventResponse],
)
def read_deployment_events(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DeploymentEventResponse]:
    """Return timestamped lifecycle events for an owned deployment."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    events = list_deployment_events_service(
        db, deployment.id, limit=limit, offset=offset
    )
    return [DeploymentEventResponse.model_validate(e) for e in events]


@router.get("/deployments/{deployment_id}/events/stream")
async def stream_deployment_events(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    once: bool = False,
) -> StreamingResponse:
    """Stream persisted deployment lifecycle events via Server-Sent Events (SSE)."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    async def _event_generator() -> AsyncIterator[str]:
        sent_ids: set[UUID] = set()
        polls = 0
        max_polls = 1 if once else 30
        while polls < max_polls:
            if await request.is_disconnected():
                return
            polls += 1
            events = list_deployment_events_service(db, deployment.id, limit=500)
            for event in events:
                if event.id in sent_ids:
                    continue
                sent_ids.add(event.id)
                payload = DeploymentEventResponse.model_validate(event).model_dump(
                    mode="json"
                )
                yield f"id: {event.id}\nevent: deployment_event\ndata: {json.dumps(payload)}\n\n"
            db.refresh(deployment)
            current_state = parse_deployment_state(deployment.status)
            if once or current_state in TERMINAL_STATES or current_state == DeploymentState.RUNNING:
                yield f"event: done\ndata: {json.dumps({'status': deployment.status})}\n\n"
                return
            await asyncio.sleep(1.0)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/deployments/{deployment_id}/cancel", response_model=DeploymentDetail
)
def cancel_deployment(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DeploymentDetail:
    """Request safe cancellation of a queued or in-progress deployment."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        updated = request_cancellation(db, deployment)
    except DeploymentConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    return _detail_with_events(db, updated)


@router.post("/deployments/{deployment_id}/stop", response_model=DeploymentDetail)
def stop_deployment(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> DeploymentDetail:
    """Stop a running deployment and deactivate its route."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        updated = stop_deployment_service(db, deployment, runtime, routing)
    except DeploymentConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    record_audit_event(
        db,
        user_id=current_user.id,
        action="deployment.stopped",
        resource_type="deployment",
        resource_id=str(updated.id),
        ip_address=extract_client_ip(request),
        detail={"project_id": str(updated.project_id), "version": updated.version},
    )
    return _detail_with_events(db, updated)


@router.post(
    "/deployments/{deployment_id}/restart", response_model=DeploymentDetail
)
def restart_deployment(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> DeploymentDetail:
    """Restart a deployment container and re-verify HTTP health."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    project = get_project_service(db, deployment.project_id, current_user.id)
    environment = get_environment_for_owner(
        db, deployment.environment_id, current_user.id
    )
    settings = get_settings()
    try:
        updated = restart_deployment_service(
            db,
            deployment,
            project,
            environment,
            runtime,
            routing,
            base_domain=settings.routing_base_domain,
            traefik_http_port=settings.traefik_http_port,
            health_check_attempts=settings.health_check_startup_attempts,
            health_check_interval_seconds=settings.health_check_startup_interval_seconds,
            health_check_timeout_seconds=settings.health_check_timeout_seconds,
        )
    except (DeploymentConflictError, ProjectDeprecatedError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    record_audit_event(
        db,
        user_id=current_user.id,
        action="deployment.restarted",
        resource_type="deployment",
        resource_id=str(updated.id),
        ip_address=extract_client_ip(request),
        detail={"project_id": str(updated.project_id), "version": updated.version},
    )
    return _detail_with_events(db, updated)


@router.post(
    "/deployments/{deployment_id}/rollback",
    response_model=DeploymentDetail,
    status_code=status.HTTP_202_ACCEPTED,
)
def rollback_deployment(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    enqueue: Annotated[EnqueueDeploymentFn, Depends(get_deployment_enqueuer)],
    payload: RollbackRequest | None = None,
) -> DeploymentDetail:
    """Queue a rollback deployment reusing a previous successful image."""
    try:
        target = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    project = get_project_service(db, target.project_id, current_user.id)
    environment = get_environment_for_owner(
        db, target.environment_id, current_user.id
    )
    settings = get_settings()
    try:
        rollback_dep, created = create_rollback_deployment_service(
            db,
            target_deployment=target,
            project=project,
            environment=environment,
            owner_id=current_user.id,
            runtime=runtime,
            idempotency_key=payload.idempotency_key if payload else None,
            max_in_flight_deployments_per_user=settings.max_in_flight_deployments_per_user,
        )
    except (DeploymentConflictError, ProjectDeprecatedError, QuotaExceededError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    if created:
        try:
            task_id = enqueue(str(rollback_dep.id))
            rollback_dep = attach_task_id(db, rollback_dep, task_id)
        except Exception as error:
            rollback_dep.error_summary = "Background worker queue is unavailable."
            transition_deployment(
                db,
                rollback_dep,
                DeploymentState.FAILED,
                event_type="QUEUE_ENQUEUE_FAILED",
                message="Failed to enqueue rollback job onto background worker queue.",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rollback deployment created, but background worker queue is unavailable.",
            ) from error
        record_audit_event(
            db,
            user_id=current_user.id,
            action="deployment.rollback",
            resource_type="deployment",
            resource_id=str(rollback_dep.id),
            ip_address=extract_client_ip(request),
            detail={
                "project_id": str(project.id),
                "target_deployment_id": str(target.id),
                "target_version": target.version,
            },
        )

    return _detail_with_events(db, rollback_dep)


@router.delete(
    "/deployments/{deployment_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_deployment(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> Response:
    """Remove a deployment's container and route and mark it deleted."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        delete_deployment_service(db, deployment, runtime, routing)
    except DeploymentConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    record_audit_event(
        db,
        user_id=current_user.id,
        action="deployment.deleted",
        resource_type="deployment",
        resource_id=str(deployment_id),
        ip_address=extract_client_ip(request),
        detail={"project_id": str(deployment.project_id), "version": deployment.version},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/deployments/{deployment_id}/logs", response_model=DeploymentLogsResponse)
def read_deployment_logs(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    source: Literal["all", "build", "runtime"] = "all",
    tail: Annotated[int, Query(ge=1, le=2000)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    download: bool = False,
):
    """Retrieve paginated, redacted build and/or runtime logs (or download)."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    result = get_deployment_logs_service(
        db,
        deployment,
        runtime,
        source=source,
        tail=tail,
        offset=offset,
        limit=limit,
    )
    if download:
        max_bytes = get_settings().log_stream_max_bytes
        content = "\n".join(result["lines"]) + ("\n" if result["lines"] else "")
        encoded = content.encode("utf-8", errors="replace")
        headers = {
            "Content-Disposition": f'attachment; filename="deployment-{deployment.version}-logs.txt"'
        }
        if len(encoded) > max_bytes:
            encoded = encoded[:max_bytes]
            headers["X-Log-Truncated"] = "true"
        return PlainTextResponse(
            content=encoded.decode("utf-8", errors="ignore"),
            headers=headers,
        )
    return DeploymentLogsResponse.model_validate(result)


@router.get("/deployments/{deployment_id}/logs/stream")
async def stream_deployment_logs(
    deployment_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    source: Literal["all", "build", "runtime"] = "all",
    tail: Annotated[int, Query(ge=1, le=2000)] = 200,
    follow: bool = False,
    max_bytes: Annotated[int | None, Query(ge=64)] = None,
) -> StreamingResponse:
    """Stream redacted build and/or runtime logs via SSE with a hard 5 MiB cap."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    settings = get_settings()
    byte_budget = (
        min(max_bytes, settings.log_stream_max_bytes)
        if max_bytes is not None
        else settings.log_stream_max_bytes
    )
    secret_values = get_environment_secret_values(db, deployment.environment_id)
    build_log_text = ""
    if source in ("all", "build") and deployment.build_id is not None:
        build = db.get(Build, deployment.build_id)
        if build is not None and build.log_output:
            build_log_text = build.log_output
    container_id = (deployment.provider_metadata or {}).get("container_id")

    async def _log_generator() -> AsyncIterator[str]:
        bytes_sent = 0
        runtime_stream = None

        def _format_sse(stream_name: str, line_text: str) -> str:
            payload = json.dumps({"source": stream_name, "line": line_text})
            return f"event: log\ndata: {payload}\n\n"

        try:
            # 1. Stream build logs line-by-line without buffering a giant payload.
            if build_log_text:
                for raw_line in build_log_text.splitlines():
                    if await request.is_disconnected():
                        return
                    safe_line = redact_build_logs(raw_line, extra_secrets=secret_values)
                    chunk = _format_sse("build", safe_line)
                    chunk_size = len(chunk.encode("utf-8"))
                    if bytes_sent + chunk_size > byte_budget:
                        notice = json.dumps(
                            {
                                "max_bytes": byte_budget,
                                "bytes_sent": bytes_sent,
                                "reason": "max_bytes_exceeded",
                            }
                        )
                        yield f"event: truncated\ndata: {notice}\n\n"
                        return
                    bytes_sent += chunk_size
                    yield chunk
                    await asyncio.sleep(0)

            # 2. Stream runtime logs line-by-line with disconnect-safe close().
            if source in ("all", "runtime") and container_id:
                try:
                    stream_fn = getattr(runtime, "stream_logs", None)
                    if callable(stream_fn):
                        runtime_stream = stream_fn(
                            str(container_id),
                            LogOptions(tail=tail, timestamps=True),
                            follow=follow,
                        )
                        line_iter = iter(runtime_stream)
                    else:
                        line_iter = iter(
                            runtime.get_logs(
                                str(container_id),
                                LogOptions(tail=tail, timestamps=True),
                            )
                        )
                    for raw_line in line_iter:
                        if await request.is_disconnected():
                            return
                        safe_line = redact_build_logs(
                            str(raw_line), extra_secrets=secret_values
                        )
                        chunk = _format_sse("runtime", safe_line)
                        chunk_size = len(chunk.encode("utf-8"))
                        if bytes_sent + chunk_size > byte_budget:
                            notice = json.dumps(
                                {
                                    "max_bytes": byte_budget,
                                    "bytes_sent": bytes_sent,
                                    "reason": "max_bytes_exceeded",
                                }
                            )
                            yield f"event: truncated\ndata: {notice}\n\n"
                            return
                        bytes_sent += chunk_size
                        yield chunk
                        await asyncio.sleep(0)
                except (ContainerNotFoundError, ProviderRuntimeError) as error:
                    safe_err = redact_build_logs(
                        f"Unavailable: {error}", extra_secrets=secret_values
                    )
                    yield _format_sse("runtime", safe_err)

            yield f"event: done\ndata: {json.dumps({'bytes_sent': bytes_sent, 'max_bytes': byte_budget})}\n\n"
        finally:
            if runtime_stream is not None:
                close_fn = getattr(runtime_stream, "close", None)
                if callable(close_fn):
                    close_fn()

    return StreamingResponse(
        _log_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Log-Stream-Max-Bytes": str(byte_budget),
        },
    )


@router.get(
    "/deployments/{deployment_id}/health", response_model=DeploymentHealthResponse
)
def read_deployment_health(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    live: bool = True,
) -> DeploymentHealthResponse:
    """Inspect container status, restart count, and HTTP health checks."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    project = get_project_service(db, deployment.project_id, current_user.id)
    settings = get_settings()
    result = get_deployment_health_service(
        db,
        deployment,
        project,
        runtime,
        live=live,
        timeout_seconds=settings.health_check_timeout_seconds,
    )
    return DeploymentHealthResponse.model_validate(result)


@router.get(
    "/deployments/{deployment_id}/metrics", response_model=DeploymentMetricsResponse
)
def read_deployment_metrics(
    deployment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    live: bool = True,
) -> DeploymentMetricsResponse:
    """Collect and return lightweight CPU/memory/PID/restart metrics."""
    try:
        deployment = get_deployment_service(db, deployment_id, current_user.id)
    except DeploymentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    result = get_deployment_metrics_service(db, deployment, runtime, live=live)
    return DeploymentMetricsResponse.model_validate(result)
