"""Service logic for secure GitHub webhook configuration and processing."""

from __future__ import annotations

import hashlib
import hmac
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.encryption import SecretEncryptionError, get_secret_cipher
from app.domain.exceptions import (
    GitHubConnectionNotFoundError,
    SecretConfigurationError,
    WebhookVerificationError,
)
from app.infrastructure.database.models import (
    Build,
    GitHubConnection,
    Project,
    WebhookDelivery,
)
from app.modules.github.schemas import GitHubConnectionUpsert


def verify_github_signature(
    raw_body: bytes, signature_header: str | None, secret: str
) -> None:
    """Verify GitHub HMAC-SHA256 webhook signature in constant time."""
    if not signature_header or not signature_header.startswith("sha256="):
        raise WebhookVerificationError("Missing or malformed X-Hub-Signature-256 header.")
    expected_hex = hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    expected = f"sha256={expected_hex}"
    if not hmac.compare_digest(signature_header.strip().lower(), expected.lower()):
        raise WebhookVerificationError("Invalid webhook signature.")


def upsert_github_connection(
    db: Session, project: Project, payload: GitHubConnectionUpsert
) -> GitHubConnection:
    """Create or update a project's GitHub webhook connection (secret encrypted at rest)."""
    try:
        encrypted_secret = get_secret_cipher().encrypt(payload.webhook_secret)
    except SecretEncryptionError as error:
        raise SecretConfigurationError("Failed to encrypt webhook secret.") from error

    existing = db.scalar(
        select(GitHubConnection).where(GitHubConnection.project_id == project.id)
    )
    if existing is None:
        connection = GitHubConnection(
            project_id=project.id,
            environment_id=payload.environment_id,
            repository_full_name=payload.repository_full_name,
            branch=payload.branch,
            encrypted_webhook_secret=encrypted_secret,
            is_active=payload.is_active,
        )
    else:
        connection = existing
        connection.environment_id = payload.environment_id
        connection.repository_full_name = payload.repository_full_name
        connection.branch = payload.branch
        connection.encrypted_webhook_secret = encrypted_secret
        connection.is_active = payload.is_active

    db.add(connection)
    db.commit()
    db.refresh(connection)
    return connection


def get_github_connection(db: Session, project_id: UUID) -> GitHubConnection:
    connection = db.scalar(
        select(GitHubConnection).where(GitHubConnection.project_id == project_id)
    )
    if connection is None:
        raise GitHubConnectionNotFoundError("GitHub webhook connection not configured.")
    return connection


def decrypt_webhook_secret(connection: GitHubConnection) -> str:
    try:
        return get_secret_cipher().decrypt(connection.encrypted_webhook_secret)
    except SecretEncryptionError as error:
        raise SecretConfigurationError("Failed to decrypt webhook secret.") from error


def delete_github_connection(db: Session, connection: GitHubConnection) -> None:
    db.delete(connection)
    db.commit()


def list_recent_deliveries(
    db: Session, connection_id: UUID, limit: int = 20
) -> list[WebhookDelivery]:
    return list(
        db.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.github_connection_id == connection_id)
            .order_by(WebhookDelivery.received_at.desc(), WebhookDelivery.id.desc())
            .limit(max(1, min(limit, 100)))
        ).all()
    )


def delivery_exists(db: Session, delivery_id: str) -> bool:
    return (
        db.scalar(
            select(WebhookDelivery.id).where(WebhookDelivery.delivery_id == delivery_id)
        )
        is not None
    )


def record_webhook_delivery(
    db: Session,
    *,
    connection: GitHubConnection,
    delivery_id: str,
    event_type: str,
    repository_full_name: str,
    status: str,
    branch: str | None = None,
    commit_sha: str | None = None,
    deployment_id: UUID | None = None,
    error_summary: str | None = None,
) -> WebhookDelivery:
    delivery = WebhookDelivery(
        github_connection_id=connection.id,
        delivery_id=delivery_id[:128],
        event_type=event_type[:64],
        repository_full_name=repository_full_name[:255],
        branch=branch[:128] if branch else None,
        commit_sha=commit_sha[:64] if commit_sha else None,
        status=status[:32],
        deployment_id=deployment_id,
        error_summary=error_summary[:500] if error_summary else None,
    )
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return delivery


def find_latest_succeeded_build(db: Session, project_id: UUID) -> Build | None:
    return db.scalar(
        select(Build)
        .where(Build.project_id == project_id, Build.status == "succeeded")
        .order_by(Build.created_at.desc(), Build.id.desc())
    )
