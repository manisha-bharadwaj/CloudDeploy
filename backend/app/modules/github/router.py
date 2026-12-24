"""Authenticated GitHub connection routes and HMAC-verified webhook receiver."""

from __future__ import annotations

import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.deployments import DeploymentState
from app.domain.exceptions import (
    DeploymentConflictError,
    EnvironmentNotFoundError,
    GitHubConnectionNotFoundError,
    ProjectDeprecatedError,
    ProjectNotFoundError,
    QuotaExceededError,
    SecretConfigurationError,
    WebhookVerificationError,
)
from app.infrastructure.database.models import Project, User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.deployments.router import EnqueueDeploymentFn, get_deployment_enqueuer
from app.modules.deployments.service import (
    attach_task_id,
    create_deployment as create_deployment_service,
    record_event,
    transition_deployment,
)
from app.modules.environments.service import get_environment_for_owner
from app.modules.github.schemas import (
    GitHubConnectionResponse,
    GitHubConnectionUpsert,
    WebhookDeliveryResponse,
)
from app.modules.github.service import (
    decrypt_webhook_secret,
    delete_github_connection,
    delivery_exists,
    find_latest_succeeded_build,
    get_github_connection,
    list_recent_deliveries,
    record_webhook_delivery,
    upsert_github_connection,
    verify_github_signature,
)
from app.modules.projects.service import get_project as get_project_service

router = APIRouter(prefix="/api/v1", tags=["github"])


def _serialize_connection(db: Session, connection) -> GitHubConnectionResponse:
    deliveries = list_recent_deliveries(db, connection.id)
    return GitHubConnectionResponse(
        id=connection.id,
        project_id=connection.project_id,
        environment_id=connection.environment_id,
        repository_full_name=connection.repository_full_name,
        branch=connection.branch,
        is_active=connection.is_active,
        webhook_secret_configured=True,
        webhook_url_path=f"/api/v1/webhooks/github/{connection.project_id}",
        created_at=connection.created_at,
        updated_at=connection.updated_at,
        recent_deliveries=[WebhookDeliveryResponse.model_validate(d) for d in deliveries],
    )


@router.put(
    "/projects/{project_id}/github",
    response_model=GitHubConnectionResponse,
)
def configure_github_webhook(
    project_id: UUID,
    payload: GitHubConnectionUpsert,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> GitHubConnectionResponse:
    """Create or update the GitHub webhook configuration for an owned project."""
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
        connection = upsert_github_connection(db, project, payload)
    except SecretConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)
        ) from error

    record_audit_event(
        db,
        user_id=current_user.id,
        action="github.connected",
        resource_type="github_connection",
        resource_id=str(connection.id),
        ip_address=extract_client_ip(request),
        detail={
            "project_id": str(project.id),
            "repository": connection.repository_full_name,
            "branch": connection.branch,
            "is_active": connection.is_active,
        },
    )
    return _serialize_connection(db, connection)


