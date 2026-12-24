"""Local Traefik file-provider implementation of the RoutingProvider contract.

Each route is stored as an atomic JSON-formatted ``.yml`` file (valid YAML 1.2
subset) inside Traefik's watched dynamic configuration directory. Using strict
JSON serialization prevents YAML and Traefik rule injection. No Docker socket
is exposed to Traefik or application containers.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from app.providers.routing.base import (
    RouteSpec,
    RouteStatus,
    RoutingError,
    RoutingValidationError,
    build_application_url,
    validate_route_key,
)

logger = logging.getLogger(__name__)

_SAFE_ID_PATTERN = re.compile(r"[^a-zA-Z0-9-]+")
_HOST_RULE_PATTERN = re.compile(r"^Host\(`([^`]+)`\)$")


def _identifier_for(route_key: str) -> str:
    return _SAFE_ID_PATTERN.sub("-", route_key).strip("-").lower()


class TraefikFileRoutingProvider:
    """Manage Traefik v3 dynamic HTTP routes using watched files on disk."""

    def __init__(self, dynamic_dir: Path | str, *, http_port: int = 8081) -> None:
        if isinstance(http_port, bool) or not (1 <= http_port <= 65535):
            raise RoutingValidationError("http_port must be between 1 and 65535.")
        self._dynamic_dir = Path(dynamic_dir).expanduser().resolve()
        self._http_port = http_port

    @property
    def dynamic_dir(self) -> Path:
        return self._dynamic_dir

    @property
    def http_port(self) -> int:
        return self._http_port

    def _route_path(self, route_key: str) -> Path:
        safe_key = validate_route_key(route_key)
        candidate = self._dynamic_dir / f"{safe_key}.yml"
        if candidate.is_symlink():
            raise RoutingValidationError("Route configuration file must not be a symlink.")
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self._dynamic_dir)
        except ValueError as error:
            raise RoutingValidationError(
                "Resolved route file path escapes Traefik dynamic directory."
            ) from error
        return resolved

    def _render_config(self, spec: RouteSpec) -> dict[str, Any]:
        ident = _identifier_for(spec.route_key)
        router_name = f"cd-router-{ident}"
        service_name = f"cd-service-{ident}"
        target_url = f"http://{spec.target_host}:{spec.target_port}"
        return {
            "http": {
                "routers": {
                    router_name: {
                        "rule": f"Host(`{spec.hostname}`)",
                        "entryPoints": ["web"],
                        "service": service_name,
                    }
                },
                "services": {
                    service_name: {
                        "loadBalancer": {
                            "passHostHeader": True,
                            "servers": [{"url": target_url}],
                        }
                    }
                },
            }
        }

    def _parse_route_file(self, path: Path) -> RouteStatus | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        http_cfg = data.get("http") or {}
        routers = http_cfg.get("routers") or {}
        services = http_cfg.get("services") or {}
        if not routers or not services:
            return None
        router_cfg = next(iter(routers.values()), {})
        service_cfg = next(iter(services.values()), {})
        rule = str(router_cfg.get("rule", ""))
        match = _HOST_RULE_PATTERN.match(rule)
        if not match:
            return None
        hostname = match.group(1)
        servers = (service_cfg.get("loadBalancer") or {}).get("servers") or []
        target_url = str(servers[0].get("url", "")) if servers else ""
        route_key = path.stem
        return RouteStatus(
            route_key=route_key,
            hostname=hostname,
            url=build_application_url(hostname, self._http_port),
            target_url=target_url,
            active=True,
            provider="traefik",
        )

    def activate_route(self, spec: RouteSpec) -> RouteStatus:
        self._dynamic_dir.mkdir(parents=True, exist_ok=True)
        target_path = self._route_path(spec.route_key)
        payload = json.dumps(self._render_config(spec), indent=2) + "\n"

        fd, tmp_name = tempfile.mkstemp(
            prefix=f".route-{spec.route_key}-", suffix=".tmp", dir=self._dynamic_dir
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, target_path)
            # Ensure Traefik container (which may run as non-root) can read the file.
            try:
                os.chmod(target_path, 0o644)
            except OSError:
                pass
        except OSError as error:
            tmp_path.unlink(missing_ok=True)
            raise RoutingError(
                f"Failed to write Traefik route '{spec.route_key}': {error}"
            ) from error

        target_url = f"http://{spec.target_host}:{spec.target_port}"
        url = build_application_url(spec.hostname, self._http_port)
        logger.info(
            "Activated Traefik route",
            extra={
                "route_key": spec.route_key,
                "hostname": spec.hostname,
                "target_url": target_url,
            },
        )
        return RouteStatus(
            route_key=spec.route_key,
            hostname=spec.hostname,
            url=url,
            target_url=target_url,
            active=True,
            provider="traefik",
        )

    def deactivate_route(self, route_key: str) -> None:
        target_path = self._route_path(route_key)
        if not target_path.exists():
            return
        try:
            target_path.unlink()
            logger.info("Deactivated Traefik route", extra={"route_key": route_key})
        except OSError as error:
            raise RoutingError(
                f"Failed to remove Traefik route '{route_key}': {error}"
            ) from error

    def get_route(self, route_key: str) -> RouteStatus | None:
        target_path = self._route_path(route_key)
        if not target_path.is_file():
            return None
        return self._parse_route_file(target_path)

    def list_routes(self) -> list[RouteStatus]:
        if not self._dynamic_dir.is_dir():
            return []
        routes: list[RouteStatus] = []
        for entry in sorted(self._dynamic_dir.glob("*.yml")):
            if entry.is_symlink() or not entry.is_file():
                continue
            parsed = self._parse_route_file(entry)
            if parsed is not None:
                routes.append(parsed)
        return routes
