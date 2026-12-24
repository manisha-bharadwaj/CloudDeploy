"""PostgreSQL-backed API and orchestration tests for Steps 8 and 9."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

from sqlalchemy import select

from app.infrastructure.database.models import (
    Build,
    Deployment,
    Domain,
    HealthCheck,
    MetricSample,
)
from app.modules.deployments.cleanup import cleanup_retention_and_images
from app.modules.deployments.router import (
    get_deployment_enqueuer,
    get_routing_provider,
    get_runtime_provider,
)
from app.modules.deployments.service import execute_deployment
from app.providers.routing.traefik import TraefikFileRoutingProvider
from app.providers.runtime.base import (
    ContainerMetrics,
    ContainerStatus,
    HealthCheckResult,
    ImageInfo,
    ImageNotFoundError,
)
from app.providers.storage.local import LocalStorageProvider


def _seed_project_env_build(
    client,
    headers,
    db_session,
    *,
    name: str = "Web App",
    env_name: str = "production",
    tag: str = "clouddeploy/web-app:build-001",
    log_output: str = "build ok\nSECRET_KEY=top-secret-build-value\n",
) -> tuple[str, str, str]:
    project_resp = client.post(
        "/api/v1/projects", json={"name": name}, headers=headers
    )
    assert project_resp.status_code == 201, project_resp.text
    project_id = project_resp.json()["id"]

    env_resp = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": env_name},
        headers=headers,
    )
    assert env_resp.status_code == 201, env_resp.text
    env_id = env_resp.json()["id"]

    owner_id = UUID(client.get("/api/v1/users/me", headers=headers).json()["id"])
    build = Build(
        project_id=UUID(project_id),
        owner_id=owner_id,
        source_id=f"src_{UUID(project_id).hex[:12]}_{tag[-3:]}",
        source_storage_key=f"projects/{project_id}/sources/{tag[-3:]}.zip",
        source_filename="app.zip",
        source_size_bytes=128,
        dockerfile_path="Dockerfile",
        status="succeeded",
        image_repository="clouddeploy/web-app",
        image_tag=tag,
        image_id=f"sha256:{tag[-3:]}",
        image_digest=f"clouddeploy/web-app@sha256:{tag[-3:]}",
        log_output=log_output,
    )
    db_session.add(build)
    db_session.commit()
    db_session.refresh(build)
    return project_id, env_id, str(build.id)


def _mock_runtime(
    container_id: str = "cid-1",
    *,
    healthy: bool = True,
    running: bool = True,
    logs: list[str] | None = None,
) -> MagicMock:
    runtime = MagicMock()
    runtime.ensure_network.return_value = "net-1"
    runtime.inspect_image.return_value = ImageInfo(
        image_id="sha256:img",
        tags=("clouddeploy/web-app:build-001",),
        repo_digests=("clouddeploy/web-app@sha256:img",),
        size_bytes=1024,
        created=None,
    )
    runtime.create_container.return_value = container_id
    runtime.inspect_container.return_value = ContainerStatus(
        container_id=container_id,
        name=f"cd-{container_id}",
        image="clouddeploy/web-app:build-001",
        state="running" if running else "exited",
        running=running,
        exit_code=0 if running else 1,
        restart_count=2,
        started_at="2026-12-24T00:00:00Z",
        finished_at=None,
    )
    runtime.check_http_health.return_value = HealthCheckResult(
        healthy=healthy,
        status_code=200 if healthy else 503,
        latency_ms=15,
        detail="HTTP 200" if healthy else "HTTP 503",
        checked_at=datetime.now(timezone.utc),
    )
    runtime.get_container_stats.return_value = ContainerMetrics(
        cpu_percent=4.2,
        memory_usage_bytes=40 * 1024 * 1024,
        memory_limit_bytes=256 * 1024 * 1024,
        memory_percent=15.63,
        pids=5,
        network_rx_bytes=512,
        network_tx_bytes=1024,
        collected_at=datetime.now(timezone.utc),
    )
    runtime.get_logs.return_value = logs or [
        "server started on :8000",
        "API_TOKEN=runtime-secret-token-value",
    ]
    return runtime


def _wire_overrides(client, runtime, routing) -> None:
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"task-{dep_id}"
    )
    client.app.dependency_overrides[get_runtime_provider] = lambda: runtime
    client.app.dependency_overrides[get_routing_provider] = lambda: routing


def test_health_gated_routing_rollback_stop_restart_and_delete(
    client, register_user, db_session, tmp_path: Path
) -> None:
    routing = TraefikFileRoutingProvider(tmp_path / "dynamic", http_port=8081)
    runtime_v1 = _mock_runtime(container_id="cid-v1", healthy=True)
    _wire_overrides(client, runtime_v1, routing)
    storage = LocalStorageProvider(tmp_path / "storage")

    headers, _ = register_user()
    project_id, env_id, build_v1_id = _seed_project_env_build(
        client, headers, db_session, tag="clouddeploy/web-app:build-001"
    )
    build_v2 = Build(
        project_id=UUID(project_id),
        owner_id=UUID(client.get("/api/v1/users/me", headers=headers).json()["id"]),
        source_id="src_v2",
        source_storage_key=f"projects/{project_id}/sources/v2.zip",
        source_filename="v2.zip",
        source_size_bytes=128,
        dockerfile_path="Dockerfile",
        status="succeeded",
        image_repository="clouddeploy/web-app",
        image_tag="clouddeploy/web-app:build-002",
        image_id="sha256:v2",
        image_digest="clouddeploy/web-app@sha256:v2",
    )
    db_session.add(build_v2)
    db_session.commit()

    # Deploy v1 -> healthy -> route activated.
    v1_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_v1_id},
            headers=headers,
        ).json()["id"]
    )
    dep_v1 = execute_deployment(
        db_session,
        v1_id,
        storage=storage,
        builder=MagicMock(),
        runtime=runtime_v1,
        routing=routing,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )
    assert dep_v1.status == "RUNNING"
    assert dep_v1.hostname == "web-app.apps.localhost"
    assert dep_v1.url == "http://web-app.apps.localhost:8081"
    assert dep_v1.routing_status == "active"
    assert len(routing.list_routes()) == 1

    # Deploy unhealthy v2 -> FAILED, route stays pointing at healthy v1!
    v2_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": str(build_v2.id)},
            headers=headers,
        ).json()["id"]
    )
    runtime_bad = _mock_runtime(container_id="cid-v2-bad", healthy=False)
    dep_v2_bad = execute_deployment(
        db_session,
        v2_id,
        storage=storage,
        builder=MagicMock(),
        runtime=runtime_bad,
        routing=routing,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )
    assert dep_v2_bad.status == "FAILED"
    assert dep_v2_bad.routing_status == "inactive"
    runtime_bad.remove_container.assert_called_once_with("cid-v2-bad", force=True)
    active_route = routing.list_routes()[0]
    assert "cid-v2-bad" not in active_route.target_url
    db_session.refresh(dep_v1)
    assert dep_v1.status == "RUNNING"
    assert dep_v1.is_active is True

    # Deploy healthy v3 -> replaces v1 and switches route.
    v3_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": str(build_v2.id)},
            headers=headers,
        ).json()["id"]
    )
    runtime_v3 = _mock_runtime(container_id="cid-v3", healthy=True)
    dep_v3 = execute_deployment(
        db_session,
        v3_id,
        storage=storage,
        builder=MagicMock(),
        runtime=runtime_v3,
        routing=routing,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )
    assert dep_v3.status == "RUNNING"
    assert dep_v3.is_active is True
    db_session.refresh(dep_v1)
    assert dep_v1.status == "STOPPED"
    assert dep_v1.is_active is False

    # Rollback to v1 succeeds without rebuilding source.
    _wire_overrides(client, runtime_v3, routing)
    rb_resp = client.post(f"/api/v1/deployments/{v1_id}/rollback", headers=headers)
    assert rb_resp.status_code == 202, rb_resp.text
    rb_id = UUID(rb_resp.json()["id"])
    assert rb_resp.json()["rollback_from_deployment_id"] == str(v1_id)

    runtime_rb = _mock_runtime(container_id="cid-v4-rb", healthy=True)
    dep_rb = execute_deployment(
        db_session,
        rb_id,
        storage=storage,
        builder=MagicMock(),
        runtime=runtime_rb,
        routing=routing,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )
    assert dep_rb.status == "RUNNING"
    assert dep_rb.image_tag == "clouddeploy/web-app:build-001"
    assert any(
        ev.event_type == "ROLLBACK_COMPLETED" for ev in dep_rb.events
    )

    # Rollback fails with 409 when target image is missing.
    missing_runtime = _mock_runtime()
    missing_runtime.inspect_image.side_effect = ImageNotFoundError("gone")
    _wire_overrides(client, missing_runtime, routing)
    rb_missing = client.post(f"/api/v1/deployments/{v3_id}/rollback", headers=headers)
    assert rb_missing.status_code == 409

    # Stop removes route; restart restores route; delete removes container & route.
    _wire_overrides(client, runtime_rb, routing)
    stopped = client.post(f"/api/v1/deployments/{rb_id}/stop", headers=headers)
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "STOPPED"
    assert stopped.json()["routing_status"] == "removed"
    assert routing.list_routes() == []

    restarted = client.post(f"/api/v1/deployments/{rb_id}/restart", headers=headers)
    assert restarted.status_code == 200
    assert restarted.json()["status"] == "RUNNING"
    assert restarted.json()["routing_status"] == "active"
    assert len(routing.list_routes()) == 1

    deleted = client.delete(f"/api/v1/deployments/{rb_id}", headers=headers)
    assert deleted.status_code == 204
    assert routing.list_routes() == []


def test_logs_health_metrics_routes_sse_and_cross_user_auth(
    client, register_user, db_session, tmp_path: Path
) -> None:
    routing = TraefikFileRoutingProvider(tmp_path / "dynamic", http_port=8081)
    runtime = _mock_runtime(container_id="cid-obs", healthy=True)
    _wire_overrides(client, runtime, routing)
    storage = LocalStorageProvider(tmp_path / "storage")

    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    project_id, env_id, build_id = _seed_project_env_build(
        client, owner_headers, db_session
    )
    dep_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_id},
            headers=owner_headers,
        ).json()["id"]
    )
    execute_deployment(
        db_session,
        dep_id,
        storage=storage,
        builder=MagicMock(),
        runtime=runtime,
        routing=routing,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )

    # Logs: redacted and paginated + downloadable.
    logs_resp = client.get(
        f"/api/v1/deployments/{dep_id}/logs?source=all&limit=10",
        headers=owner_headers,
    )
    assert logs_resp.status_code == 200
    joined = "\n".join(logs_resp.json()["lines"])
    assert "top-secret-build-value" not in joined
    assert "runtime-secret-token-value" not in joined
    assert "[REDACTED]" in joined

    dl_resp = client.get(
        f"/api/v1/deployments/{dep_id}/logs?source=runtime&download=true",
        headers=owner_headers,
    )
    assert dl_resp.status_code == 200
    assert "attachment" in dl_resp.headers["content-disposition"]

    # Health, metrics, routes, project health summary, and SSE stream.
    health_resp = client.get(
        f"/api/v1/deployments/{dep_id}/health", headers=owner_headers
    )
    assert health_resp.status_code == 200
    assert health_resp.json()["latest_check"]["status"] == "healthy"
    assert health_resp.json()["restart_count"] == 2

    metrics_resp = client.get(
        f"/api/v1/deployments/{dep_id}/metrics", headers=owner_headers
    )
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["latest"]["cpu_percent"] == 4.2

    routes_resp = client.get(
        f"/api/v1/projects/{project_id}/routes", headers=owner_headers
    )
    assert routes_resp.status_code == 200
    assert routes_resp.json()[0]["hostname"] == "web-app.apps.localhost"

    summary_resp = client.get(
        f"/api/v1/projects/{project_id}/health", headers=owner_headers
    )
    assert summary_resp.status_code == 200
    assert summary_resp.json()["environments"][0]["health_status"] == "healthy"

    sse_resp = client.get(
        f"/api/v1/deployments/{dep_id}/events/stream?once=true",
        headers=owner_headers,
    )
    assert sse_resp.status_code == 200
    assert "event: deployment_event" in sse_resp.text
    assert "event: done" in sse_resp.text

    # Cross-user access denied on every new endpoint.
    for method, url in [
        ("get", f"/api/v1/projects/{project_id}/routes"),
        ("get", f"/api/v1/projects/{project_id}/health"),
        ("get", f"/api/v1/deployments/{dep_id}/logs"),
        ("get", f"/api/v1/deployments/{dep_id}/health"),
        ("get", f"/api/v1/deployments/{dep_id}/metrics"),
        ("get", f"/api/v1/deployments/{dep_id}/events/stream?once=true"),
        ("post", f"/api/v1/deployments/{dep_id}/stop"),
        ("post", f"/api/v1/deployments/{dep_id}/restart"),
        ("post", f"/api/v1/deployments/{dep_id}/rollback"),
        ("delete", f"/api/v1/deployments/{dep_id}"),
    ]:
        assert getattr(client, method)(url, headers=other_headers).status_code == 404

    # Deleting project cleans up container and Traefik route.
    del_proj = client.delete(f"/api/v1/projects/{project_id}", headers=owner_headers)
    assert del_proj.status_code == 204
    assert routing.list_routes() == []
    runtime.remove_container.assert_called_with("cid-obs", force=True)


def test_retention_cleanup_protects_active_and_recent_images(
    client, register_user, db_session
) -> None:
    headers, _ = register_user()
    project_id, env_id, build_0_id = _seed_project_env_build(
        client, headers, db_session, tag="clouddeploy/web-app:build-000"
    )
    owner_id = UUID(client.get("/api/v1/users/me", headers=headers).json()["id"])

    # Add 7 succeeded builds (most recent 2 protected + active image).
    old_time = datetime.now(timezone.utc) - timedelta(days=10)
    build_0 = db_session.get(Build, UUID(build_0_id))
    assert build_0 is not None
    build_0.created_at = old_time
    db_session.add(build_0)
    for i in range(1, 7):
        b = Build(
            project_id=UUID(project_id),
            owner_id=owner_id,
            source_id=f"src_ret_{i}",
            source_storage_key=f"projects/{project_id}/sources/r{i}.zip",
            source_filename=f"r{i}.zip",
            source_size_bytes=10,
            dockerfile_path="Dockerfile",
            status="succeeded",
            image_tag=f"clouddeploy/web-app:build-00{i}",
            created_at=old_time + timedelta(minutes=i),
        )
        db_session.add(b)
    db_session.flush()

    active_dep = Deployment(
        project_id=UUID(project_id),
        environment_id=UUID(env_id),
        owner_id=owner_id,
        version=1,
        status="RUNNING",
        is_active=True,
        image_tag="clouddeploy/web-app:build-000",
        correlation_id="corr-ret",
    )
    db_session.add(active_dep)
    db_session.flush()

    db_session.add(
        HealthCheck(
            deployment_id=active_dep.id,
            status="healthy",
            http_status_code=200,
            response_time_ms=10,
            detail="old",
            checked_at=old_time,
        )
    )
    db_session.add(
        MetricSample(
            deployment_id=active_dep.id,
            cpu_percent=1.0,
            collected_at=old_time,
        )
    )
    db_session.commit()

    runtime = MagicMock()
    summary = cleanup_retention_and_images(
        db_session, runtime, retention_days=7, retain_recent_images=2
    )
    assert summary["deleted_health_checks"] == 1
    assert summary["deleted_metric_samples"] == 1
    removed_tags = {
        call.args[0] if call.args else call.kwargs["image"]
        for call in runtime.remove_image.call_args_list
    }
    # Active image (build-000) and 2 most recent (build-005, build-006) are protected.
    assert "clouddeploy/web-app:build-000" not in removed_tags
    assert "clouddeploy/web-app:build-005" not in removed_tags
    assert "clouddeploy/web-app:build-006" not in removed_tags
    assert "clouddeploy/web-app:build-001" in removed_tags
    assert db_session.scalar(select(Domain)) is None
