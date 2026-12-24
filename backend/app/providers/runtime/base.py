"""Provider-neutral contract for workload container runtimes.

This module intentionally avoids importing FastAPI, SQLAlchemy, Docker SDK,
boto3, or queue clients so application and domain code remain decoupled from
concrete runtime SDKs (see ADR-002 and ADR-003).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

DEFAULT_CPU_LIMIT = 0.5
DEFAULT_MEMORY_LIMIT_BYTES = 256 * 1024 * 1024  # 256 MiB
DEFAULT_PIDS_LIMIT = 128
DEFAULT_LOG_TAIL = 200
MAX_LOG_TAIL = 10_000
DEFAULT_STOP_TIMEOUT_SECONDS = 10

_CONTAINER_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_ENV_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_RESERVED_RUNTIME_ENV_KEYS = frozenset(
    {
        "DOCKER_HOST",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "CD_PORT",
        "CD_PATH",
        "CD_TIMEOUT",
    }
)
_NETWORK_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")


class ProviderRuntimeError(Exception):
    """Base error raised by runtime providers."""


class RuntimeUnavailableError(ProviderRuntimeError):
    """Raised when the container runtime daemon or endpoint cannot be reached."""


class RuntimeValidationError(ProviderRuntimeError):
    """Raised when a runtime specification or option is invalid."""


class ContainerNotFoundError(ProviderRuntimeError):
    """Raised when a referenced container does not exist."""


class ImageNotFoundError(ProviderRuntimeError):
    """Raised when a referenced image does not exist on the runtime host."""


class RuntimeOperationError(ProviderRuntimeError):
    """Raised when a runtime lifecycle operation fails."""


@dataclass(frozen=True)
class RuntimeCapabilities:
    """Explicit feature flags advertised by a runtime provider."""

    supports_replicas: bool
    supports_rolling_update: bool
    supports_blue_green: bool
    supports_native_health_checks: bool
    supports_remote_logs: bool
    supports_resource_metrics: bool


@dataclass(frozen=True)
class ContainerSpec:
    """Typed specification for creating a single workload container.

    Host filesystem mounts and privileged mode are intentionally excluded from
    this contract so user workloads cannot request host Docker socket access or
    arbitrary host paths.
    """

    name: str
    image: str
    container_port: int
    env_vars: dict[str, str] = field(default_factory=dict)
    cpu_limit: float = DEFAULT_CPU_LIMIT
    memory_limit_bytes: int = DEFAULT_MEMORY_LIMIT_BYTES
    pids_limit: int = DEFAULT_PIDS_LIMIT
    network_name: str | None = None
    labels: dict[str, str] = field(default_factory=dict)
    host_port: int | None = None
    command: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if not self.name or not _CONTAINER_NAME_PATTERN.match(self.name):
            raise RuntimeValidationError(
                "Container name must start with an alphanumeric character and contain "
                "only letters, digits, underscores, dots, or hyphens (max 128 chars)."
            )
        if not self.image or not self.image.strip():
            raise RuntimeValidationError("Container image reference must not be empty.")
        if (
            isinstance(self.container_port, bool)
            or not (1 <= self.container_port <= 65535)
        ):
            raise RuntimeValidationError("container_port must be between 1 and 65535.")
        if self.host_port is not None and (
            isinstance(self.host_port, bool) or not (1 <= self.host_port <= 65535)
        ):
            raise RuntimeValidationError("host_port must be between 1 and 65535.")
        if (
            isinstance(self.cpu_limit, bool)
            or not math.isfinite(self.cpu_limit)
            or self.cpu_limit <= 0
        ):
            raise RuntimeValidationError("cpu_limit must be a finite number greater than 0.")
        if isinstance(self.memory_limit_bytes, bool) or self.memory_limit_bytes <= 0:
            raise RuntimeValidationError("memory_limit_bytes must be greater than 0.")
        if isinstance(self.pids_limit, bool) or self.pids_limit <= 0:
            raise RuntimeValidationError("pids_limit must be greater than 0.")
        if self.network_name is not None and not _NETWORK_NAME_PATTERN.match(
            self.network_name
        ):
            raise RuntimeValidationError(
                "network_name must start with an alphanumeric character and contain "
                "only letters, digits, underscores, dots, or hyphens."
            )
        for key, value in self.env_vars.items():
            if not _ENV_KEY_PATTERN.match(key):
                raise RuntimeValidationError(
                    f"Environment variable name '{key}' is invalid."
                )
            if key.upper() in _RESERVED_RUNTIME_ENV_KEYS:
                raise RuntimeValidationError(
                    f"Environment variable name '{key}' is reserved."
                )
            if "\x00" in key or (isinstance(value, str) and "\x00" in value):
                raise RuntimeValidationError(
                    f"Environment variable '{key}' contains invalid NUL bytes."
                )


@dataclass(frozen=True)
class ContainerStatus:
    """Normalized runtime status for a container."""

    container_id: str
    name: str
    image: str
    state: str
    running: bool
    exit_code: int | None
    restart_count: int
    started_at: str | None
    finished_at: str | None
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ImageInfo:
    """Normalized metadata for a container image."""

    image_id: str
    tags: tuple[str, ...]
    repo_digests: tuple[str, ...]
    size_bytes: int
    created: str | None


@dataclass(frozen=True)
class RuntimeInfo:
    """Metadata describing the connected runtime engine."""

    provider: str
    engine_version: str
    api_version: str
    os: str
    architecture: str


@dataclass(frozen=True)
class LogOptions:
    """Bounded options for reading container stdout/stderr logs."""

    tail: int = DEFAULT_LOG_TAIL
    since: datetime | None = None
    timestamps: bool = True

    def __post_init__(self) -> None:
        if not (1 <= self.tail <= MAX_LOG_TAIL):
            raise RuntimeValidationError(f"tail must be between 1 and {MAX_LOG_TAIL}.")


@dataclass(frozen=True)
class HealthCheckResult:
    """Result of one HTTP application health-check probe."""

    healthy: bool
    status_code: int | None
    latency_ms: int | None
    detail: str
    checked_at: datetime


@dataclass(frozen=True)
class ContainerMetrics:
    """Lightweight resource snapshot collected from the container runtime."""

    cpu_percent: float | None
    memory_usage_bytes: int | None
    memory_limit_bytes: int | None
    memory_percent: float | None
    pids: int | None
    network_rx_bytes: int | None
    network_tx_bytes: int | None
    collected_at: datetime


@runtime_checkable
class RuntimeProvider(Protocol):
    """Contract implemented by local Docker and future remote runtimes."""

    @property
    def capabilities(self) -> RuntimeCapabilities:
        """Return feature capabilities supported by this runtime."""
        ...

    def ping(self) -> bool:
        """Return True when the runtime daemon is reachable."""
        ...

    def get_engine_info(self) -> RuntimeInfo:
        """Return version and platform information for the runtime engine."""
        ...

    def ensure_network(self, name: str) -> str:
        """Ensure an isolated bridge network exists and return its identifier."""
        ...

    def inspect_image(self, image_ref: str) -> ImageInfo:
        """Inspect an image present on the runtime host."""
        ...

    def create_container(self, spec: ContainerSpec) -> str:
        """Create (without starting) a restricted container and return its ID."""
        ...

    def start_container(self, container_id: str) -> None:
        """Start an existing container."""
        ...

    def inspect_container(self, container_id: str) -> ContainerStatus:
        """Return normalized lifecycle status for a container."""
        ...

    def stop_container(
        self, container_id: str, timeout: int = DEFAULT_STOP_TIMEOUT_SECONDS
    ) -> None:
        """Stop a running container gracefully."""
        ...

    def restart_container(
        self, container_id: str, timeout: int = DEFAULT_STOP_TIMEOUT_SECONDS
    ) -> None:
        """Restart an existing container."""
        ...

    def get_logs(
        self, container_id: str, options: LogOptions | None = None
    ) -> list[str]:
        """Return bounded stdout/stderr log lines from a container."""
        ...

    def remove_container(self, container_id: str, force: bool = False) -> None:
        """Remove a container from the runtime host."""
        ...

    def check_http_health(
        self,
        container_id: str,
        port: int,
        path: str,
        timeout_seconds: int = 5,
    ) -> HealthCheckResult:
        """Probe the container's HTTP health endpoint and return its result."""
        ...

    def get_container_stats(self, container_id: str) -> ContainerMetrics:
        """Collect a lightweight CPU/memory/network snapshot for a container."""
        ...

    def remove_image(self, image_ref: str, force: bool = False) -> None:
        """Remove an image from the runtime host."""
        ...
