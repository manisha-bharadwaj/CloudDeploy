"""Full real end-to-end local journey test (PostgreSQL + Docker + Traefik).

Uses the actual ``samples/hello-alpine-http`` sample application, encrypted
environment variables, real Docker image builds, real container execution on
``clouddeploy-apps``, real Traefik HTTP Host-header routing, rollback, stop,
restart, cross-user authorization checks, and full project deletion cleanup.
"""

from __future__ import annotations

import io
import pathlib
import time
import urllib.error
import urllib.request
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.modules.builds.router import get_build_provider, get_storage_provider
from app.modules.deployments.router import (
    get_deployment_enqueuer,
    get_routing_provider,
    get_runtime_provider,
)
from app.modules.deployments.service import execute_deployment
from app.providers.build.docker import LocalDockerBuildProvider
from app.providers.routing.traefik import TraefikFileRoutingProvider
from app.providers.runtime.base import ImageNotFoundError
from app.providers.runtime.docker import LocalDockerProvider
from app.providers.storage.local import LocalStorageProvider

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "samples" / "hello-alpine-http"
BASE_IMAGE = "alpine:3.20"


def _package_sample_zip(*, app_version: str = "v1", extra_echo_secret: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        dockerfile = (SAMPLE_DIR / "Dockerfile").read_text(encoding="utf-8")
        dockerfile = dockerfile.replace("ENV APP_VERSION=v1", f"ENV APP_VERSION={app_version}")
        if extra_echo_secret:
            # Emit APP_SECRET to stdout on container boot to verify runtime log redaction.
            dockerfile = dockerfile.replace(
                'CMD ["sh", "-c", "exec nc -lk -p \\"${PORT:-8080}\\" -e /app/handler.sh"]',
                'CMD ["sh", "-c", "echo boot_token=${APP_SECRET}; exec nc -lk -p \\"${PORT:-8080}\\" -e /app/handler.sh"]',
            )
        zf.writestr("Dockerfile", dockerfile.encode("utf-8"))
        zf.writestr("handler.sh", (SAMPLE_DIR / "handler.sh").read_bytes())
    return buf.getvalue()


def _http_get_with_host(url: str, host: str, timeout: int = 5) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"Host": host})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as error:
        return int(error.code), error.read().decode("utf-8", errors="replace").strip()


def _wait_for_route(
    traefik_url: str, host: str, expected_status: int, expected_substring: str | None = None, timeout: int = 15
) -> tuple[int, str]:
    deadline = time.monotonic() + timeout
    last = (0, "")
    while time.monotonic() < deadline:
        try:
            code, body = _http_get_with_host(f"{traefik_url}/", host, timeout=3)
            last = (code, body)
            if code == expected_status and (expected_substring is None or expected_substring in body):
                return code, body
        except Exception:
            pass
        time.sleep(0.5)
    return last


