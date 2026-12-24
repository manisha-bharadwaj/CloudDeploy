"""Real Docker + Traefik integration tests for Steps 8 and 9.

Runs two isolated busybox httpd containers on the ``clouddeploy-apps`` bridge
network with zero exposed host ports, verifies live HTTP health checks and
container resource stats, and tests real Traefik Host-header routing, route
switching, and route removal.
"""

from __future__ import annotations

import pathlib
import time
import urllib.error
import urllib.request
import uuid

import pytest

from app.core.config import get_settings
from app.providers.routing import RouteSpec
from app.providers.routing.traefik import TraefikFileRoutingProvider
from app.providers.runtime import ContainerSpec, ImageNotFoundError
from app.providers.runtime.docker import LocalDockerProvider

BASE_IMAGE = "alpine:3.20"
NETWORK_NAME = "clouddeploy-apps"


def _http_get_with_host(url: str, host_header: str, timeout: int = 5) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"Host": host_header})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as error:
        return int(error.code), error.read().decode("utf-8", errors="replace").strip()


def _wait_for_traefik_route(
    traefik_url: str, hostname: str, expected_body: str, timeout_seconds: int = 15
) -> tuple[int, str]:
    deadline = time.monotonic() + timeout_seconds
    last: tuple[int, str] = (0, "")
    while time.monotonic() < deadline:
        try:
            code, body = _http_get_with_host(f"{traefik_url}/", hostname, timeout=3)
            last = (code, body)
            if code == 200 and expected_body in body:
                return code, body
        except Exception:
            pass
        time.sleep(0.5)
    return last


def test_real_docker_health_stats_and_traefik_routing() -> None:
    runtime = LocalDockerProvider()
    if not runtime.ping():
        pytest.skip("Docker Engine is not available.")
    try:
        runtime.inspect_image(BASE_IMAGE)
    except ImageNotFoundError:
        pytest.skip(f"Base image '{BASE_IMAGE}' is not present locally.")

    settings = get_settings()
    runtime.ensure_network(NETWORK_NAME)

    suffix = uuid.uuid4().hex[:6]
    name_a = f"cd-it-a-{suffix}"
    name_b = f"cd-it-b-{suffix}"
    route_key_a = f"it-a-{suffix}"
    route_key_b = f"it-b-{suffix}"
    host_a = f"it-a-{suffix}.{settings.routing_base_domain}"
    host_b = f"it-b-{suffix}.{settings.routing_base_domain}"

    routing = TraefikFileRoutingProvider(
        pathlib.Path(settings.traefik_dynamic_dir),
        http_port=settings.traefik_http_port,
    )
    traefik_url = f"http://127.0.0.1:{settings.traefik_http_port}"

    container_ids: list[str] = []
    try:
        for cname, body in ((name_a, "hello-app-a"), (name_b, "hello-app-b")):
            body_len = len(body)
            cid = runtime.create_container(
                ContainerSpec(
                    name=cname,
                    image=BASE_IMAGE,
                    container_port=8080,
                    network_name=NETWORK_NAME,
                    command=(
                        "sh",
                        "-c",
                        "while true; do "
                        f"printf 'HTTP/1.1 200 OK\\r\\nContent-Type: text/plain\\r\\nContent-Length: {body_len}\\r\\nConnection: close\\r\\n\\r\\n{body}' "
                        "| nc -l -p 8080 >/dev/null 2>&1; "
                        "done",
                    ),
                )
            )
            container_ids.append(cid)
            runtime.start_container(cid)

        # Wait briefly and verify real in-container HTTP health check & stats.
        health_a = runtime.check_http_health(container_ids[0], 8080, "/health", timeout_seconds=5)
        for _ in range(5):
            if health_a.healthy:
                break
            time.sleep(0.4)
            health_a = runtime.check_http_health(container_ids[0], 8080, "/health", timeout_seconds=5)
        assert health_a.healthy is True, health_a.detail
        assert health_a.status_code == 200

        stats_a = runtime.get_container_stats(container_ids[0])
        assert stats_a.memory_usage_bytes is not None
        assert stats_a.memory_limit_bytes is not None

        # Verify Traefik ping before testing reverse-proxy routing.
        try:
            ping_code, _ = _http_get_with_host(f"{traefik_url}/ping", "127.0.0.1", timeout=3)
        except Exception as error:
            pytest.skip(
                f"Docker health/stats passed, but Traefik is not reachable at {traefik_url}: {error}"
            )
        if ping_code != 200:
            pytest.skip(f"Traefik ping returned HTTP {ping_code} at {traefik_url}.")

        # Activate two distinct routes and verify isolation.
        routing.activate_route(
            RouteSpec(route_key=route_key_a, hostname=host_a, target_host=name_a, target_port=8080)
        )
        routing.activate_route(
            RouteSpec(route_key=route_key_b, hostname=host_b, target_host=name_b, target_port=8080)
        )

        code_a, body_a = _wait_for_traefik_route(traefik_url, host_a, "hello-app-a")
        code_b, body_b = _wait_for_traefik_route(traefik_url, host_b, "hello-app-b")
        assert code_a == 200 and body_a == "hello-app-a"
        assert code_b == 200 and body_b == "hello-app-b"

        # Switch route A to point at container B and verify traffic moves.
        routing.activate_route(
            RouteSpec(route_key=route_key_a, hostname=host_a, target_host=name_b, target_port=8080)
        )
        code_sw, body_sw = _wait_for_traefik_route(traefik_url, host_a, "hello-app-b")
        assert code_sw == 200 and body_sw == "hello-app-b"

        # Deactivate route A and verify Traefik stops routing it (404).
        routing.deactivate_route(route_key_a)
        code_gone = 200
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            code_gone, _ = _http_get_with_host(f"{traefik_url}/", host_a, timeout=3)
            if code_gone == 404:
                break
            time.sleep(0.5)
        assert code_gone == 404
    finally:
        routing.deactivate_route(route_key_a)
        routing.deactivate_route(route_key_b)
        for cid in container_ids:
            try:
                runtime.remove_container(cid, force=True)
            except Exception:
                pass
