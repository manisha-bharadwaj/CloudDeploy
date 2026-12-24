"""Provider-neutral contract for building container images from source.

This module intentionally avoids importing FastAPI, SQLAlchemy, Docker SDK,
boto3, or queue clients (see ADR-002 and ADR-003).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

DEFAULT_BUILD_TIMEOUT_SECONDS = 600  # 10 minutes
DEFAULT_MAX_LOG_BYTES = 512 * 1024  # 512 KiB
DEFAULT_BUILD_MEMORY_LIMIT_BYTES = 512 * 1024 * 1024  # 512 MiB

_IMAGE_TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._/:@-]{0,254}$")

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*(?:bearer|basic)\s+)[^\s\"']+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)(https?|postgres(?:ql)?(?:\+\w+)?|redis|ftp)://([^:/@\s]+):([^@\s/]+)@"),
        r"\1://\2:[REDACTED]@",
    ),
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(
            r"(?i)\b((?:[A-Z0-9_]*?(?:PASSWORD|PASSWD|SECRET|TOKEN|API_KEY|ACCESS_KEY|PRIVATE_KEY)[A-Z0-9_]*?)\s*[:=]\s*)(['\"]?)[^\s'\"\\,;]+\2"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_AWS_KEY]",
    ),
    (
        re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
)


class BuildError(Exception):
    """Base error raised by build providers."""


class BuildUnavailableError(BuildError):
    """Raised when the build engine daemon cannot be reached."""


class BuildValidationError(BuildError):
    """Raised when a build specification or build context is invalid."""


class BuildTimeoutError(BuildError):
    """Raised when an image build exceeds its configured timeout."""

    def __init__(
        self,
        message: str,
        *,
        logs: str = "",
        log_truncated: bool = False,
        duration_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.logs = logs
        self.log_truncated = log_truncated
        self.duration_ms = duration_ms


class BuildExecutionError(BuildError):
    """Raised when the container image build itself fails."""

    def __init__(
        self,
        message: str,
        *,
        logs: str = "",
        log_truncated: bool = False,
        duration_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.logs = logs
        self.log_truncated = log_truncated
        self.duration_ms = duration_ms


def redact_build_logs(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Redact common secret patterns and optional explicit secret values."""
    redacted = text
    for pattern, replacement in _REDACTION_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    for secret in extra_secrets:
        if secret and len(secret) >= 6:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


@dataclass(frozen=True)
class BuildSpec:
    """Typed specification for building one Docker image from a local context."""

    context_dir: Path
    dockerfile_rel_path: str
    image_tag: str
    timeout_seconds: int = DEFAULT_BUILD_TIMEOUT_SECONDS
    max_log_bytes: int = DEFAULT_MAX_LOG_BYTES
    memory_limit_bytes: int = DEFAULT_BUILD_MEMORY_LIMIT_BYTES
    labels: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.image_tag or not _IMAGE_TAG_PATTERN.match(self.image_tag):
            raise BuildValidationError(
                "image_tag must be lowercase alphanumeric and contain only "
                "letters, digits, '.', '_', '-', '/', ':', or '@'."
            )
        if not self.dockerfile_rel_path or "\x00" in self.dockerfile_rel_path:
            raise BuildValidationError("dockerfile_rel_path must not be empty.")
        if isinstance(self.timeout_seconds, bool) or self.timeout_seconds <= 0:
            raise BuildValidationError("timeout_seconds must be greater than 0.")
        if isinstance(self.max_log_bytes, bool) or self.max_log_bytes < 1024:
            raise BuildValidationError("max_log_bytes must be at least 1024.")
        if isinstance(self.memory_limit_bytes, bool) or self.memory_limit_bytes <= 0:
            raise BuildValidationError("memory_limit_bytes must be greater than 0.")


@dataclass(frozen=True)
class BuildResult:
    """Normalized metadata returned after a successful container image build."""

    image_tag: str
    image_id: str
    image_digest: str | None
    duration_ms: int
    logs: str
    log_truncated: bool = False


@runtime_checkable
class BuildProvider(Protocol):
    """Contract implemented by local Docker and future remote build services."""

    def build_image(self, spec: BuildSpec) -> BuildResult:
        """Build a single container image from ``spec`` and return its result."""
        ...
