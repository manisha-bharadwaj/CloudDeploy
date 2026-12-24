"""Provider-neutral contract for reverse-proxy routing and generated URLs.

Pure domain module: no FastAPI, SQLAlchemy, Docker SDK, boto3, or queue imports
(see ADR-002 and ADR-003).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

_LABEL_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_ROUTE_KEY_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
_TARGET_HOST_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,252}$")
_MAX_HOSTNAME_LENGTH = 253
_MAX_LABEL_LENGTH = 63


class RoutingError(Exception):
    """Base error raised by routing providers."""


class RoutingValidationError(RoutingError):
    """Raised when a hostname, route key, or target specification is invalid."""


class RouteNotFoundError(RoutingError):
    """Raised when a referenced route does not exist."""


def validate_hostname(hostname: str) -> str:
    """Validate and return a strict lowercase RFC 1123 hostname."""
    if not hostname or not isinstance(hostname, str):
        raise RoutingValidationError("Hostname must be a non-empty string.")
    if any(ch in hostname for ch in ("\x00", "\r", "\n", " ", "\t", "`", "'", '"', "/", "\\", "*", "?")):
        raise RoutingValidationError(f"Hostname '{hostname}' contains disallowed characters.")
    normalized = hostname.strip().lower().rstrip(".")
    if not normalized or len(normalized) > _MAX_HOSTNAME_LENGTH or "." not in normalized:
        raise RoutingValidationError(f"Hostname '{hostname}' is not a valid domain name.")
    labels = normalized.split(".")
    for label in labels:
        if not label or len(label) > _MAX_LABEL_LENGTH or not _LABEL_PATTERN.match(label):
            raise RoutingValidationError(
                f"Hostname label '{label}' must contain only lowercase letters, digits, and hyphens."
            )
    return normalized


def validate_route_key(route_key: str) -> str:
    """Validate a safe route identifier usable as a filename stem."""
    if not route_key or ".." in route_key or not _ROUTE_KEY_PATTERN.match(route_key):
        raise RoutingValidationError(
            "route_key must start with an alphanumeric character and contain only "
            "letters, digits, '.', '_', or '-' (no '..')."
        )
    return route_key


def generate_hostname(
    project_slug: str,
    environment_name: str,
    base_domain: str,
    *,
    collision_seed: str = "",
) -> str:
    """Generate a deterministic, DNS-safe, collision-resistant hostname.

    - ``production`` -> ``<slug>.<base_domain>``
    - other environments -> ``<slug>-<env>.<base_domain>``
    When the combined label exceeds 63 characters, appends a short SHA-256
    digest suffix derived from ``collision_seed`` (or ``slug:env``).
    """
    slug = re.sub(r"[^a-z0-9-]+", "-", project_slug.strip().lower()).strip("-")
    env = re.sub(r"[^a-z0-9-]+", "-", environment_name.strip().lower()).strip("-")
    domain = validate_hostname(base_domain)

    if not slug:
        raise RoutingValidationError("Project slug must contain letters or digits.")
    if not env:
        raise RoutingValidationError("Environment name must contain letters or digits.")

    raw_label = slug if env == "production" else f"{slug}-{env}"
    if len(raw_label) > _MAX_LABEL_LENGTH:
        seed = collision_seed or f"{slug}:{env}"
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6]
        prefix = raw_label[: _MAX_LABEL_LENGTH - 7].rstrip("-")
        raw_label = f"{prefix}-{digest}"

    return validate_hostname(f"{raw_label}.{domain}")


def build_application_url(hostname: str, http_port: int = 8081) -> str:
    """Build the local HTTP URL for a generated hostname.

    Local mode intentionally uses HTTP only; HTTPS requires a public domain and
    valid TLS certificates (documented in ``docs/networking-and-routing.md``).
    """
    clean_host = validate_hostname(hostname)
    if isinstance(http_port, bool) or not (1 <= http_port <= 65535):
        raise RoutingValidationError("http_port must be between 1 and 65535.")
    if http_port == 80:
        return f"http://{clean_host}"
    return f"http://{clean_host}:{http_port}"


@dataclass(frozen=True)
class RouteSpec:
    """Typed specification for routing a generated hostname to one container."""

    route_key: str
    hostname: str
    target_host: str
    target_port: int

    def __post_init__(self) -> None:
        validate_route_key(self.route_key)
        normalized_host = validate_hostname(self.hostname)
        object.__setattr__(self, "hostname", normalized_host)
        if not self.target_host or not _TARGET_HOST_PATTERN.match(self.target_host):
            raise RoutingValidationError(
                "target_host must be a valid container name, hostname, or IP address."
            )
        if isinstance(self.target_port, bool) or not (1 <= self.target_port <= 65535):
            raise RoutingValidationError("target_port must be between 1 and 65535.")


@dataclass(frozen=True)
class RouteStatus:
    """Normalized status for an active or configured route."""

    route_key: str
    hostname: str
    url: str
    target_url: str
    active: bool
    provider: str = "traefik"


@runtime_checkable
class RoutingProvider(Protocol):
    """Contract implemented by local Traefik and future routing adapters."""

    def activate_route(self, spec: RouteSpec) -> RouteStatus:
        """Create or atomically update a route pointing to ``spec``."""
        ...

    def deactivate_route(self, route_key: str) -> None:
        """Remove a route by key. Safe and idempotent if already absent."""
        ...

    def get_route(self, route_key: str) -> RouteStatus | None:
        """Return the active route for ``route_key``, or None if absent."""
        ...

    def list_routes(self) -> list[RouteStatus]:
        """Return all managed routes currently configured."""
        ...
