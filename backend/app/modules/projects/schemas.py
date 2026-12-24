"""Request and response schemas for projects."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.environments.schemas import EnvironmentResponse

RuntimeProvider = Literal["docker", "ec2_docker"]

_SLUG_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_HEALTH_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9._~/-]*$")


def slugify(name: str) -> str:
    """Convert a project name into a URL-safe slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:63].strip("-")


def _clean_name(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Project name must not be empty")
    return stripped


def _clean_description(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _validate_health_check_path(value: str) -> str:
    normalized = value.strip()
    if not _HEALTH_PATH_PATTERN.match(normalized):
        raise ValueError(
            "Health check path must start with '/' and contain no spaces"
        )
    if ".." in normalized.split("/"):
        raise ValueError("Health check path must not contain '..' segments")
    return normalized


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    slug: str | None = Field(default=None, max_length=63)
    application_port: int = Field(default=8000, ge=1, le=65535)
    health_check_path: str = Field(default="/health", max_length=255)
    runtime_provider: RuntimeProvider = "docker"

    _normalize_name = field_validator("name")(_clean_name)
    _normalize_description = field_validator("description")(_clean_description)

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not _SLUG_PATTERN.match(normalized):
            raise ValueError(
                "Slug must be lowercase letters, digits, and hyphens, and start and "
                "end with a letter or digit"
            )
        return normalized

    @field_validator("health_check_path")
    @classmethod
    def _validate_health_path(cls, value: str) -> str:
        return _validate_health_check_path(value)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    slug: str | None = Field(default=None, max_length=63)
    application_port: int | None = Field(default=None, ge=1, le=65535)
    health_check_path: str | None = Field(default=None, max_length=255)
    runtime_provider: RuntimeProvider | None = None

    _normalize_description = field_validator("description")(_clean_description)

    @field_validator("name")
    @classmethod
    def _validate_optional_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_name(value)

    @model_validator(mode="after")
    def _reject_null_required_fields(self) -> "ProjectUpdate":
        non_nullable = ("name", "application_port", "health_check_path", "runtime_provider")
        for field_name in non_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null")
        return self

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not _SLUG_PATTERN.match(normalized):
            raise ValueError(
                "Slug must be lowercase letters, digits, and hyphens, and start and "
                "end with a letter or digit"
            )
        return normalized

    @field_validator("health_check_path")
    @classmethod
    def _validate_health_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_health_check_path(value)


class ProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    slug: str
    description: str | None
    application_port: int
    health_check_path: str
    runtime_provider: str
    status: str = "active"
    deprecated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProjectDetail(ProjectSummary):
    environments: list[EnvironmentResponse] = Field(default_factory=list)
