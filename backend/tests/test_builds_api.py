"""PostgreSQL-backed API tests for source uploads and build records."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.modules.builds.router import get_build_provider, get_storage_provider
from app.providers.build.base import (
    BuildExecutionError,
    BuildResult,
    BuildSpec,
    BuildTimeoutError,
)
from app.providers.storage.local import LocalStorageProvider


def _make_zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries:
            zf.writestr(name, content)
    return buffer.getvalue()


class _FakeBuildProvider:
    def __init__(self, outcome: BuildResult | Exception) -> None:
        self._outcome = outcome
        self.calls: list[BuildSpec] = []

    def build_image(self, spec: BuildSpec) -> BuildResult:
        self.calls.append(spec)
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return BuildResult(
            image_tag=spec.image_tag,
            image_id=self._outcome.image_id,
            image_digest=self._outcome.image_digest,
            duration_ms=self._outcome.duration_ms,
            logs=self._outcome.logs,
            log_truncated=self._outcome.log_truncated,
        )


def _create_project(client, headers, name: str = "Demo App") -> str:
    response = client.post("/api/v1/projects", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def build_storage(tmp_path: Path) -> LocalStorageProvider:
    return LocalStorageProvider(tmp_path / "storage")


def _override_providers(client, storage: LocalStorageProvider, builder) -> None:
    app = client.app
    app.dependency_overrides[get_storage_provider] = lambda: storage
    app.dependency_overrides[get_build_provider] = lambda: builder


def test_upload_and_build_succeeds_and_lists_paginated(
    client, register_user, build_storage: LocalStorageProvider
) -> None:
    fake_builder = _FakeBuildProvider(
        BuildResult(
            image_tag="ignored",
            image_id="sha256:abc123",
            image_digest="clouddeploy/demo-app@sha256:abc123",
            duration_ms=1250,
            logs="Step 1/1 : FROM alpine:3.20\nSuccessfully built\n",
        )
    )
    _override_providers(client, build_storage, fake_builder)
    headers, _ = register_user()
    project_id = _create_project(client, headers)

    payload = _make_zip_bytes(
        [("Dockerfile", b"FROM alpine:3.20\n"), ("app.py", b"print('hi')\n")]
    )
    response = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("app.zip", payload, "application/zip")},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["image_id"] == "sha256:abc123"
    assert body["image_digest"] == "clouddeploy/demo-app@sha256:abc123"
    assert body["image_tag"].startswith("clouddeploy/demo-app:build-")
    assert body["duration_ms"] == 1250
    assert "Successfully built" in body["log_output"]
    # Temporary extracted workspace was removed after build.
    assert not fake_builder.calls[0].context_dir.exists()

    listed = client.get(
        f"/api/v1/projects/{project_id}/builds?limit=10&offset=0", headers=headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == body["id"]

    fetched = client.get(f"/api/v1/builds/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    deleted = client.delete(f"/api/v1/builds/{body['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/builds/{body['id']}", headers=headers).status_code == 404
    assert list(build_storage.root_dir.rglob("*.zip")) == []


def test_build_failure_and_timeout_are_persisted(
    client, register_user, build_storage: LocalStorageProvider
) -> None:
    headers, _ = register_user()
    project_id = _create_project(client, headers)
    archive = _make_zip_bytes([("Dockerfile", b"FROM alpine:3.20\n")])

    _override_providers(
        client,
        build_storage,
        _FakeBuildProvider(
            BuildExecutionError("exit code 1", logs="RUN fail\n", duration_ms=400)
        ),
    )
    failed = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("app.zip", archive, "application/zip")},
        headers=headers,
    )
    assert failed.status_code == 201
    assert failed.json()["status"] == "failed"
    assert "exit code 1" in failed.json()["error_summary"]
    assert "RUN fail" in failed.json()["log_output"]

    _override_providers(
        client,
        build_storage,
        _FakeBuildProvider(
            BuildTimeoutError("timed out", logs="RUN sleep\n", duration_ms=1000)
        ),
    )
    timed_out = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("app.zip", archive, "application/zip")},
        headers=headers,
    )
    assert timed_out.status_code == 201
    assert timed_out.json()["status"] == "timed_out"
    assert "timed out" in timed_out.json()["error_summary"]


def test_invalid_malicious_and_missing_dockerfile_uploads_are_rejected_and_cleaned(
    client, register_user, build_storage: LocalStorageProvider
) -> None:
    fake_builder = _FakeBuildProvider(
        BuildResult(
            image_tag="ignored",
            image_id="sha256:x",
            image_digest=None,
            duration_ms=1,
            logs="",
        )
    )
    _override_providers(client, build_storage, fake_builder)
    headers, _ = register_user()
    project_id = _create_project(client, headers)

    # Non-.zip filename
    bad_ext = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("app.tar.gz", b"not-zip", "application/gzip")},
        headers=headers,
    )
    assert bad_ext.status_code == 400

    # Malicious path traversal entry
    traversal = _make_zip_bytes(
        [("Dockerfile", b"FROM alpine:3.20\n"), ("../escape.txt", b"boom")]
    )
    bad_path = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("evil.zip", traversal, "application/zip")},
        headers=headers,
    )
    assert bad_path.status_code == 400

    # Missing Dockerfile
    no_df = _make_zip_bytes([("main.py", b"print('no df')")])
    missing = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("nodf.zip", no_df, "application/zip")},
        headers=headers,
    )
    assert missing.status_code == 400
    assert "Dockerfile" in missing.json()["detail"]

    assert fake_builder.calls == []
    assert list(build_storage.root_dir.rglob("*.zip")) == []


def test_oversized_upload_is_rejected(
    client, register_user, build_storage: LocalStorageProvider, monkeypatch
) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("BUILD_MAX_UPLOAD_BYTES", "128")
    try:
        fake_builder = _FakeBuildProvider(
            BuildResult(
                image_tag="ignored",
                image_id="sha256:x",
                image_digest=None,
                duration_ms=1,
                logs="",
            )
        )
        _override_providers(client, build_storage, fake_builder)
        headers, _ = register_user()
        project_id = _create_project(client, headers)

        archive = _make_zip_bytes(
            [("Dockerfile", b"FROM alpine:3.20\n"), ("big.txt", b"a" * 512)]
        )
        response = client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={"file": ("big.zip", archive, "application/zip")},
            headers=headers,
        )
        assert response.status_code == 413
        assert fake_builder.calls == []
    finally:
        get_settings.cache_clear()


def test_build_endpoints_require_auth_and_enforce_ownership(
    client, register_user, build_storage: LocalStorageProvider
) -> None:
    fake_builder = _FakeBuildProvider(
        BuildResult(
            image_tag="ignored",
            image_id="sha256:owner",
            image_digest=None,
            duration_ms=10,
            logs="ok\n",
        )
    )
    _override_providers(client, build_storage, fake_builder)
    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    project_id = _create_project(client, owner_headers)
    archive = _make_zip_bytes([("Dockerfile", b"FROM alpine:3.20\n")])

    # Anonymous access rejected.
    assert (
        client.get(f"/api/v1/projects/{project_id}/builds").status_code == 401
    )
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={"file": ("app.zip", archive, "application/zip")},
        ).status_code
        == 401
    )

    created = client.post(
        f"/api/v1/projects/{project_id}/builds",
        files={"file": ("app.zip", archive, "application/zip")},
        headers=owner_headers,
    )
    assert created.status_code == 201
    build_id = created.json()["id"]

    # Cross-user access denied with 404.
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={"file": ("app.zip", archive, "application/zip")},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/builds", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/builds/{build_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/builds/{build_id}", headers=other_headers).status_code
        == 404
    )


def test_unexpected_builder_exception_marks_build_failed_not_stuck(
    client, register_user, build_storage: LocalStorageProvider, db_session
) -> None:
    from sqlalchemy import select
    from app.infrastructure.database.models import Build

    _override_providers(
        client, build_storage, _FakeBuildProvider(RuntimeError("internal secret detail"))
    )
    headers, _ = register_user()
    project_id = _create_project(client, headers)
    archive = _make_zip_bytes([("Dockerfile", b"FROM alpine:3.20\n")])

    with pytest.raises(RuntimeError, match="internal secret detail"):
        client.post(
            f"/api/v1/projects/{project_id}/builds",
            files={"file": ("app.zip", archive, "application/zip")},
            headers=headers,
        )

    stored = db_session.scalar(select(Build))
    assert stored is not None
    assert stored.status == "failed"
    assert stored.completed_at is not None
    assert stored.error_summary == "Unexpected internal error during image build."
    assert "internal secret detail" not in stored.error_summary


def test_db_commit_failure_removes_stored_archive(
    db_session, build_storage: LocalStorageProvider, monkeypatch
) -> None:
    from uuid import uuid4
    from app.infrastructure.database.models import Project, User
    from app.modules.builds.archive import ArchiveLimits
    from app.modules.builds.service import create_and_run_build

    user = User(id=uuid4(), email="cleanup@example.com", password_hash="hash")
    db_session.add(user)
    db_session.commit()
    project = Project(
        id=uuid4(),
        owner_id=user.id,
        name="Cleanup App",
        slug="cleanup-app",
    )
    db_session.add(project)
    db_session.commit()

    def fail_commit():
        raise RuntimeError("db down")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    archive = _make_zip_bytes([("Dockerfile", b"FROM alpine:3.20\n")])

    with pytest.raises(RuntimeError, match="db down"):
        create_and_run_build(
            db_session,
            project=project,
            owner_id=user.id,
            filename="app.zip",
            upload_stream=io.BytesIO(archive),
            dockerfile_path="Dockerfile",
            storage=build_storage,
            builder=_FakeBuildProvider(
                BuildResult(
                    image_tag="ignored",
                    image_id="sha256:x",
                    image_digest=None,
                    duration_ms=1,
                    logs="",
                )
            ),
            max_upload_bytes=1024 * 1024,
            build_timeout_seconds=10,
            max_log_bytes=4096,
            archive_limits=ArchiveLimits(),
        )
    assert list(build_storage.root_dir.rglob("*.zip")) == []