@router.get(
    "/projects/{project_id}/github",
    response_model=GitHubConnectionResponse,
)
def read_github_webhook(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> GitHubConnectionResponse:
    """Return a project's GitHub webhook configuration and recent deliveries."""
    try:
        project = get_project_service(db, project_id, current_user.id)
        connection = get_github_connection(db, project.id)
    except (ProjectNotFoundError, GitHubConnectionNotFoundError) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return _serialize_connection(db, connection)


@router.delete(
    "/projects/{project_id}/github",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_github_webhook(
    project_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Disconnect a project's GitHub webhook configuration."""
    try:
        project = get_project_service(db, project_id, current_user.id)
        connection = get_github_connection(db, project.id)
    except (ProjectNotFoundError, GitHubConnectionNotFoundError) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    repo = connection.repository_full_name
    conn_id = str(connection.id)
    delete_github_connection(db, connection)
    record_audit_event(
        db,
        user_id=current_user.id,
        action="github.disconnected",
        resource_type="github_connection",
        resource_id=conn_id,
        ip_address=extract_client_ip(request),
        detail={"project_id": str(project.id), "repository": repo},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/webhooks/github/{project_id}")
async def receive_github_webhook(
    project_id: UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    enqueue: Annotated[EnqueueDeploymentFn, Depends(get_deployment_enqueuer)],
) -> dict[str, str]:
    """Receive, verify (HMAC-SHA256), deduplicate, and process a GitHub webhook."""
    try:
        connection = get_github_connection(db, project_id)
    except GitHubConnectionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    if not connection.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="GitHub webhook connection is disabled.",
        )

    raw_body = await request.body()
    try:
        secret = decrypt_webhook_secret(connection)
        verify_github_signature(
            raw_body, request.headers.get("X-Hub-Signature-256"), secret
        )
    except SecretConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)
        ) from error
    except WebhookVerificationError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(error)
        ) from error

    delivery_id = (request.headers.get("X-GitHub-Delivery") or "").strip()
    if not delivery_id or len(delivery_id) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing or invalid X-GitHub-Delivery header.",
        )

    event_type = (request.headers.get("X-GitHub-Event") or "").strip().lower()
    if not event_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-GitHub-Event header.",
        )

    # Replay / duplicate delivery protection.
    if delivery_exists(db, delivery_id):
        return {"status": "duplicate", "delivery_id": delivery_id}

    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except Exception as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload."
        ) from error
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload."
        )

    repo_name = str((payload.get("repository") or {}).get("full_name") or "")

    if event_type == "ping":
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="ping",
            repository_full_name=repo_name or connection.repository_full_name,
            status="pong",
        )
        return {"status": "pong", "delivery_id": delivery_id}

    if event_type != "push":
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type=event_type,
            repository_full_name=repo_name or connection.repository_full_name,
            status="ignored",
            error_summary=f"Unsupported event type '{event_type}'.",
        )
        return {
            "status": "ignored",
            "reason": "unsupported_event",
            "delivery_id": delivery_id,
        }

    # Validate repository matches the authorized connection exactly.
    if repo_name.lower() != connection.repository_full_name.lower():
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="push",
            repository_full_name=repo_name or "unknown",
            status="rejected",
            error_summary="Repository mismatch.",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Webhook repository does not match project configuration.",
        )

    ref = str(payload.get("ref") or "")
    expected_ref = f"refs/heads/{connection.branch}"
    commit_sha = str(payload.get("after") or "")[:64] or None
    branch = ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else ref

    if ref != expected_ref:
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="push",
            repository_full_name=repo_name,
            branch=branch,
            commit_sha=commit_sha,
            status="ignored",
            error_summary=f"Branch '{branch}' does not match configured branch '{connection.branch}'.",
        )
        return {
            "status": "ignored",
            "reason": "branch_mismatch",
            "delivery_id": delivery_id,
        }

    project = db.get(Project, connection.project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found."
        )
    if project.status == "deprecated":
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="push",
            repository_full_name=repo_name,
            branch=connection.branch,
            commit_sha=commit_sha,
            status="rejected",
            error_summary="Project is deprecated.",
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot trigger webhook deployment for a deprecated project.",
        )

    build = find_latest_succeeded_build(db, project.id)
    if build is None:
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="push",
            repository_full_name=repo_name,
            branch=connection.branch,
            commit_sha=commit_sha,
            status="rejected",
            error_summary="No succeeded build available to deploy.",
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Upload and build a source archive before triggering webhook deployments.",
        )

    environment = connection.environment
    settings = get_settings()
    try:
        deployment, created = create_deployment_service(
            db,
            project=project,
            environment=environment,
            owner_id=project.owner_id,
            build=build,
            idempotency_key=f"gh:{delivery_id}",
            max_active_deployments_per_user=settings.max_active_deployments_per_user,
            max_in_flight_deployments_per_user=settings.max_in_flight_deployments_per_user,
        )
    except (DeploymentConflictError, ProjectDeprecatedError, QuotaExceededError) as error:
        record_webhook_delivery(
            db,
            connection=connection,
            delivery_id=delivery_id,
            event_type="push",
            repository_full_name=repo_name,
            branch=connection.branch,
            commit_sha=commit_sha,
            status="rejected",
            error_summary=str(error),
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    record_event(
        db,
        deployment,
        event_type="WEBHOOK_PUSH_RECEIVED",
        from_status=deployment.status,
        to_status=deployment.status,
        message=f"Triggered by GitHub push to {repo_name}@{connection.branch}.",
        metadata={
            "delivery_id": delivery_id,
            "repository": repo_name,
            "branch": connection.branch,
            "commit_sha": commit_sha,
        },
    )
    db.commit()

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
                message="Failed to enqueue webhook-triggered deployment.",
            )
            record_webhook_delivery(
                db,
                connection=connection,
                delivery_id=delivery_id,
                event_type="push",
                repository_full_name=repo_name,
                branch=connection.branch,
                commit_sha=commit_sha,
                deployment_id=deployment.id,
                status="failed",
                error_summary="Background worker queue unavailable.",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Webhook deployment created, but background worker queue is unavailable.",
            ) from error

    record_webhook_delivery(
        db,
        connection=connection,
        delivery_id=delivery_id,
        event_type="push",
        repository_full_name=repo_name,
        branch=connection.branch,
        commit_sha=commit_sha,
        deployment_id=deployment.id,
        status="queued",
    )
    return {
        "status": "queued",
        "delivery_id": delivery_id,
        "deployment_id": str(deployment.id),
    }
