"""Authenticated audit log routes scoped strictly to the caller."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.audit.schemas import AuditLogResponse
from app.modules.audit.service import list_user_audit_logs

router = APIRouter(prefix="/api/v1/users/me", tags=["audit"])


@router.get("/audit-logs", response_model=list[AuditLogResponse])
def read_my_audit_logs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditLogResponse]:
    """Return recent security audit events for the authenticated user."""
    logs = list_user_audit_logs(db, current_user.id, limit=limit, offset=offset)
    return [AuditLogResponse.model_validate(entry) for entry in logs]
