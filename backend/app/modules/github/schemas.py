"""Schemas and validation for GitHub webhook connections."""

from __future__ import annotations

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,128}$")


class GitHubConnectionUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    repository_full_name: str = Field(..., min_length=3, max_length=255)
    branch: str = Field(default="main", min_length=1, max_length=128)
    webhook_secret: str = Field(..., min_length=16, max_length=256)
    is_active: bool = True

    @field_validator("repository_full_name")
    @classmethod
    def check_repo(cls, value: str) -> str:
        normalized = value.strip()
        if not _REPO_PATTERN.match(normalized) or ".." in normalized:
            raise ValueError("repository_full_name must match 'owner/repo'.")
        return normalized

    @field_validator("branch")
    @classmethod
    def check_branch(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not _BRANCH_PATTERN.match(normalized)
            or ".." in normalized
            or normalized.startswith("/")
            or normalized.endswith("/")
        ):
            raise ValueError("Invalid Git branch name.")
        return normalized


class WebhookDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    delivery_id: str
    event_type: str
    repository_full_name: str
    branch: str | None
    commit_sha: str | None
    status: str
    deployment_id: UUID | None
    error_summary: str | None
    received_at: datetime


class GitHubConnectionResponse(BaseModel):
    """Safe API representation (webhook secret is never returned)."""

    id: UUID
    project_id: UUID
    environment_id: UUID
    repository_full_name: str
    branch: str
    is_active: bool
    webhook_secret_configured: bool = True
    webhook_url_path: str
    created_at: datetime
    updated_at: datetime
    recent_deliveries: list[WebhookDeliveryResponse] = Field(default_factory=list)
