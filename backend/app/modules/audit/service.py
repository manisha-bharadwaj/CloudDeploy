"""Audit logging service: persists non-secret security-sensitive events."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import AuditLog
from app.providers.build.base import redact_build_logs

_SENSITIVE_DETAIL_KEYS = frozenset(
    {
        "password",
        "current_password",
        "new_password",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "value",
        "encrypted_value",
        "api_key",
        "encryption_key",
    }
)


def extract_client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None or not request.client.host:
        return None
    return str(request.client.host)[:64]


def _sanitize_detail(detail: dict[str, Any] | None) -> dict[str, Any] | None:
    if not detail:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in detail.items():
        if key.lower() in _SENSITIVE_DETAIL_KEYS:
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, str):
            sanitized[key] = redact_build_logs(value)[:500]
        elif isinstance(value, (int, float, bool)) or value is None:
            sanitized[key] = value
        else:
            sanitized[key] = redact_build_logs(str(value))[:500]
    return sanitized


def record_audit_event(
    db: Session,
    *,
    user_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    detail: dict[str, Any] | None = None,
    commit: bool = True,
) -> AuditLog:
    """Persist one audit record while guaranteeing secret values are excluded."""
    entry = AuditLog(
        user_id=user_id,
        action=action[:64],
        resource_type=resource_type[:64],
        resource_id=str(resource_id)[:128] if resource_id is not None else None,
        ip_address=ip_address[:64] if ip_address else None,
        detail=_sanitize_detail(detail),
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry


def list_user_audit_logs(
    db: Session,
    user_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditLog]:
    """Return a bounded page of audit records belonging to ``user_id``."""
    bounded_limit = max(1, min(limit, 100))
    bounded_offset = max(0, offset)
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.user_id == user_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
    )
