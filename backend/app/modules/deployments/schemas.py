"""Request and response schemas for deployments, routing, logs, and monitoring."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DeploymentCreateRequest(BaseModel):
    environment_id: UUID
    build_id: UUID
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _clean_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class RollbackRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _clean_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class DeploymentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deployment_id: UUID
    event_type: str
    from_status: str | None
    to_status: str | None
    message: str
    event_metadata: dict[str, Any] | None
    correlation_id: str
    created_at: datetime


class DeploymentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    environment_id: UUID
    build_id: UUID | None
    owner_id: UUID
    version: int
    status: str
    runtime_provider: str
    image_tag: str | None
    image_digest: str | None
    idempotency_key: str | None
    task_id: str | None
    correlation_id: str
    cancel_requested: bool
    retry_count: int
    is_active: bool
    provider_metadata: dict[str, Any] | None
    error_summary: str | None
    hostname: str | None = None
    url: str | None = None
    routing_status: str = "inactive"
    rollback_from_deployment_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class DeploymentDetail(DeploymentSummary):
    events: list[DeploymentEventResponse] = Field(default_factory=list)


class DeploymentLogsResponse(BaseModel):
    deployment_id: UUID
    source: str
    lines: list[str]
    total_lines: int
    offset: int
    limit: int
    truncated: bool


class HealthCheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deployment_id: UUID
    status: str
    http_status_code: int | None
    response_time_ms: int | None
    detail: str
    checked_at: datetime


class DeploymentHealthResponse(BaseModel):
    deployment_id: UUID
    deployment_status: str
    container_state: str | None
    container_running: bool
    restart_count: int
    uptime_seconds: int | None = None
    exit_code: int | None = None
    crashed: bool = False
    health_check_path: str
    latest_check: HealthCheckResponse | None
    recent_checks: list[HealthCheckResponse]


class MetricSampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deployment_id: UUID
    cpu_percent: float | None
    memory_usage_bytes: int | None
    memory_limit_bytes: int | None
    memory_percent: float | None
    pids: int | None
    restart_count: int
    collected_at: datetime


class DeploymentMetricsResponse(BaseModel):
    deployment_id: UUID
    latest: MetricSampleResponse | None
    samples: list[MetricSampleResponse]


class DomainRouteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    environment_id: UUID
    active_deployment_id: UUID | None
    hostname: str
    url: str
    routing_status: str
    updated_at: datetime


class EnvironmentHealthSummary(BaseModel):
    environment_id: UUID
    environment_name: str
    active_deployment_id: UUID | None
    active_version: int | None
    deployment_status: str | None
    hostname: str | None
    url: str | None
    routing_status: str
    health_status: str
    http_status_code: int | None
    response_time_ms: int | None
    last_checked_at: datetime | None
    cpu_percent: float | None
    memory_percent: float | None
    restart_count: int


class ProjectHealthSummaryResponse(BaseModel):
    project_id: UUID
    environments: list[EnvironmentHealthSummary]