def test_real_end_to_end_local_journey(
    client: TestClient, register_user, db_session, tmp_path: pathlib.Path
) -> None:
    runtime = LocalDockerProvider()
    if not runtime.ping():
        pytest.skip("Docker Engine is not available.")
    try:
        runtime.inspect_image(BASE_IMAGE)
    except ImageNotFoundError:
        pytest.skip(f"Base image '{BASE_IMAGE}' is not cached locally.")

    settings = get_settings()
    traefik_url = f"http://127.0.0.1:{settings.traefik_http_port}"
    try:
        ping_code, _ = _http_get_with_host(f"{traefik_url}/ping", "127.0.0.1", timeout=3)
    except Exception as error:
        pytest.skip(f"Traefik is not reachable at {traefik_url}: {error}")
    if ping_code != 200:
        pytest.skip(f"Traefik ping returned HTTP {ping_code}.")

    storage = LocalStorageProvider(tmp_path / "storage")
    builder = LocalDockerBuildProvider()
    routing = TraefikFileRoutingProvider(
        pathlib.Path(settings.traefik_dynamic_dir),
        http_port=settings.traefik_http_port,
    )

    client.app.dependency_overrides[get_storage_provider] = lambda: storage
    client.app.dependency_overrides[get_build_provider] = lambda: builder
    client.app.dependency_overrides[get_runtime_provider] = lambda: runtime
    client.app.dependency_overrides[get_routing_provider] = lambda: routing
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"sync-{dep_id}"
    )

    secret_val = f"top-secret-e2e-{uuid.uuid4().hex[:8]}"
    project_id = None
    image_tags: list[str] = []

    try:
        # 1. Register User A and User B.
        headers_a, _ = register_user()
        headers_b, _ = register_user()

        # 2. Create project & production environment.
        slug = f"e2e-app-{uuid.uuid4().hex[:6]}"
        proj_resp = client.post(
            "/api/v1/projects",
            json={
                "name": f"E2E Sample {slug}",
                "slug": slug,
                "application_port": 8080,
                "health_check_path": "/health",
                "runtime_provider": "docker",
            },
            headers=headers_a,
        )
        assert proj_resp.status_code == 201, proj_resp.text
        project_id = proj_resp.json()["id"]

        env_resp = client.post(
            f"/api/v1/projects/{project_id}/environments",
            json={"name": "production"},
            headers=headers_a,
        )
        assert env_resp.status_code == 201, env_resp.text
        env_id = env_resp.json()["id"]

        # 3. Configure plain + encrypted secret environment variables.
        greeting_resp = client.post(
            f"/api/v1/environments/{env_id}/variables",
            json={"key": "APP_GREETING", "value": "hello-v1", "is_secret": False},
            headers=headers_a,
        )
        assert greeting_resp.status_code == 201
        greeting_id = greeting_resp.json()["id"]

        sec_resp = client.post(
            f"/api/v1/environments/{env_id}/variables",
            json={"key": "APP_SECRET", "value": secret_val, "is_secret": True},
            headers=headers_a,
        )
        assert sec_resp.status_code == 201
        assert secret_val not in sec_resp.text

        # 4. Upload & build v1 sample ZIP.
        b1_resp = client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={"file": ("sample-v1.zip", _package_sample_zip(app_version="v1"), "application/zip")},
            headers=headers_a,
        )
        assert b1_resp.status_code == 201, b1_resp.text
        b1 = b1_resp.json()
        assert b1["status"] == "succeeded", b1["error_summary"]
        image_tags.append(b1["image_tag"])

        # 5. Queue & execute v1 deployment.
        d1_req = client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": b1["id"]},
            headers=headers_a,
        )
        assert d1_req.status_code == 202, d1_req.text
        d1_id = d1_req.json()["id"]

        executed_1 = execute_deployment(
            db_session,
            uuid.UUID(d1_id),
            storage=storage,
            builder=builder,
            runtime=runtime,
            routing=routing,
            base_domain=settings.routing_base_domain,
            traefik_http_port=settings.traefik_http_port,
            health_check_attempts=8,
            health_check_interval_seconds=0.5,
            health_check_timeout_seconds=5,
        )
        assert executed_1 is not None and executed_1.status == "RUNNING", executed_1.error_summary if executed_1 else None
        hostname = executed_1.hostname
        assert hostname is not None

        # 6. Verify real HTTP traffic through Traefik hits v1 with env var injection.
        code, body = _wait_for_route(traefik_url, hostname, 200, "version=v1")
        assert code == 200, body
        assert "greeting=hello-v1" in body
        assert "secret_set=yes" in body
        assert secret_val not in body

        # 7. Inspect history, events, health, metrics, routes.
        assert client.get(f"/api/v1/projects/{project_id}/deployments", headers=headers_a).status_code == 200
        assert client.get(f"/api/v1/deployments/{d1_id}/events", headers=headers_a).status_code == 200
        health = client.get(f"/api/v1/deployments/{d1_id}/health", headers=headers_a)
        assert health.status_code == 200 and health.json()["container_running"] is True
        metrics = client.get(f"/api/v1/deployments/{d1_id}/metrics", headers=headers_a)
        assert metrics.status_code == 200 and metrics.json()["latest"] is not None
        routes = client.get(f"/api/v1/projects/{project_id}/routes", headers=headers_a)
        assert routes.status_code == 200 and len(routes.json()) == 1

        # 8. Update env var, upload v2 (prints secret to stdout), deploy v2, verify redaction.
        assert client.patch(
            f"/api/v1/environment-variables/{greeting_id}",
            json={"value": "hello-v2"},
            headers=headers_a,
        ).status_code == 200

        b2_resp = client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={
                "file": (
                    "sample-v2.zip",
                    _package_sample_zip(app_version="v2", extra_echo_secret=True),
                    "application/zip",
                )
            },
            headers=headers_a,
        )
        assert b2_resp.status_code == 201
        b2 = b2_resp.json()
        assert b2["status"] == "succeeded", b2["error_summary"]
        image_tags.append(b2["image_tag"])

        d2_req = client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": b2["id"]},
            headers=headers_a,
        )
        assert d2_req.status_code == 202
        d2_id = d2_req.json()["id"]

        executed_2 = execute_deployment(
            db_session,
            uuid.UUID(d2_id),
            storage=storage,
            builder=builder,
            runtime=runtime,
            routing=routing,
            base_domain=settings.routing_base_domain,
            traefik_http_port=settings.traefik_http_port,
            health_check_attempts=8,
            health_check_interval_seconds=0.5,
            health_check_timeout_seconds=5,
        )
        assert executed_2 is not None and executed_2.status == "RUNNING"

        code2, body2 = _wait_for_route(traefik_url, hostname, 200, "version=v2")
        assert code2 == 200 and "greeting=hello-v2" in body2

        logs2 = client.get(f"/api/v1/deployments/{d2_id}/logs?source=runtime", headers=headers_a)
        assert logs2.status_code == 200
        assert secret_val not in logs2.text
        assert "[REDACTED]" in logs2.text

        # 9. Roll back to v1 without rebuilding and verify Traefik switches back.
        rb_req = client.post(
            f"/api/v1/deployments/{d1_id}/rollback", headers=headers_a
        )
        assert rb_req.status_code == 202, rb_req.text
        rb_id = rb_req.json()["id"]

        executed_rb = execute_deployment(
            db_session,
            uuid.UUID(rb_id),
            storage=storage,
            builder=builder,
            runtime=runtime,
            routing=routing,
            base_domain=settings.routing_base_domain,
            traefik_http_port=settings.traefik_http_port,
            health_check_attempts=8,
            health_check_interval_seconds=0.5,
            health_check_timeout_seconds=5,
        )
        assert executed_rb is not None and executed_rb.status == "RUNNING"
        code_rb, body_rb = _wait_for_route(traefik_url, hostname, 200, "version=v1")
        assert code_rb == 200 and "greeting=hello-v2" in body_rb

        # 10. Stop (route -> 404) and restart (route -> 200).
        stop_resp = client.post(f"/api/v1/deployments/{rb_id}/stop", headers=headers_a)
        assert stop_resp.status_code == 200
        code_stopped, _ = _wait_for_route(traefik_url, hostname, 404)
        assert code_stopped == 404

        restart_resp = client.post(f"/api/v1/deployments/{rb_id}/restart", headers=headers_a)
        assert restart_resp.status_code == 200
        code_restarted, body_restarted = _wait_for_route(traefik_url, hostname, 200, "version=v1")
        assert code_restarted == 200 and "version=v1" in body_restarted

        # 11. Cross-user isolation checks.
        for path in (
            f"/api/v1/projects/{project_id}",
            f"/api/v1/projects/{project_id}/builds",
            f"/api/v1/projects/{project_id}/deployments",
            f"/api/v1/projects/{project_id}/routes",
            f"/api/v1/environments/{env_id}/variables",
            f"/api/v1/deployments/{rb_id}/logs",
            f"/api/v1/deployments/{rb_id}/health",
            f"/api/v1/deployments/{rb_id}/metrics",
        ):
            assert client.get(path, headers=headers_b).status_code == 404, path

        # 12. Delete project and verify route, archives, and images are cleaned up.
        del_resp = client.delete(f"/api/v1/projects/{project_id}", headers=headers_a)
        assert del_resp.status_code == 204
        project_id = None

        code_gone, _ = _wait_for_route(traefik_url, hostname, 404)
        assert code_gone == 404
        assert list(storage.root_dir.rglob("*.zip")) == []
        for tag in image_tags:
            with pytest.raises(ImageNotFoundError):
                runtime.inspect_image(tag)
        image_tags.clear()
    finally:
        for tag in image_tags:
            try:
                runtime.remove_image(tag, force=True)
            except Exception:
                pass
