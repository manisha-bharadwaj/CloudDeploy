"""Request and response schemas for builds."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

BuildStatus = Literal[
    "validating",
    "building",
    "succeeded",
    "failed",
    "timed_out",
]


class BuildSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    owner_id: UUID
    source_id: str
    source_filename: str
    source_size_bytes: int
    dockerfile_path: str
    status: BuildStatus
    image_repository: str | None
    image_tag: str | None
    image_id: str | None
    image_digest: str | None
    duration_ms: int | None
    log_truncated: bool
    error_summary: str | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class BuildDetail(BuildSummary):
    log_output: str | None
