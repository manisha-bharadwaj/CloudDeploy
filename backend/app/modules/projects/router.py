"""Project routes: authenticated CRUD for the caller's own projects."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.domain.exceptions import (
    DuplicateProjectNameError,
    DuplicateProjectSlugError,
    InvalidProjectSlugError,
    ProjectNotFoundError,
)
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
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
    get_project as get_project_service,
)
from app.modules.projects.service import (
    list_projects as list_projects_service,
)
from app.modules.projects.service import (
    update_project as update_project_service,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


@router.post("", response_model=ProjectSummary, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectSummary:
    """Create a project owned by the authenticated user."""
    try:
        project = create_project_service(db, current_user.id, payload)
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
    return ProjectSummary.model_validate(project)


@router.get("", response_model=list[ProjectSummary])
def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ProjectSummary]:
    """List the projects owned by the authenticated user."""
    projects = list_projects_service(db, current_user.id)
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


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete one project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    delete_project_service(db, project)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
