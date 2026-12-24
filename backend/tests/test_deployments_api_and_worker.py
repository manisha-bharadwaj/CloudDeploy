"""API, database, orchestration, retry, and Redis/Celery tests for Step 7."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.infrastructure.database.models import Build, Deployment
from app.modules.deployments.router import get_deployment_enqueuer
from app.modules.deployments.service import (
    TransientDeploymentError,
    execute_deployment,
    reconcile_stale_deployments,
)
from app.providers.build.base import BuildExecutionError, BuildResult
from app.providers.runtime.base import (
    ContainerMetrics,
    ContainerStatus,
    HealthCheckResult,
    ImageInfo,
    RuntimeUnavailableError,
)
from app.providers.storage.local import LocalStorageProvider


def _make_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Dockerfile", b"FROM alpine:3.20\nCMD [\"sleep\", \"30\"]\n")
    return buf.getvalue()


def _create_project_env_build(
    client, headers, db_session, storage: LocalStorageProvider, *, build_status: str = "succeeded"
) -> tuple[str, str, str]:
    project_resp = client.post(
        "/api/v1/projects", json={"name": "Async App"}, headers=headers
    )
    assert project_resp.status_code == 201, project_resp.text
    project_id = project_resp.json()["id"]

    env_resp = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "production"},
        headers=headers,
    )
    assert env_resp.status_code == 201, env_resp.text
    env_id = env_resp.json()["id"]

    archive_file = storage.root_dir / "tmp-upload.zip"
    archive_file.parent.mkdir(parents=True, exist_ok=True)
    archive_file.write_bytes(_make_zip_bytes())
    storage_key = f"projects/{project_id}/sources/src_test.zip"
    storage.put_object(storage_key, archive_file)
    archive_file.unlink()

    owner_id = UUID(client.get("/api/v1/users/me", headers=headers).json()["id"])
    build = Build(
        project_id=UUID(project_id),
        owner_id=owner_id,
        source_id=f"src_{project_id[:8]}",
        source_storage_key=storage_key,
        source_filename="app.zip",
        source_size_bytes=128,
        dockerfile_path="Dockerfile",
        status=build_status,
        image_repository="clouddeploy/async-app",
        image_tag="clouddeploy/async-app:build-001" if build_status == "succeeded" else None,
        image_id="sha256:img1" if build_status == "succeeded" else None,
        image_digest="clouddeploy/async-app@sha256:img1" if build_status == "succeeded" else None,
    )
    db_session.add(build)
    db_session.commit()
    db_session.refresh(build)
    return project_id, env_id, str(build.id)


def _mock_runtime(container_id: str = "cid-111", *, running: bool = True) -> MagicMock:
    runtime = MagicMock()
    runtime.ensure_network.return_value = "net-1"
    runtime.inspect_image.return_value = ImageInfo(
        image_id="sha256:img1",
        tags=("clouddeploy/async-app:build-001",),
        repo_digests=("clouddeploy/async-app@sha256:img1",),
        size_bytes=1024,
        created=None,
    )
    runtime.create_container.return_value = container_id
    runtime.inspect_container.return_value = ContainerStatus(
        container_id=container_id,
        name="cd-async-app-v1",
        image="clouddeploy/async-app:build-001",
        state="running" if running else "exited",
        running=running,
        exit_code=0 if running else 1,
        restart_count=0,
        started_at="2026-12-24T00:00:00Z",
        finished_at=None,
    )
    runtime.check_http_health.return_value = HealthCheckResult(
        healthy=running,
        status_code=200 if running else 500,
        latency_ms=12,
        detail="HTTP 200" if running else "HTTP 500",
        checked_at=datetime.now(timezone.utc),
    )
    runtime.get_container_stats.return_value = ContainerMetrics(
        cpu_percent=1.5,
        memory_usage_bytes=32 * 1024 * 1024,
        memory_limit_bytes=256 * 1024 * 1024,
        memory_percent=12.5,
        pids=4,
        network_rx_bytes=1024,
        network_tx_bytes=2048,
        collected_at=datetime.now(timezone.utc),
    )
    return runtime


def test_create_deployment_enqueues_once_and_is_idempotent(
    client, register_user, db_session, tmp_path: Path
) -> None:
    enqueued: list[str] = []

    def fake_enqueue(dep_id: str) -> str:
        enqueued.append(dep_id)
        return f"task-{len(enqueued)}"

    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: fake_enqueue
    headers, _ = register_user()
    storage = LocalStorageProvider(tmp_path / "storage")
    project_id, env_id, build_id = _create_project_env_build(
        client, headers, db_session, storage
    )

    first = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={
            "environment_id": env_id,
            "build_id": build_id,
            "idempotency_key": "req-abc",
        },
        headers=headers,
    )
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["status"] == "QUEUED"
    assert body["version"] == 1
    assert body["task_id"] == "task-1"
    assert len(body["events"]) == 1
    assert body["events"][0]["event_type"] == "DEPLOYMENT_REQUESTED"

    # Replaying with the same idempotency_key returns the same deployment without re-enqueueing.
    duplicate = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={
            "environment_id": env_id,
            "build_id": build_id,
            "idempotency_key": "req-abc",
        },
        headers=headers,
    )
    assert duplicate.status_code == 202
    assert duplicate.json()["id"] == body["id"]
    assert len(enqueued) == 1

    # Different idempotency key while in-flight is rejected with 409.
    conflict = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={
            "environment_id": env_id,
            "build_id": build_id,
            "idempotency_key": "req-second",
        },
        headers=headers,
    )
    assert conflict.status_code == 409


def test_execute_deployment_builds_runs_replaces_and_deduplicates(
    client, register_user, db_session, tmp_path: Path
) -> None:
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"task-{dep_id}"
    )
    headers, _ = register_user()
    storage = LocalStorageProvider(tmp_path / "storage")
    project_id, env_id, build_id = _create_project_env_build(
        client, headers, db_session, storage, build_status="validating"
    )

    builder = MagicMock()
    builder.build_image.return_value = BuildResult(
        image_tag="clouddeploy/async-app:build-001",
        image_id="sha256:img1",
        image_digest="clouddeploy/async-app@sha256:img1",
        duration_ms=250,
        logs="Step 1/1 : FROM alpine:3.20\n",
    )
    runtime_v1 = _mock_runtime(container_id="cid-v1")

    dep_v1_resp = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={"environment_id": env_id, "build_id": build_id},
        headers=headers,
    )
    dep_v1_id = UUID(dep_v1_resp.json()["id"])

    dep_v1 = execute_deployment(
        db_session, dep_v1_id, storage=storage, builder=builder, runtime=runtime_v1
    )
    assert dep_v1 is not None
    assert dep_v1.status == "RUNNING"
    assert dep_v1.is_active is True
    assert dep_v1.provider_metadata["container_id"] == "cid-v1"
    builder.build_image.assert_called_once()
    runtime_v1.create_container.assert_called_once()
    runtime_v1.start_container.assert_called_once_with("cid-v1")

    # Re-delivering the same task is a safe no-op.
    replay = execute_deployment(
        db_session, dep_v1_id, storage=storage, builder=builder, runtime=runtime_v1
    )
    assert replay.status == "RUNNING"
    assert runtime_v1.create_container.call_count == 1

    # Deploying v2 replaces v1 only after v2 starts running.
    dep_v2_resp = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={"environment_id": env_id, "build_id": build_id},
        headers=headers,
    )
    assert dep_v2_resp.status_code == 202
    assert dep_v2_resp.json()["version"] == 2
    dep_v2_id = UUID(dep_v2_resp.json()["id"])

    runtime_v2 = _mock_runtime(container_id="cid-v2")
    dep_v2 = execute_deployment(
        db_session, dep_v2_id, storage=storage, builder=builder, runtime=runtime_v2
    )
    assert dep_v2.status == "RUNNING"
    assert dep_v2.is_active is True
    runtime_v2.stop_container.assert_called_once_with("cid-v1")

    db_session.refresh(dep_v1)
    assert dep_v1.status == "STOPPED"
    assert dep_v1.is_active is False


def test_failed_build_preserves_previously_running_deployment(
    client, register_user, db_session, tmp_path: Path
) -> None:
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"task-{dep_id}"
    )
    headers, _ = register_user()
    storage = LocalStorageProvider(tmp_path / "storage")
    project_id, env_id, build_ok_id = _create_project_env_build(
        client, headers, db_session, storage, build_status="succeeded"
    )

    dep_v1_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_ok_id},
            headers=headers,
        ).json()["id"]
    )
    runtime = _mock_runtime(container_id="cid-healthy")
    dep_v1 = execute_deployment(
        db_session, dep_v1_id, storage=storage, builder=MagicMock(), runtime=runtime
    )
    assert dep_v1.status == "RUNNING"
    assert dep_v1.is_active is True

    # Mark build as pending so v2 tries to build and fails.
    build = db_session.get(Build, UUID(build_ok_id))
    build.status = "validating"
    db_session.add(build)
    db_session.commit()

    dep_v2_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_ok_id},
            headers=headers,
        ).json()["id"]
    )
    failing_builder = MagicMock()
    failing_builder.build_image.side_effect = BuildExecutionError("syntax error in Dockerfile")
    dep_v2 = execute_deployment(
        db_session, dep_v2_id, storage=storage, builder=failing_builder, runtime=runtime
    )
    assert dep_v2.status == "FAILED"
    assert dep_v2.is_active is False

    db_session.refresh(dep_v1)
    assert dep_v1.status == "RUNNING"
    assert dep_v1.is_active is True
    runtime.stop_container.assert_not_called()


def test_transient_runtime_error_retries_with_bound(
    client, register_user, db_session, tmp_path: Path
) -> None:
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"task-{dep_id}"
    )
    headers, _ = register_user()
    storage = LocalStorageProvider(tmp_path / "storage")
    project_id, env_id, build_id = _create_project_env_build(
        client, headers, db_session, storage
    )
    dep_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_id},
            headers=headers,
        ).json()["id"]
    )

    down_runtime = _mock_runtime()
    down_runtime.ensure_network.side_effect = RuntimeUnavailableError("Docker down")

    with pytest.raises(TransientDeploymentError):
        execute_deployment(
            db_session,
            dep_id,
            storage=storage,
            builder=MagicMock(),
            runtime=down_runtime,
            max_retries=1,
        )
    dep = db_session.scalar(select(Deployment).where(Deployment.id == dep_id))
    assert dep.retry_count == 1
    assert dep.status == "DEPLOYING"

    # Exhausting max_retries marks deployment FAILED instead of retrying forever.
    failed = execute_deployment(
        db_session,
        dep_id,
        storage=storage,
        builder=MagicMock(),
        runtime=down_runtime,
        max_retries=1,
    )
    assert failed.status == "FAILED"
    assert "Docker down" in failed.error_summary


def test_cancel_and_stale_reconciliation_and_ownership(
    client, register_user, db_session, tmp_path: Path
) -> None:
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: f"task-{dep_id}"
    )
    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    storage = LocalStorageProvider(tmp_path / "storage")
    project_id, env_id, build_id = _create_project_env_build(
        client, owner_headers, db_session, storage
    )

    assert client.get(f"/api/v1/projects/{project_id}/deployments").status_code == 401
    created = client.post(
        f"/api/v1/projects/{project_id}/deployments",
        json={"environment_id": env_id, "build_id": build_id},
        headers=owner_headers,
    )
    dep_id = created.json()["id"]

    # Cross-user access denied with 404.
    assert client.get(f"/api/v1/deployments/{dep_id}", headers=other_headers).status_code == 404
    assert (
        client.get(f"/api/v1/deployments/{dep_id}/events", headers=other_headers).status_code
        == 404
    )
    assert (
        client.post(f"/api/v1/deployments/{dep_id}/cancel", headers=other_headers).status_code
        == 404
    )

    # Cancelling a QUEUED deployment transitions immediately to CANCELLED.
    cancelled = client.post(
        f"/api/v1/deployments/{dep_id}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    # Stale in-flight deployment is reconciled to FAILED.
    second_id = UUID(
        client.post(
            f"/api/v1/projects/{project_id}/deployments",
            json={"environment_id": env_id, "build_id": build_id},
            headers=owner_headers,
        ).json()["id"]
    )
    dep = db_session.get(Deployment, second_id)
    dep.status = "DEPLOYING"
    dep.updated_at = datetime.now(timezone.utc) - timedelta(seconds=2000)
    db_session.add(dep)
    db_session.commit()

    reconciled = reconcile_stale_deployments(db_session, stale_after_seconds=900)
    assert [d.id for d in reconciled] == [second_id]
    assert reconciled[0].status == "FAILED"


def test_redis_broker_connectivity_and_celery_app_config() -> None:
    import redis

    from app.workers.celery_app import celery_app

    settings = get_settings()
    celery_app.loader.import_default_modules()
    assert "clouddeploy.deployments.run" in celery_app.tasks
    assert "clouddeploy.deployments.cleanup" in celery_app.tasks

    client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=3)
    try:
        pong = client.ping()
    except Exception as error:
        pytest.skip(f"Redis is not available for integration test: {error}")
    assert pong is True
