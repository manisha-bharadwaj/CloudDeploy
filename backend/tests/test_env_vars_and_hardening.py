"""Unit, security, audit, cleanup, and failure-scenario tests for Step 10."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.encryption import SecretCipher, SecretEncryptionError, parse_fernet_keys
from app.core.rate_limit import ApiRateLimiter
from app.domain.deployments import DeploymentState
from app.infrastructure.database.models import (
    AuditLog,
    Build,
    Deployment,
    Environment,
    EnvironmentVariable,
    Project,
    User,
)
from app.modules.builds.router import get_build_provider, get_storage_provider
from app.modules.deployments.cleanup import cleanup_retention_and_images
from app.modules.deployments.router import (
    get_deployment_enqueuer,
    get_routing_provider,
    get_runtime_provider,
)
from app.modules.deployments.service import (
    cleanup_project_resources,
    execute_deployment,
    get_deployment_logs,
    reconcile_stale_deployments,
)
from app.providers.build.base import BuildResult
from app.providers.runtime.base import (
    ContainerSpec,
    ContainerStatus,
    HealthCheckResult,
    ImageInfo,
    ImageNotFoundError,
    RuntimeUnavailableError,
    RuntimeValidationError,
)
from app.providers.storage.base import StorageError
from app.providers.storage.local import LocalStorageProvider


def _make_zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries:
            zf.writestr(name, content)
    return buf.getvalue()


def test_fernet_encryption_rotation_and_tamper_detection() -> None:
    key_old = Fernet.generate_key()
    key_new = Fernet.generate_key()

    cipher_old = SecretCipher((key_old,))
    token = cipher_old.encrypt("super-secret-value-123")
    assert "super-secret-value-123" not in token

    # MultiFernet with newest key first decrypts tokens encrypted by the old key.
    rotated = SecretCipher((key_new, key_old))
    assert rotated.decrypt(token) == "super-secret-value-123"
    new_token = rotated.encrypt("after-rotation")
    assert SecretCipher((key_new,)).decrypt(new_token) == "after-rotation"

    # Tampered ciphertext fails safely without leaking plaintext or key material.
    with pytest.raises(SecretEncryptionError):
        rotated.decrypt(token[:-4] + "AAAA")

    # Wrong key fails safely.
    with pytest.raises(SecretEncryptionError):
        SecretCipher((Fernet.generate_key(),)).decrypt(token)


@pytest.mark.parametrize(
    "raw_key",
    ["", "   ", "change-me-generate-a-fernet-key", "not-a-valid-fernet-key"],
)
def test_invalid_encryption_key_rejected_at_startup(monkeypatch, raw_key: str) -> None:
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
        parse_fernet_keys(raw_key)

    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:5432/db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "x9K2mP7qR4tW8yB1nC5vZ3hJ6fL0dS2g")
    monkeypatch.setenv("ENCRYPTION_KEY", raw_key)
    try:
        with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
            get_settings()
    finally:
        get_settings.cache_clear()


def test_runtime_container_spec_rejects_reserved_env_vars_and_nul() -> None:
    for bad_key in ("DOCKER_HOST", "LD_PRELOAD", "CD_PORT", "cd_path"):
        with pytest.raises(RuntimeValidationError):
            ContainerSpec(
                name="app-test",
                image="alpine:3.20",
                container_port=8080,
                env_vars={bad_key: "bad"},
            )
    with pytest.raises(RuntimeValidationError):
        ContainerSpec(
            name="app-test",
            image="alpine:3.20",
            container_port=8080,
            env_vars={"APP_VAL": "has\x00nul"},
        )


def test_api_rate_limiter_enforces_limit_and_recovers(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr("app.core.rate_limit.time.monotonic", lambda: now)
    limiter = ApiRateLimiter(max_entries=2)

    assert limiter.check_and_record("sensitive", "1.2.3.4", limit=2, window_seconds=60) == (True, 0)
    assert limiter.check_and_record("sensitive", "1.2.3.4", limit=2, window_seconds=60) == (True, 0)
    allowed, retry_after = limiter.check_and_record("sensitive", "1.2.3.4", limit=2, window_seconds=60)
    assert allowed is False
    assert retry_after >= 1

    # Different IP is unaffected.
    assert limiter.check_and_record("sensitive", "5.6.7.8", limit=2, window_seconds=60)[0] is True

    # Adding a third key enforces max_entries cap.
    assert limiter.check_and_record("sensitive", "9.9.9.9", limit=2, window_seconds=60)[0] is True
    assert len(limiter._buckets) == 2

    # Window expiry restores access.
    now = 161.0
    assert limiter.check_and_record("sensitive", "1.2.3.4", limit=2, window_seconds=60)[0] is True


def test_env_vars_crud_encryption_masking_validation_and_auth(
    client: TestClient, register_user, db_session
) -> None:
    owner_headers, owner = register_user()
    other_headers, _ = register_user()

    proj = client.post(
        "/api/v1/projects", json={"name": "Env App", "application_port": 8080}, headers=owner_headers
    ).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments",
        json={"name": "production"},
        headers=owner_headers,
    ).json()

    secret_plain = "my-custom-opaque-secret-value-xyz"

    # Reject invalid / reserved keys and NUL values.
    assert (
        client.post(
            f"/api/v1/environments/{env['id']}/variables",
            json={"key": "LD_PRELOAD", "value": "/evil.so", "is_secret": True},
            headers=owner_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/environments/{env['id']}/variables",
            json={"key": "1INVALID", "value": "x", "is_secret": False},
            headers=owner_headers,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/environments/{env['id']}/variables",
            json={"key": "BAD_NUL", "value": "a\x00b", "is_secret": False},
            headers=owner_headers,
        ).status_code
        == 422
    )

    # Create secret variable; response MUST NOT echo value.
    created = client.post(
        f"/api/v1/environments/{env['id']}/variables",
        json={"key": "APP_TOKEN_OPAQUE", "value": secret_plain, "is_secret": True},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    assert secret_plain not in created.text
    assert created.json()["value"] is None
    assert created.json()["masked_value"] == "••••••••"
    var_id = created.json()["id"]

    # Database stores ciphertext, never plaintext.
    stored = db_session.scalar(
        select(EnvironmentVariable).where(EnvironmentVariable.id == var_id)
    )
    assert stored is not None
    assert secret_plain not in stored.encrypted_value

    # Duplicate key returns 409.
    dup = client.post(
        f"/api/v1/environments/{env['id']}/variables",
        json={"key": "APP_TOKEN_OPAQUE", "value": "other", "is_secret": True},
        headers=owner_headers,
    )
    assert dup.status_code == 409

    # Create plain variable.
    plain_resp = client.post(
        f"/api/v1/environments/{env['id']}/variables",
        json={"key": "APP_GREETING", "value": "hello-world", "is_secret": False},
        headers=owner_headers,
    )
    assert plain_resp.status_code == 201
    assert plain_resp.json()["value"] == "hello-world"

    # List returns secret masked and plain visible.
    listed = client.get(
        f"/api/v1/environments/{env['id']}/variables", headers=owner_headers
    )
    assert listed.status_code == 200
    assert secret_plain not in listed.text

    # Flipping secret -> non-secret without providing a new value is rejected.
    flip = client.patch(
        f"/api/v1/environment-variables/{var_id}",
        json={"is_secret": False},
        headers=owner_headers,
    )
    assert flip.status_code == 422

    # Updating secret value succeeds without echoing it.
    updated_secret = "rotated-secret-value-999"
    upd = client.patch(
        f"/api/v1/environment-variables/{var_id}",
        json={"value": updated_secret},
        headers=owner_headers,
    )
    assert upd.status_code == 200
    assert updated_secret not in upd.text

    # Cross-user access is strictly 404.
    assert (
        client.get(
            f"/api/v1/environments/{env['id']}/variables", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/environment-variables/{var_id}",
            json={"value": "hack"},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/environment-variables/{var_id}", headers=other_headers
        ).status_code
        == 404
    )

    # Audit logs exist for owner, never contain secret values, and are isolated from other user.
    owner_audit = client.get("/api/v1/users/me/audit-logs", headers=owner_headers)
    assert owner_audit.status_code == 200
    assert secret_plain not in owner_audit.text
    assert updated_secret not in owner_audit.text
    actions = {entry["action"] for entry in owner_audit.json()}
    assert {"auth.register", "project.created", "env_var.created", "env_var.updated"}.issubset(actions)

    other_audit = client.get("/api/v1/users/me/audit-logs", headers=other_headers)
    assert other_audit.status_code == 200
    assert all(entry["user_id"] != owner["id"] for entry in other_audit.json())

    # Delete variable works.
    assert (
        client.delete(
            f"/api/v1/environment-variables/{var_id}", headers=owner_headers
        ).status_code
        == 204
    )


def test_middleware_security_headers_size_limit_and_rate_limit(
    client: TestClient, monkeypatch
) -> None:
    health = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert health.status_code == 200
    assert health.headers["x-request-id"] == "trace-abc-123"
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"

    # Oversized JSON request returns 413 before reaching route handler.
    get_settings.cache_clear()
    monkeypatch.setenv("API_MAX_JSON_BODY_BYTES", "1024")
    monkeypatch.setenv("API_SENSITIVE_RATE_LIMIT_PER_MINUTE", "2")
    try:
        oversized = client.post(
            "/api/v1/auth/login",
            content="x" * 2048,
            headers={"Content-Type": "application/json"},
        )
        assert oversized.status_code == 413

        # Third sensitive call within window triggers 429 with Retry-After.
        client.post(
            "/api/v1/auth/login",
            json={"email": "a@example.com", "password": "wrong-password-123"},
        )
        client.post(
            "/api/v1/auth/login",
            json={"email": "a@example.com", "password": "wrong-password-123"},
        )
        limited = client.post(
            "/api/v1/auth/login",
            json={"email": "a@example.com", "password": "wrong-password-123"},
        )
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) >= 1
    finally:
        get_settings.cache_clear()


def test_deployment_injects_env_vars_and_redacts_custom_secret_logs(
    db_session, tmp_path: Path
) -> None:
    from app.core.encryption import get_secret_cipher

    user = User(id=uuid4(), email="inject@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()
    project = Project(
        id=uuid4(), owner_id=user.id, name="Inject App", slug="inject-app", application_port=8080
    )
    db_session.add(project)
    db_session.commit()
    env = Environment(id=uuid4(), project_id=project.id, name="production")
    db_session.add(env)
    db_session.commit()

    custom_secret = "unlabeled-opaque-credential-776655"
    cipher = get_secret_cipher()
    db_session.add_all(
        [
            EnvironmentVariable(
                id=uuid4(),
                project_id=project.id,
                environment_id=env.id,
                key="MY_GREETING",
                encrypted_value=cipher.encrypt("hi-there"),
                is_secret=False,
            ),
            EnvironmentVariable(
                id=uuid4(),
                project_id=project.id,
                environment_id=env.id,
                key="CUSTOM_OPAQUE_FLAG",
                encrypted_value=cipher.encrypt(custom_secret),
                is_secret=True,
            ),
        ]
    )
    build = Build(
        id=uuid4(),
        project_id=project.id,
        owner_id=user.id,
        source_id=f"src_{uuid4().hex[:8]}",
        source_storage_key=f"projects/{project.id}/sources/s.zip",
        source_filename="app.zip",
        source_size_bytes=10,
        status="succeeded",
        image_tag="clouddeploy/inject-app:build-1",
        log_output=f"echo leaked {custom_secret}\n",
    )
    deployment = Deployment(
        id=uuid4(),
        project_id=project.id,
        environment_id=env.id,
        build_id=build.id,
        owner_id=user.id,
        version=1,
        status=DeploymentState.QUEUED.value,
        image_tag=build.image_tag,
        correlation_id=f"dep_{uuid4().hex[:8]}",
    )
    db_session.add_all([build, deployment])
    db_session.commit()

    runtime = MagicMock()
    runtime.ensure_network.return_value = "net-1"
    runtime.inspect_image.return_value = ImageInfo("sha256:1", ("t",), (), 1, None)
    runtime.create_container.return_value = "cid-123456789012"
    runtime.inspect_container.return_value = ContainerStatus(
        "cid-123456789012", "c", build.image_tag, "running", True, None, 0, None, None, {}
    )
    runtime.check_http_health.return_value = HealthCheckResult(
        True, 200, 5, "HTTP 200", datetime.now(timezone.utc)
    )
    runtime.get_logs.return_value = [f"booting with {custom_secret}"]
    runtime.get_container_stats.side_effect = RuntimeUnavailableError("skip stats")

    result = execute_deployment(
        db_session,
        deployment.id,
        storage=LocalStorageProvider(tmp_path / "storage"),
        builder=MagicMock(),
        runtime=runtime,
        routing=None,
        health_check_attempts=1,
        health_check_interval_seconds=0,
    )
    assert result is not None and result.status == DeploymentState.RUNNING.value

    passed_spec: ContainerSpec = runtime.create_container.call_args.args[0]
    assert passed_spec.env_vars["PORT"] == "8080"
    assert passed_spec.env_vars["MY_GREETING"] == "hi-there"
    assert passed_spec.env_vars["CUSTOM_OPAQUE_FLAG"] == custom_secret

    logs = get_deployment_logs(db_session, result, runtime, source="all")
    joined = "\n".join(logs["lines"])
    assert custom_secret not in joined
    assert "[REDACTED]" in joined


def test_decryption_failure_fails_deployment_safely_without_leaking(
    db_session, tmp_path: Path
) -> None:
    user = User(id=uuid4(), email="badcrypt@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()
    project = Project(id=uuid4(), owner_id=user.id, name="Bad Crypt", slug="bad-crypt")
    db_session.add(project)
    db_session.commit()
    env = Environment(id=uuid4(), project_id=project.id, name="production")
    db_session.add(env)
    db_session.commit()
    db_session.add(
        EnvironmentVariable(
            id=uuid4(),
            project_id=project.id,
            environment_id=env.id,
            key="CORRUPT_SECRET",
            encrypted_value="not-valid-fernet-ciphertext",
            is_secret=True,
        )
    )
    build = Build(
        id=uuid4(),
        project_id=project.id,
        owner_id=user.id,
        source_id=f"src_{uuid4().hex[:8]}",
        source_storage_key=f"projects/{project.id}/sources/s.zip",
        source_filename="app.zip",
        source_size_bytes=10,
        status="succeeded",
        image_tag="clouddeploy/bad-crypt:build-1",
    )
    deployment = Deployment(
        id=uuid4(),
        project_id=project.id,
        environment_id=env.id,
        build_id=build.id,
        owner_id=user.id,
        version=1,
        status=DeploymentState.QUEUED.value,
        image_tag=build.image_tag,
        correlation_id=f"dep_{uuid4().hex[:8]}",
    )
    db_session.add_all([build, deployment])
    db_session.commit()

    runtime = MagicMock()
    res = execute_deployment(
        db_session,
        deployment.id,
        storage=LocalStorageProvider(tmp_path / "storage"),
        builder=MagicMock(),
        runtime=runtime,
    )
    assert res is not None and res.status == DeploymentState.FAILED.value
    assert "decrypt" in (res.error_summary or "").lower()
    assert "not-valid-fernet-ciphertext" not in (res.error_summary or "")
    runtime.create_container.assert_not_called()


def test_project_cleanup_deletes_archives_and_images_and_isolates_other_projects(
    db_session, tmp_path: Path
) -> None:
    storage = LocalStorageProvider(tmp_path / "storage")
    user = User(id=uuid4(), email="clean@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()

    proj_a = Project(id=uuid4(), owner_id=user.id, name="Proj A", slug="proj-a")
    proj_b = Project(id=uuid4(), owner_id=user.id, name="Proj B", slug="proj-b")
    db_session.add_all([proj_a, proj_b])
    db_session.commit()

    src_a = tmp_path / "a.zip"
    src_b = tmp_path / "b.zip"
    src_a.write_bytes(b"zip-a")
    src_b.write_bytes(b"zip-b")
    key_a = f"projects/{proj_a.id}/sources/src_a.zip"
    key_b = f"projects/{proj_b.id}/sources/src_b.zip"
    storage.put_object(key_a, src_a)
    storage.put_object(key_b, src_b)

    build_a = Build(
        id=uuid4(),
        project_id=proj_a.id,
        owner_id=user.id,
        source_id="src_a",
        source_storage_key=key_a,
        source_filename="a.zip",
        source_size_bytes=5,
        status="succeeded",
        image_tag="clouddeploy/proj-a:build-1",
    )
    # Malicious cross-project storage key must be refused.
    build_a_evil = Build(
        id=uuid4(),
        project_id=proj_a.id,
        owner_id=user.id,
        source_id="src_a_evil",
        source_storage_key=key_b,
        source_filename="evil.zip",
        source_size_bytes=5,
        status="succeeded",
        image_tag="clouddeploy/shared:tag",
    )
    build_b = Build(
        id=uuid4(),
        project_id=proj_b.id,
        owner_id=user.id,
        source_id="src_b",
        source_storage_key=key_b,
        source_filename="b.zip",
        source_size_bytes=5,
        status="succeeded",
        image_tag="clouddeploy/shared:tag",
    )
    db_session.add_all([build_a, build_a_evil, build_b])
    db_session.commit()

    runtime = MagicMock()
    routing = MagicMock()
    summary = cleanup_project_resources(db_session, proj_a, runtime, routing, storage=storage)

    assert summary["archives_removed"] == 1
    assert summary["archives_failed"] == 1
    assert summary["images_removed"] == 1
    # Project A archive removed; Project B archive untouched!
    assert not (storage.root_dir / key_a).exists()
    assert (storage.root_dir / key_b).exists()
    # Only proj-a unique image removed; shared tag kept because proj-b references it!
    runtime.remove_image.assert_called_once_with("clouddeploy/proj-a:build-1", force=False)


def test_project_cleanup_handles_partial_storage_error_gracefully(
    db_session, tmp_path: Path
) -> None:
    user = User(id=uuid4(), email="partial@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()
    project = Project(id=uuid4(), owner_id=user.id, name="Partial", slug="partial")
    db_session.add(project)
    db_session.commit()

    key1 = f"projects/{project.id}/sources/1.zip"
    key2 = f"projects/{project.id}/sources/2.zip"
    db_session.add_all(
        [
            Build(
                id=uuid4(), project_id=project.id, owner_id=user.id,
                source_id="s1", source_storage_key=key1, source_filename="1.zip",
                source_size_bytes=1, status="failed",
            ),
            Build(
                id=uuid4(), project_id=project.id, owner_id=user.id,
                source_id="s2", source_storage_key=key2, source_filename="2.zip",
                source_size_bytes=1, status="failed",
            ),
        ]
    )
    db_session.commit()

    storage = MagicMock()
    storage.delete_object.side_effect = [StorageError("disk busy"), None]
    runtime = MagicMock()
    runtime.remove_image.side_effect = ImageNotFoundError("gone")

    summary = cleanup_project_resources(db_session, project, runtime, storage=storage)
    assert summary["archives_failed"] == 1
    assert summary["archives_removed"] == 1


def test_enqueue_failure_marks_deployment_failed_instead_of_stuck_queued(
    client: TestClient, register_user, tmp_path: Path
) -> None:
    storage = LocalStorageProvider(tmp_path / "storage")
    builder = MagicMock()
    builder.build_image.return_value = BuildResult(
        image_tag="clouddeploy/eq-fail:build-1",
        image_id="sha256:123",
        image_digest=None,
        duration_ms=10,
        logs="ok\n",
    )

    def broken_enqueue(_deployment_id: str) -> str:
        raise RuntimeError("redis down")

    client.app.dependency_overrides[get_storage_provider] = lambda: storage
    client.app.dependency_overrides[get_build_provider] = lambda: builder
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: broken_enqueue
    client.app.dependency_overrides[get_runtime_provider] = lambda: MagicMock()
    client.app.dependency_overrides[get_routing_provider] = lambda: MagicMock()

    headers, _ = register_user()
    proj = client.post("/api/v1/projects", json={"name": "Eq Fail"}, headers=headers).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments", json={"name": "production"}, headers=headers
    ).json()
    archive = _make_zip_bytes([("Dockerfile", b"FROM alpine:3.20\n")])
    build = client.post(
        f"/api/v1/projects/{proj['id']}/builds",
        files={"file": ("app.zip", archive, "application/zip")},
        headers=headers,
    ).json()

    resp = client.post(
        f"/api/v1/projects/{proj['id']}/deployments",
        json={"environment_id": env["id"], "build_id": build["id"]},
        headers=headers,
    )
    assert resp.status_code == 503

    deployments = client.get(
        f"/api/v1/projects/{proj['id']}/deployments", headers=headers
    ).json()
    assert len(deployments) == 1
    assert deployments[0]["status"] == DeploymentState.FAILED.value


def test_audit_retention_cleanup_and_stale_reconciliation(db_session) -> None:
    user = User(id=uuid4(), email="ret@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()

    old_time = datetime.now(timezone.utc) - timedelta(days=100)
    db_session.add_all(
        [
            AuditLog(id=uuid4(), user_id=user.id, action="old.event", resource_type="user", created_at=old_time),
            AuditLog(id=uuid4(), user_id=user.id, action="new.event", resource_type="user"),
        ]
    )
    proj = Project(id=uuid4(), owner_id=user.id, name="Stale", slug="stale")
    db_session.add(proj)
    db_session.commit()
    env = Environment(id=uuid4(), project_id=proj.id, name="production")
    db_session.add(env)
    db_session.commit()
    stale_dep = Deployment(
        id=uuid4(),
        project_id=proj.id,
        environment_id=env.id,
        owner_id=user.id,
        version=1,
        status=DeploymentState.DEPLOYING.value,
        correlation_id="dep_stale",
        updated_at=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    db_session.add(stale_dep)
    db_session.commit()

    reconciled = reconcile_stale_deployments(db_session, stale_after_seconds=900)
    assert len(reconciled) == 1
    assert reconciled[0].status == DeploymentState.FAILED.value

    summary = cleanup_retention_and_images(db_session, MagicMock(), audit_retention_days=90)
    assert summary["deleted_audit_logs"] == 1
    remaining_actions = list(db_session.scalars(select(AuditLog.action)).all())
    assert remaining_actions == ["new.event"]
