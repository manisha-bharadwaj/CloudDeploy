"""Environment routes: authenticated CRUD for environments of an owned project."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.domain.exceptions import (
    DuplicateEnvironmentNameError,
    EnvironmentNotFoundError,
    ProjectNotFoundError,
)
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.deployments.router import get_routing_provider, get_runtime_provider
from app.modules.deployments.service import cleanup_environment_resources
from app.modules.environments.schemas import (
    EnvironmentCreate,
    EnvironmentResponse,
    EnvironmentUpdate,
)
from app.modules.environments.service import (
    create_environment as create_environment_service,
)
from app.modules.environments.service import (
    delete_environment as delete_environment_service,
)
from app.modules.environments.service import (
    get_environment_for_owner,
)
from app.modules.environments.service import (
    list_environments as list_environments_service,
)
from app.modules.environments.service import (
    update_environment as update_environment_service,
)
from app.modules.projects.service import get_project as get_project_service
from app.providers.routing.base import RoutingProvider
from app.providers.runtime.base import RuntimeProvider

router = APIRouter(prefix="/api/v1", tags=["environments"])


@router.post(
    "/projects/{project_id}/environments",
    response_model=EnvironmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_environment(
    project_id: UUID,
    payload: EnvironmentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> EnvironmentResponse:
    """Create an environment inside a project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        environment = create_environment_service(
            db, project, payload.name, payload.description
        )
    except DuplicateEnvironmentNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    return EnvironmentResponse.model_validate(environment)


@router.get(
    "/projects/{project_id}/environments", response_model=list[EnvironmentResponse]
)
def list_environments(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[EnvironmentResponse]:
    """List the environments of a project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    environments = list_environments_service(db, project)
    return [
        EnvironmentResponse.model_validate(environment) for environment in environments
    ]


@router.get("/environments/{environment_id}", response_model=EnvironmentResponse)
def read_environment(
    environment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> EnvironmentResponse:
    """Return one environment of a project owned by the authenticated user."""
    environment = _get_environment_or_404(db, environment_id, current_user.id)
    return EnvironmentResponse.model_validate(environment)


@router.patch("/environments/{environment_id}", response_model=EnvironmentResponse)
def update_environment(
    environment_id: UUID,
    payload: EnvironmentUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> EnvironmentResponse:
    """Update one environment of a project owned by the authenticated user."""
    environment = _get_environment_or_404(db, environment_id, current_user.id)
    changes = payload.model_dump(exclude_unset=True)

    try:
        updated = update_environment_service(
            db,
            environment,
            name=changes.get("name"),
            description=changes.get("description"),
            description_provided="description" in changes,
        )
    except DuplicateEnvironmentNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    return EnvironmentResponse.model_validate(updated)


@router.delete(
    "/environments/{environment_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_environment(
    environment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    runtime: Annotated[RuntimeProvider, Depends(get_runtime_provider)],
    routing: Annotated[RoutingProvider, Depends(get_routing_provider)],
) -> Response:
    """Delete one environment of a project owned by the authenticated user and clean up routes/containers."""
    environment = _get_environment_or_404(db, environment_id, current_user.id)
    cleanup_environment_resources(db, environment, runtime, routing)
    delete_environment_service(db, environment)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _get_environment_or_404(
    db: Session, environment_id: UUID, owner_id: UUID
):
    try:
        return get_environment_for_owner(db, environment_id, owner_id)
    except EnvironmentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
