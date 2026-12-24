"""Unit tests for RoutingProvider contract, hostname validation, and Traefik adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.providers.routing import (
    RouteSpec,
    RoutingProvider,
    RoutingValidationError,
    build_application_url,
    generate_hostname,
    validate_hostname,
)
from app.providers.routing.traefik import TraefikFileRoutingProvider


def test_generate_hostname_and_collision_resistance() -> None:
    assert (
        generate_hostname("portfolio", "production", "apps.localhost")
        == "portfolio.apps.localhost"
    )
    assert (
        generate_hostname("portfolio", "staging", "apps.localhost")
        == "portfolio-staging.apps.localhost"
    )

    long_slug = "a" * 60
    h1 = generate_hostname(
        long_slug, "staging", "apps.localhost", collision_seed="project-1:staging"
    )
    h2 = generate_hostname(
        long_slug, "staging", "apps.localhost", collision_seed="project-2:staging"
    )
    assert h1 != h2
    assert len(h1.split(".")[0]) <= 63
    assert len(h2.split(".")[0]) <= 63


@pytest.mark.parametrize(
    "bad_host",
    [
        "",
        "nodot",
        "*.apps.localhost",
        "evil`.apps.localhost",
        "evil' OR 1=1.apps.localhost",
        "evil\nHost(`x`).apps.localhost",
        "http://portfolio.apps.localhost",
        "-bad.apps.localhost",
        "bad-.apps.localhost",
        "has space.apps.localhost",
        "a" * 64 + ".apps.localhost",
    ],
)
def test_validate_hostname_rejects_injection_and_malformed_values(
    bad_host: str,
) -> None:
    with pytest.raises(RoutingValidationError):
        validate_hostname(bad_host)


def test_build_application_url_uses_http_only() -> None:
    assert build_application_url("app.apps.localhost", 8081) == "http://app.apps.localhost:8081"
    assert build_application_url("app.apps.localhost", 80) == "http://app.apps.localhost"


def test_route_spec_rejects_unsafe_route_keys_and_targets() -> None:
    with pytest.raises(RoutingValidationError):
        RouteSpec(
            route_key="../escape",
            hostname="app.apps.localhost",
            target_host="cd-app",
            target_port=8000,
        )
    with pytest.raises(RoutingValidationError):
        RouteSpec(
            route_key="valid-key",
            hostname="app.apps.localhost",
            target_host="cd-app; rm -rf /",
            target_port=8000,
        )
    with pytest.raises(RoutingValidationError):
        RouteSpec(
            route_key="valid-key",
            hostname="app.apps.localhost",
            target_host="cd-app",
            target_port=0,
        )


def test_traefik_file_routing_provider_lifecycle(tmp_path: Path) -> None:
    dynamic_dir = tmp_path / "dynamic"
    provider = TraefikFileRoutingProvider(dynamic_dir, http_port=8081)
    assert isinstance(provider, RoutingProvider)

    spec_v1 = RouteSpec(
        route_key="demo-production",
        hostname="demo.apps.localhost",
        target_host="cd-demo-v1",
        target_port=8000,
    )
    status = provider.activate_route(spec_v1)
    assert status.active is True
    assert status.url == "http://demo.apps.localhost:8081"
    assert status.target_url == "http://cd-demo-v1:8000"

    route_file = dynamic_dir / "demo-production.yml"
    assert route_file.is_file()
    parsed = json.loads(route_file.read_text(encoding="utf-8"))
    routers = parsed["http"]["routers"]
    services = parsed["http"]["services"]
    router_cfg = next(iter(routers.values()))
    service_cfg = next(iter(services.values()))
    assert router_cfg["rule"] == "Host(`demo.apps.localhost`)"
    assert router_cfg["entryPoints"] == ["web"]
    assert service_cfg["loadBalancer"]["servers"] == [{"url": "http://cd-demo-v1:8000"}]

    # Updating swaps target atomically.
    provider.activate_route(
        RouteSpec(
            route_key="demo-production",
            hostname="demo.apps.localhost",
            target_host="cd-demo-v2",
            target_port=8080,
        )
    )
    fetched = provider.get_route("demo-production")
    assert fetched is not None
    assert fetched.target_url == "http://cd-demo-v2:8080"
    assert len(provider.list_routes()) == 1

    # Deactivating is idempotent.
    provider.deactivate_route("demo-production")
    assert provider.get_route("demo-production") is None
    assert provider.list_routes() == []
    provider.deactivate_route("demo-production")
