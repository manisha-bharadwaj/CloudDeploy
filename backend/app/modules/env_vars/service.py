"""Service layer for encrypted environment variables."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.encryption import SecretCipher, SecretEncryptionError, get_secret_cipher
from app.domain.exceptions import (
    DuplicateEnvironmentVariableError,
    EnvironmentVariableNotFoundError,
    SecretConfigurationError,
)
from app.infrastructure.database.models import (
    Environment,
    EnvironmentVariable,
    Project,
)
from app.modules.env_vars.schemas import (
    MASKED_SECRET_VALUE,
    EnvironmentVariableResponse,
)

logger = logging.getLogger(__name__)


def _resolve_cipher(cipher: SecretCipher | None) -> SecretCipher:
    if cipher is not None:
        return cipher
    return get_secret_cipher()


def serialize_environment_variable(
    record: EnvironmentVariable,
    *,
    cipher: SecretCipher | None = None,
) -> EnvironmentVariableResponse:
    """Serialize an environment variable while NEVER returning secret values."""
    if record.is_secret:
        return EnvironmentVariableResponse(
            id=record.id,
            project_id=record.project_id,
            environment_id=record.environment_id,
            key=record.key,
            is_secret=True,
            value=None,
            masked_value=MASKED_SECRET_VALUE,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    try:
        plaintext = _resolve_cipher(cipher).decrypt(record.encrypted_value)
    except SecretEncryptionError as error:
        raise SecretConfigurationError(
            "Failed to decrypt stored environment variable configuration."
        ) from error

    return EnvironmentVariableResponse(
        id=record.id,
        project_id=record.project_id,
        environment_id=record.environment_id,
        key=record.key,
        is_secret=False,
        value=plaintext,
        masked_value=plaintext,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def create_environment_variable(
    db: Session,
    environment: Environment,
    *,
    key: str,
    value: str,
    is_secret: bool = True,
    cipher: SecretCipher | None = None,
) -> EnvironmentVariable:
    """Encrypt and store a new environment variable."""
    try:
        encrypted = _resolve_cipher(cipher).encrypt(value)
    except SecretEncryptionError as error:
        raise SecretConfigurationError(
            "Failed to encrypt environment variable value."
        ) from error

    record = EnvironmentVariable(
        project_id=environment.project_id,
        environment_id=environment.id,
        key=key,
        encrypted_value=encrypted,
        is_secret=is_secret,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise DuplicateEnvironmentVariableError(
            f"Environment variable '{key}' already exists in this environment."
        ) from error
    db.refresh(record)
    return record


def list_environment_variables(
    db: Session,
    environment_id: UUID,
) -> list[EnvironmentVariable]:
    """List environment variables for an environment in deterministic key order."""
    return list(
        db.scalars(
            select(EnvironmentVariable)
            .where(EnvironmentVariable.environment_id == environment_id)
            .order_by(EnvironmentVariable.key.asc(), EnvironmentVariable.id.asc())
        ).all()
    )


def get_environment_variable_for_owner(
    db: Session,
    variable_id: UUID,
    owner_id: UUID,
) -> EnvironmentVariable:
    """Fetch an environment variable only when its parent project belongs to ``owner_id``."""
    record = db.scalar(
        select(EnvironmentVariable)
        .join(Project, Project.id == EnvironmentVariable.project_id)
        .where(
            EnvironmentVariable.id == variable_id,
            Project.owner_id == owner_id,
        )
    )
    if record is None:
        raise EnvironmentVariableNotFoundError("Environment variable not found")
    return record


def update_environment_variable(
    db: Session,
    record: EnvironmentVariable,
    *,
    value: str | None = None,
    value_provided: bool = False,
    is_secret: bool | None = None,
    cipher: SecretCipher | None = None,
) -> EnvironmentVariable:
    """Update an environment variable's encrypted value and/or secrecy flag."""
    if value_provided and value is not None:
        try:
            record.encrypted_value = _resolve_cipher(cipher).encrypt(value)
        except SecretEncryptionError as error:
            raise SecretConfigurationError(
                "Failed to encrypt environment variable value."
            ) from error
    if is_secret is not None:
        # Prevent flipping an existing secret to plaintext to expose its stored value.
        if record.is_secret and not is_secret and not value_provided:
            raise ValueError(
                "Provide a new value when changing a secret variable to non-secret."
            )
        record.is_secret = is_secret
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def delete_environment_variable(db: Session, record: EnvironmentVariable) -> None:
    db.delete(record)
    db.commit()


def decrypt_environment_variables(
    db: Session,
    environment_id: UUID,
    *,
    cipher: SecretCipher | None = None,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Return ``(all_env_vars, secret_values)`` for runtime container injection.

    Never log the returned values.
    """
    records = list_environment_variables(db, environment_id)
    if not records:
        return {}, ()
    active_cipher = _resolve_cipher(cipher)
    env_map: dict[str, str] = {}
    secrets: list[str] = []
    for record in records:
        try:
            plaintext = active_cipher.decrypt(record.encrypted_value)
        except SecretEncryptionError as error:
            raise SecretConfigurationError(
                "Failed to decrypt environment variable configuration."
            ) from error
        env_map[record.key] = plaintext
        if record.is_secret and plaintext:
            secrets.append(plaintext)
    return env_map, tuple(secrets)


def get_environment_secret_values(
    db: Session,
    environment_id: UUID,
    *,
    cipher: SecretCipher | None = None,
) -> tuple[str, ...]:
    """Best-effort return of secret values for log redaction (never raises)."""
    records = list(
        db.scalars(
            select(EnvironmentVariable).where(
                EnvironmentVariable.environment_id == environment_id,
                EnvironmentVariable.is_secret.is_(True),
            )
        ).all()
    )
    if not records:
        return ()
    active_cipher = _resolve_cipher(cipher)
    secrets: list[str] = []
    for record in records:
        try:
            plaintext = active_cipher.decrypt(record.encrypted_value)
            if plaintext:
                secrets.append(plaintext)
        except SecretEncryptionError:
            logger.warning(
                "Could not decrypt secret variable for log redaction",
                extra={"variable_id": str(record.id)},
            )
    return tuple(secrets)
