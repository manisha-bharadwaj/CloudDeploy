"""Tests for Phase B: quotas, deprecation, crash detection, uptime, and 5 MiB bounded log streaming."""

from __future__ import annotations

import asyncio
import io
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.requests import Request

from app.core.config import get_settings
from app.domain.deployments import DeploymentState
from app.infrastructure.database.models import (
    Build,
    Deployment,
    DeploymentEvent,
    Environment,
    EnvironmentVariable,
    Project,
)
from app.modules.builds.router import get_build_provider, get_storage_provider
from app.modules.deployments.router import (
    get_deployment_enqueuer,
    get_routing_provider,
    get_runtime_provider,
    stream_deployment_logs,
)
from app.providers.build.base import BuildResult
from app.providers.runtime.base import ContainerStatus, HealthCheckResult, ImageInfo
from app.providers.storage.local import LocalStorageProvider


def _make_zip(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries:
            zf.writestr(name, content)
    return buf.getvalue()


def test_user_quotas_enforce_project_and_deployment_limits(
    client: TestClient, register_user, tmp_path: Path, monkeypatch
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("MAX_PROJECTS_PER_USER", "1")
    monkeypatch.setenv("MAX_IN_FLIGHT_DEPLOYMENTS_PER_USER", "1")
    try:
        storage = LocalStorageProvider(tmp_path / "storage")
        builder = MagicMock()
        builder.build_image.return_value = BuildResult(
            "clouddeploy/q:b1", "sha256:1", None, 10, "ok\n"
        )
        client.app.dependency_overrides[get_storage_provider] = lambda: storage
        client.app.dependency_overrides[get_build_provider] = lambda: builder
        client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
            lambda dep_id: f"t-{dep_id}"
        )

        headers, _ = register_user()
        p1 = client.post("/api/v1/projects", json={"name": "Quota One"}, headers=headers)
        assert p1.status_code == 201
        p2 = client.post("/api/v1/projects", json={"name": "Quota Two"}, headers=headers)
        assert p2.status_code == 409
        assert "quota" in p2.json()["detail"].lower()

        env1 = client.post(
            f"/api/v1/projects/{p1.json()['id']}/environments",
            json={"name": "development"},
            headers=headers,
        ).json()
        env2 = client.post(
            f"/api/v1/projects/{p1.json()['id']}/environments",
            json={"name": "staging"},
            headers=headers,
        ).json()
        build = client.post(
            f"/api/v1/projects/{p1.json()['id']}/builds",
            files={"file": ("app.zip", _make_zip([("Dockerfile", b"FROM alpine:3.20\n")]), "application/zip")},
            headers=headers,
        ).json()

        d1 = client.post(
            f"/api/v1/projects/{p1.json()['id']}/deployments",
            json={"environment_id": env1["id"], "build_id": build["id"]},
            headers=headers,
        )
        assert d1.status_code == 202
        d2 = client.post(
            f"/api/v1/projects/{p1.json()['id']}/deployments",
            json={"environment_id": env2["id"], "build_id": build["id"]},
            headers=headers,
        )
        assert d2.status_code == 409
        assert "quota" in d2.json()["detail"].lower()
    finally:
        get_settings.cache_clear()


def test_project_deprecation_stops_active_preserves_history_and_blocks_mutations(
    client: TestClient, register_user, db_session, tmp_path: Path
) -> None:
    runtime = MagicMock()
    routing = MagicMock()
    runtime.inspect_image.return_value = ImageInfo("sha256:1", ("t",), (), 1, None)
    client.app.dependency_overrides[get_runtime_provider] = lambda: runtime
    client.app.dependency_overrides[get_routing_provider] = lambda: routing
    client.app.dependency_overrides[get_storage_provider] = lambda: LocalStorageProvider(
        tmp_path / "storage"
    )
    client.app.dependency_overrides[get_build_provider] = lambda: MagicMock()

    headers, user = register_user()
    proj = client.post("/api/v1/projects", json={"name": "Legacy App"}, headers=headers).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()

    dep = Deployment(
        id=uuid4(),
        project_id=proj["id"],
        environment_id=env["id"],
        owner_id=user["id"],
        version=1,
        status=DeploymentState.RUNNING.value,
        image_tag="clouddeploy/legacy-app:build-1",
        is_active=True,
        hostname="legacy-app.apps.localhost",
        url="http://legacy-app.apps.localhost:8081",
        routing_status="active",
        provider_metadata={"container_id": "cid-legacy-123", "route_key": "rk-legacy"},
        correlation_id="dep_legacy",
    )
    db_session.add(dep)
    db_session.commit()

    resp = client.post(f"/api/v1/projects/{proj['id']}/deprecate", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "deprecated"
    assert resp.json()["deprecated_at"] is not None

    runtime.stop_container.assert_called_once_with("cid-legacy-123")
    routing.deactivate_route.assert_called_once_with("rk-legacy")

    # History preserved!
    hist = client.get(f"/api/v1/projects/{proj['id']}/deployments", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 1
    assert hist.json()[0]["status"] == "STOPPED"
    events = client.get(f"/api/v1/deployments/{dep.id}/events", headers=headers).json()
    assert any(e["event_type"] == "PROJECT_DEPRECATED" for e in events)

    # New builds, deploys, restarts, and rollbacks are blocked (409).
    build_resp = client.post(
        f"/api/v1/projects/{proj['id']}/builds",
        files={"file": ("app.zip", _make_zip([("Dockerfile", b"FROM alpine:3.20\n")]), "application/zip")},
        headers=headers,
    )
    assert build_resp.status_code == 409
    assert (
        client.post(f"/api/v1/deployments/{dep.id}/restart", headers=headers).status_code == 409
    )
    assert (
        client.post(f"/api/v1/deployments/{dep.id}/rollback", headers=headers).status_code == 409
    )

    # Audit event recorded.
    audit = client.get("/api/v1/users/me/audit-logs", headers=headers).json()
    assert any(a["action"] == "project.deprecated" for a in audit)


def test_crash_detection_and_uptime_reporting(
    client: TestClient, register_user, db_session
) -> None:
    runtime = MagicMock()
    client.app.dependency_overrides[get_runtime_provider] = lambda: runtime

    headers, user = register_user()
    proj = client.post("/api/v1/projects", json={"name": "Crash App"}, headers=headers).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()
    dep = Deployment(
        id=uuid4(),
        project_id=proj["id"],
        environment_id=env["id"],
        owner_id=user["id"],
        version=1,
        status=DeploymentState.RUNNING.value,
        is_active=True,
        provider_metadata={"container_id": "cid-crash-1"},
        correlation_id="dep_crash",
    )
    db_session.add(dep)
    db_session.commit()

    # Running container reports uptime_seconds > 0 and crashed=False.
    started_iso = (datetime.now(timezone.utc) - timedelta(seconds=125)).isoformat().replace(
        "+00:00", "Z"
    )
    runtime.inspect_container.return_value = ContainerStatus(
        "cid-crash-1", "c", "img", "running", True, 0, 0, started_iso, None, {}
    )
    runtime.check_http_health.return_value = HealthCheckResult(
        True, 200, 4, "HTTP 200", datetime.now(timezone.utc)
    )
    ok_health = client.get(f"/api/v1/deployments/{dep.id}/health?live=true", headers=headers)
    assert ok_health.status_code == 200
    assert ok_health.json()["crashed"] is False
    assert ok_health.json()["uptime_seconds"] >= 120

    # Crashed container sets crashed=True, exit_code=137, and persists CONTAINER_CRASHED once.
    runtime.inspect_container.return_value = ContainerStatus(
        "cid-crash-1", "c", "img", "exited", False, 137, 2, started_iso, None, {}
    )
    crashed_health = client.get(f"/api/v1/deployments/{dep.id}/health?live=true", headers=headers)
    assert crashed_health.status_code == 200
    assert crashed_health.json()["crashed"] is True
    assert crashed_health.json()["exit_code"] == 137

    # Repeated poll does not duplicate CONTAINER_CRASHED.
    client.get(f"/api/v1/deployments/{dep.id}/health?live=true", headers=headers)
    crash_events = list(
        db_session.scalars(
            select(DeploymentEvent).where(
                DeploymentEvent.deployment_id == dep.id,
                DeploymentEvent.event_type == "CONTAINER_CRASHED",
            )
        ).all()
    )
    assert len(crash_events) == 1


def test_bounded_log_stream_redacts_secrets_enforces_cap_and_closes_on_disconnect(
    client: TestClient, register_user, db_session
) -> None:
    from app.core.encryption import get_secret_cipher

    headers, user = register_user()
    proj = client.post("/api/v1/projects", json={"name": "Stream App"}, headers=headers).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()

    secret = "stream-opaque-secret-424242"
    db_session.add(
        EnvironmentVariable(
            id=uuid4(),
            project_id=proj["id"],
            environment_id=env["id"],
            key="OPAQUE_KEY",
            encrypted_value=get_secret_cipher().encrypt(secret),
            is_secret=True,
        )
    )
    build = Build(
        id=uuid4(),
        project_id=proj["id"],
        owner_id=user["id"],
        source_id=f"src_{uuid4().hex[:6]}",
        source_storage_key=f"projects/{proj['id']}/sources/s.zip",
        source_filename="s.zip",
        source_size_bytes=10,
        status="succeeded",
        log_output=f"build line secret={secret}\n",
    )
    dep = Deployment(
        id=uuid4(),
        project_id=proj["id"],
        environment_id=env["id"],
        build_id=build.id,
        owner_id=user["id"],
        version=1,
        status=DeploymentState.RUNNING.value,
        provider_metadata={"container_id": "cid-stream-1"},
        correlation_id="dep_stream",
    )
    db_session.add_all([build, dep])
    db_session.commit()

    closed_flag: list[bool] = []

    class _FakeStream:
        def __init__(self, lines: list[str]) -> None:
            self._lines = lines

        def __iter__(self):
            for line in self._lines:
                yield line

        def close(self) -> None:
            closed_flag.append(True)

    runtime = MagicMock()
    runtime.stream_logs.return_value = _FakeStream(
        [f"boot token {secret}", "A" * 200, "B" * 200, "C" * 200]
    )
    client.app.dependency_overrides[get_runtime_provider] = lambda: runtime

    # 1. Verify truncation at tight byte cap + redaction + close().
    resp = client.get(
        f"/api/v1/deployments/{dep.id}/logs/stream?source=all&max_bytes=300",
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.headers["x-log-stream-max-bytes"] == "300"
    assert secret not in resp.text
    assert "[REDACTED]" in resp.text
    assert "event: truncated" in resp.text
    assert closed_flag

    # 2. Verify client disconnect stops streaming and closes the underlying runtime handle.
    closed_flag.clear()
    runtime.stream_logs.return_value = _FakeStream(["line-1", "line-2", "line-3"])
    disconnect_calls = [0]

    class _DisconnectRequest(Request):
        async def is_disconnected(self) -> bool:  # type: ignore[override]
            disconnect_calls[0] += 1
            return disconnect_calls[0] >= 2

    async def _run_disconnect() -> list[str]:
        fake_req = _DisconnectRequest({"type": "http", "method": "GET", "path": "/", "headers": []})
        from app.infrastructure.database.models import User

        owner_obj = db_session.get(User, user["id"])
        response = await stream_deployment_logs(
            dep.id,
            fake_req,
            owner_obj,
            db_session,
            runtime,
            source="runtime",
            tail=50,
            follow=False,
            max_bytes=None,
        )
        chunks: list[str] = []
        async for chunk in response.body_iterator:
            chunks.append(chunk if isinstance(chunk, str) else chunk.decode("utf-8"))
        return chunks

    emitted = asyncio.run(_run_disconnect())
    assert len(emitted) <= 1
    assert closed_flag, "Runtime log stream must be closed on client disconnect."
