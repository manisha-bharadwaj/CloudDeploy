"""Authenticated CRUD routes for encrypted environment variables."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.domain.exceptions import (
    DuplicateEnvironmentVariableError,
    EnvironmentNotFoundError,
    EnvironmentVariableNotFoundError,
    SecretConfigurationError,
)
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.env_vars.schemas import (
    EnvironmentVariableCreate,
    EnvironmentVariableResponse,
    EnvironmentVariableUpdate,
)
from app.modules.env_vars.service import (
    create_environment_variable,
    delete_environment_variable,
    get_environment_variable_for_owner,
    list_environment_variables,
    serialize_environment_variable,
    update_environment_variable,
)
from app.modules.environments.service import get_environment_for_owner

router = APIRouter(prefix="/api/v1", tags=["environment-variables"])


@router.get(
    "/environments/{environment_id}/variables",
    response_model=list[EnvironmentVariableResponse],
)
def read_environment_variables(
    environment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[EnvironmentVariableResponse]:
    """List environment variables for an owned environment (secret values masked)."""
    try:
        environment = get_environment_for_owner(db, environment_id, current_user.id)
    except EnvironmentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    records = list_environment_variables(db, environment.id)
    try:
        return [serialize_environment_variable(record) for record in records]
    except SecretConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)
        ) from error


@router.post(
    "/environments/{environment_id}/variables",
    response_model=EnvironmentVariableResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_env_var(
    environment_id: UUID,
    payload: EnvironmentVariableCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> EnvironmentVariableResponse:
    """Create an encrypted environment variable. Secret values are never echoed back."""
    try:
        environment = get_environment_for_owner(db, environment_id, current_user.id)
    except EnvironmentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    try:
        record = create_environment_variable(
            db,
            environment,
            key=payload.key,
            value=payload.value,
            is_secret=payload.is_secret,
        )
    except DuplicateEnvironmentVariableError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except SecretConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)
        ) from error

    record_audit_event(
        db,
        user_id=current_user.id,
        action="env_var.created",
        resource_type="environment_variable",
        resource_id=str(record.id),
        ip_address=extract_client_ip(request),
        detail={
            "project_id": str(record.project_id),
            "environment_id": str(record.environment_id),
            "key": record.key,
            "is_secret": record.is_secret,
        },
    )
    return serialize_environment_variable(record)


@router.patch(
    "/environment-variables/{variable_id}",
    response_model=EnvironmentVariableResponse,
)
def update_env_var(
    variable_id: UUID,
    payload: EnvironmentVariableUpdate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> EnvironmentVariableResponse:
    """Update an encrypted environment variable value or secrecy setting."""
    try:
        record = get_environment_variable_for_owner(db, variable_id, current_user.id)
    except EnvironmentVariableNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    changes = payload.model_dump(exclude_unset=True)
    if "value" in changes and changes["value"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Environment variable value cannot be null.",
        )

    try:
        updated = update_environment_variable(
            db,
            record,
            value=changes.get("value"),
            value_provided="value" in changes,
            is_secret=changes.get("is_secret"),
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    except SecretConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(error)
        ) from error

    record_audit_event(
        db,
        user_id=current_user.id,
        action="env_var.updated",
        resource_type="environment_variable",
        resource_id=str(updated.id),
        ip_address=extract_client_ip(request),
        detail={
            "project_id": str(updated.project_id),
            "environment_id": str(updated.environment_id),
            "key": updated.key,
            "is_secret": updated.is_secret,
            "value_rotated": "value" in changes,
        },
    )
    return serialize_environment_variable(updated)


@router.delete(
    "/environment-variables/{variable_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_env_var(
    variable_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete an environment variable owned by the caller."""
    try:
        record = get_environment_variable_for_owner(db, variable_id, current_user.id)
    except EnvironmentVariableNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    audit_detail = {
        "project_id": str(record.project_id),
        "environment_id": str(record.environment_id),
        "key": record.key,
        "is_secret": record.is_secret,
    }
    var_id = str(record.id)
    delete_environment_variable(db, record)
    record_audit_event(
        db,
        user_id=current_user.id,
        action="env_var.deleted",
        resource_type="environment_variable",
        resource_id=var_id,
        ip_address=extract_client_ip(request),
        detail=audit_detail,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
