"""Request and response schemas for environments."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ENVIRONMENT_NAMES = ("development", "staging", "production")
EnvironmentName = Literal["development", "staging", "production"]


class EnvironmentCreate(BaseModel):
    name: EnvironmentName
    description: str | None = Field(default=None, max_length=500)

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class EnvironmentUpdate(BaseModel):
    name: EnvironmentName | None = None
    description: str | None = Field(default=None, max_length=500)

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class EnvironmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
