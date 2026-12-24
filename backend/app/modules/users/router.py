"""User routes: current profile and password change."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.domain.exceptions import AuthenticationError
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.auth.schemas import PasswordChangeRequest, UserResponse
from app.modules.auth.service import change_password as change_password_service

router = APIRouter(prefix="/api/v1/users", tags=["users"])


@router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Change the authenticated user's password and revoke existing sessions."""
    try:
        change_password_service(
            db, current_user, payload.current_password, payload.new_password
        )
    except AuthenticationError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error
    record_audit_event(
        db,
        user_id=current_user.id,
        action="auth.password.changed",
        resource_type="user",
        resource_id=str(current_user.id),
        ip_address=extract_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
