"""Project routes: authenticated CRUD for the caller's own projects."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.exceptions import (
    DuplicateProjectNameError,
    DuplicateProjectSlugError,
    InvalidProjectSlugError,
    ProjectNotFoundError,
    QuotaExceededError,
)
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.builds.router import get_storage_provider
from app.modules.deployments.router import get_routing_provider, get_runtime_provider
from app.modules.deployments.service import (
    cleanup_project_resources,
    stop_project_active_deployments,
)
from app.modules.projects.schemas import (
    ProjectCreate,
    ProjectDetail,
    ProjectSummary,
    ProjectUpdate,
)
from app.modules.projects.service import (
    create_project as create_project_service,
)
from app.modules.projects.service import (
    delete_project as delete_project_service,
)
from app.modules.projects.service import (
    deprecate_project as deprecate_project_service,
)
from app.modules.projects.service import (
    get_project as get_project_service,
)
from app.modules.projects.service import (
    list_projects as list_projects_service,
)
from app.modules.projects.service import (
    update_project as update_project_service,
)
from app.providers.routing.base import RoutingProvider
from app.providers.runtime.base import RuntimeProvider
from app.providers.storage.base import StorageProvider

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.post("", response_model=ProjectSummary, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectSummary:
    """Create a project owned by the authenticated user."""
    settings = get_settings()
    try:
        project = create_project_service(
            db,
            current_user.id,
            payload,
            max_projects_per_user=settings.max_projects_per_user,
        )
    except QuotaExceededError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except DuplicateProjectSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except DuplicateProjectNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except InvalidProjectSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    record_audit_event(
        db,
        user_id=current_user.id,
        action="project.created",
        resource_type="project",
        resource_id=str(project.id),
        ip_address=extract_client_ip(request),
        detail={"slug": project.slug, "runtime_provider": project.runtime_provider},
    )
    return ProjectSummary.model_validate(project)


@router.get("", response_model=list[ProjectSummary])
def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ProjectSummary]:
    """List the projects owned by the authenticated user."""
    projects = list_projects_service(db, current_user.id, limit=limit, offset=offset)
    return [ProjectSummary.model_validate(project) for project in projects]


@router.get("/{project_id}", response_model=ProjectDetail)
def read_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectDetail:
    """Return one project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return ProjectDetail.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectSummary)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectSummary:
    """Update one project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        updated = update_project_service(db, project, payload)
    except DuplicateProjectSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except DuplicateProjectNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    return ProjectSummary.model_validate(updated)


@router.post("/{project_id}/deprecate", response_model=ProjectSummary)
def deprecate_project(
    project_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> ProjectSummary:
    """Deprecate a project: stop active deployments/routes while preserving history."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    stopped_count = stop_project_active_deployments(db, project, runtime, routing)
    updated = deprecate_project_service(db, project)
    record_audit_event(
        db,
        user_id=current_user.id,
        action="project.deprecated",
        resource_type="project",
        resource_id=str(project.id),
        ip_address=extract_client_ip(request),
        detail={"slug": project.slug, "stopped_deployments": stopped_count},
    )
    return ProjectSummary.model_validate(updated)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
    storage: Annotated[StorageProvider, Depends(get_storage_provider)],
) -> Response:
    """Delete one project owned by the authenticated user and clean up routes/containers/archives/images."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    slug = project.slug
    cleanup_summary = cleanup_project_resources(
        db, project, runtime, routing, storage=storage
    )
    delete_project_service(db, project)
    record_audit_event(
        db,
        user_id=current_user.id,
        action="project.deleted",
        resource_type="project",
        resource_id=str(project_id),
        ip_address=extract_client_ip(request),
        detail={"slug": slug, **cleanup_summary},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
