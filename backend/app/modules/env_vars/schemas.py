"""Schemas and validation for encrypted environment variables."""

from __future__ import annotations

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ENV_VALUE_LENGTH = 8192
MASKED_SECRET_VALUE = "••••••••"

_ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
RESERVED_ENV_KEYS = frozenset(
    {
        "PATH",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "DOCKER_HOST",
        "CD_PORT",
        "CD_PATH",
        "CD_TIMEOUT",
        "IFS",
        "ENV",
        "BASH_ENV",
    }
)


def _validate_env_key(raw_key: str) -> str:
    key = raw_key.strip()
    if not _ENV_KEY_PATTERN.match(key):
        raise ValueError(
            "Environment variable key must start with a letter or underscore and "
            "contain only letters, digits, and underscores (max 128 chars)."
        )
    if key.upper() in RESERVED_ENV_KEYS:
        raise ValueError(f"Environment variable key '{key}' is reserved and cannot be set.")
    return key


def _validate_env_value(raw_value: str) -> str:
    if "\x00" in raw_value:
        raise ValueError("Environment variable value must not contain NUL bytes.")
    if len(raw_value) > MAX_ENV_VALUE_LENGTH:
        raise ValueError(
            f"Environment variable value must be at most {MAX_ENV_VALUE_LENGTH} characters."
        )
    return raw_value


class EnvironmentVariableCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=128)
    value: str = Field(..., max_length=MAX_ENV_VALUE_LENGTH)
    is_secret: bool = True

    @field_validator("key")
    @classmethod
    def check_key(cls, value: str) -> str:
        return _validate_env_key(value)

    @field_validator("value")
    @classmethod
    def check_value(cls, value: str) -> str:
        return _validate_env_value(value)


class EnvironmentVariableUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | None = Field(default=None, max_length=MAX_ENV_VALUE_LENGTH)
    is_secret: bool | None = None

    @field_validator("value")
    @classmethod
    def check_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_env_value(value)


class EnvironmentVariableResponse(BaseModel):
    """API representation of an environment variable.

    When ``is_secret`` is True, ``value`` is ALWAYS ``None`` and
    ``masked_value`` is ALWAYS ``••••••••``.
    """

    id: UUID
    project_id: UUID
    environment_id: UUID
    key: str
    is_secret: bool
    value: str | None
    masked_value: str
    created_at: datetime
    updated_at: datetime
