"""Unit tests for LocalStorageProvider and LocalDockerBuildProvider."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from docker import errors as docker_errors

from app.providers.build import (
    BuildExecutionError,
    BuildProvider,
    BuildSpec,
    BuildTimeoutError,
    BuildUnavailableError,
    BuildValidationError,
    redact_build_logs,
)
from app.providers.build.docker import LocalDockerBuildProvider
from app.providers.storage import (
    StorageNotFoundError,
    StorageProvider,
    StorageValidationError,
)
from app.providers.storage.local import LocalStorageProvider


def test_local_storage_provider_round_trip(tmp_path: Path) -> None:
    storage = LocalStorageProvider(tmp_path / "store")
    assert isinstance(storage, StorageProvider)

    source = tmp_path / "upload.zip"
    source.write_bytes(b"zip-payload")
    key = storage.put_object("projects/p1/sources/src_1.zip", source)
    assert key == "projects/p1/sources/src_1.zip"
    assert storage.exists(key) is True

    destination = tmp_path / "downloaded.zip"
    storage.get_object(key, destination)
    assert destination.read_bytes() == b"zip-payload"

    storage.delete_object(key)
    assert storage.exists(key) is False
    # Deleting again is a safe no-op.
    storage.delete_object(key)

    with pytest.raises(StorageNotFoundError):
        storage.get_object(key, destination)


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "/etc/passwd",
        "../outside.zip",
        "projects/../../escape.zip",
        "C:\\temp\\a.zip",
        "a\\b.zip",
        "projects/bad\x00name.zip",
    ],
)
def test_local_storage_rejects_unsafe_keys(tmp_path: Path, bad_key: str) -> None:
    storage = LocalStorageProvider(tmp_path / "store")
    source = tmp_path / "upload.zip"
    source.write_bytes(b"data")

    with pytest.raises(StorageValidationError):
        storage.put_object(bad_key, source)


def _context(tmp_path: Path) -> Path:
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    (ctx / "Dockerfile").write_text("FROM alpine:3.20\n", encoding="utf-8")
    return ctx


def test_local_docker_build_provider_succeeds_and_redacts_secrets(tmp_path: Path) -> None:
    client = MagicMock()
    client.api.build.return_value = iter(
        [
            {"stream": "Step 1/2 : FROM alpine:3.20\n"},
            {"stream": "TOKEN=super-secret-token-value\n"},
            {"stream": "Authorization: Bearer my-jwt-value\n"},
            {"stream": "Successfully built abc123\n"},
        ]
    )
    client.images.get.return_value = SimpleNamespace(
        id="sha256:deadbeef",
        attrs={"RepoDigests": ["clouddeploy/demo@sha256:deadbeef"]},
    )

    builder = LocalDockerBuildProvider(client=client)
    assert isinstance(builder, BuildProvider)
    result = builder.build_image(
        BuildSpec(
            context_dir=_context(tmp_path),
            dockerfile_rel_path="Dockerfile",
            image_tag="clouddeploy/demo:build-001",
            timeout_seconds=30,
        )
    )

    assert result.image_id == "sha256:deadbeef"
    assert result.image_digest == "clouddeploy/demo@sha256:deadbeef"
    assert "super-secret-token-value" not in result.logs
    assert "my-jwt-value" not in result.logs
    assert "[REDACTED]" in result.logs
    assert result.log_truncated is False


def test_local_docker_build_provider_bounds_log_output(tmp_path: Path) -> None:
    client = MagicMock()
    client.api.build.return_value = iter(
        [{"stream": "x" * 2048}, {"stream": "y" * 2048}]
    )
    client.images.get.return_value = SimpleNamespace(
        id="sha256:1234", attrs={"RepoDigests": []}
    )

    builder = LocalDockerBuildProvider(client=client)
    result = builder.build_image(
        BuildSpec(
            context_dir=_context(tmp_path),
            dockerfile_rel_path="Dockerfile",
            image_tag="clouddeploy/demo:build-002",
            max_log_bytes=1024,
        )
    )
    assert result.log_truncated is True
    assert len(result.logs.encode("utf-8")) <= 1024


def test_local_docker_build_provider_reports_build_error_event(tmp_path: Path) -> None:
    client = MagicMock()
    client.api.build.return_value = iter(
        [
            {"stream": "Step 1/1 : RUN false\n"},
            {"error": "returned non-zero code", "errorDetail": {"message": "exit status 1"}},
        ]
    )

    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildExecutionError, match="exit status 1") as exc_info:
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-003",
            )
        )
    assert "Step 1/1" in exc_info.value.logs


class _BlockingClosableStream:
    """Deterministic build stream that blocks until ``close()`` is invoked."""

    def __init__(self, first_line: str = "Step 1/1 : RUN sleep 10\n") -> None:
        self._first_line = first_line
        self._emitted = False
        self.closed = threading.Event()

    def __iter__(self):
        return self

    def __next__(self):
        if not self._emitted:
            self._emitted = True
            return {"stream": self._first_line}
        self.closed.wait(timeout=30)
        raise StopIteration

    def close(self) -> None:
        self.closed.set()


def test_local_docker_build_provider_enforces_timeout(tmp_path: Path) -> None:
    stream = _BlockingClosableStream()
    client = MagicMock()
    client.api.build.return_value = stream

    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildTimeoutError, match="timeout") as exc_info:
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-004",
                timeout_seconds=1,
            )
        )
    assert "Step 1/1" in exc_info.value.logs
    assert stream.closed.is_set()


def test_local_docker_build_provider_enforces_timeout_even_if_done_arrives_past_deadline(
    tmp_path: Path, monkeypatch
) -> None:
    import app.providers.build.docker as docker_mod

    clock = [0.0]
    orig_queue_cls = docker_mod.queue.Queue

    class _ClockAdvancingQueue(orig_queue_cls):
        def get(self, *args, **kwargs):
            item = super().get(*args, **kwargs)
            if item[0] == "done":
                clock[0] = 5.0  # Deadline expires right as done is dequeued.
            return item

    monkeypatch.setattr(docker_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(docker_mod.queue, "Queue", _ClockAdvancingQueue)

    client = MagicMock()
    client.api.build.return_value = iter([{"stream": "Step 1/1 : RUN slow\n"}])

    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildTimeoutError, match="timeout") as exc_info:
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-late-done",
                timeout_seconds=1,
            )
        )
    assert "Step 1/1" in exc_info.value.logs
    client.images.remove.assert_called_once_with(
        "clouddeploy/demo:build-late-done", force=True
    )


def test_local_docker_build_provider_maps_daemon_unavailable(tmp_path: Path) -> None:
    client = MagicMock()
    client.api.build.side_effect = docker_errors.DockerException("connection refused")

    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildUnavailableError):
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-005",
            )
        )


def test_local_docker_build_provider_rejects_escaping_dockerfile(tmp_path: Path) -> None:
    builder = LocalDockerBuildProvider(client=MagicMock())
    with pytest.raises(BuildValidationError):
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="../Dockerfile",
                image_tag="clouddeploy/demo:build-006",
            )
        )


def test_redact_build_logs_masks_aws_and_github_tokens() -> None:
    raw = "key=AKIAIOSFODNN7EXAMPLE gh=ghp_1234567890abcdefghij PASSWORD=hunter2"
    redacted = redact_build_logs(raw)
    assert "AKIAIOSFODNN7EXAMPLE" not in redacted
    assert "ghp_1234567890abcdefghij" not in redacted
    assert "hunter2" not in redacted


def test_redact_build_logs_covers_extended_patterns() -> None:
    raw = (
        "AUTH_SECRET_KEY=super-secret-jwt-key\n"
        "AWS_SECRET_ACCESS_KEY=aws-secret-value\n"
        "Authorization: Basic dXNlcjpwYXNz\n"
        "DATABASE_URL=postgresql+psycopg://app:dbpass123@127.0.0.1:5432/clouddeploy\n"
        "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQE\n-----END PRIVATE KEY-----\n"
    )
    redacted = redact_build_logs(raw)
    for leaked in (
        "super-secret-jwt-key",
        "aws-secret-value",
        "dXNlcjpwYXNz",
        "dbpass123",
        "MIIEvQIBADANBgkqhkiG9w0BAQE",
    ):
        assert leaked not in redacted


def test_local_docker_build_provider_redacts_secrets_split_across_chunks(
    tmp_path: Path,
) -> None:
    client = MagicMock()
    client.api.build.return_value = iter(
        [
            {"stream": "AUTH_SECRET_KEY="},
            {"stream": "split-secret-value-123\n"},
            {"stream": "done\n"},
        ]
    )
    client.images.get.return_value = SimpleNamespace(
        id="sha256:9999", attrs={"RepoDigests": []}
    )

    builder = LocalDockerBuildProvider(client=client)
    result = builder.build_image(
        BuildSpec(
            context_dir=_context(tmp_path),
            dockerfile_rel_path="Dockerfile",
            image_tag="clouddeploy/demo:build-split",
        )
    )
    assert "split-secret-value-123" not in result.logs
    assert "[REDACTED]" in result.logs


def test_local_docker_build_provider_passes_hardening_options(tmp_path: Path) -> None:
    client = MagicMock()
    client.api.build.return_value = iter([{"stream": "Successfully built\n"}])
    client.images.get.return_value = SimpleNamespace(
        id="sha256:hard", attrs={"RepoDigests": []}
    )

    builder = LocalDockerBuildProvider(client=client)
    builder.build_image(
        BuildSpec(
            context_dir=_context(tmp_path),
            dockerfile_rel_path="Dockerfile",
            image_tag="clouddeploy/demo:build-hard",
            timeout_seconds=45,
            memory_limit_bytes=256 * 1024 * 1024,
        )
    )
    kwargs = client.api.build.call_args.kwargs
    assert kwargs["pull"] is False
    assert kwargs["use_config_proxy"] is False
    assert kwargs["rm"] is True
    assert kwargs["forcerm"] is True
    assert kwargs["timeout"] == 45
    assert kwargs["container_limits"] == {
        "memory": 256 * 1024 * 1024,
        "memswap": 256 * 1024 * 1024,
    }


def test_local_docker_build_provider_closes_stream_and_cleans_image_on_timeout(
    tmp_path: Path,
) -> None:
    stream = _BlockingClosableStream()
    client = MagicMock()
    client.api.build.return_value = stream

    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildTimeoutError):
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-timeout",
                timeout_seconds=1,
            )
        )
    assert stream.closed.is_set()
    client.images.remove.assert_called_once_with(
        "clouddeploy/demo:build-timeout", force=True
    )


def test_local_docker_build_provider_cleans_partial_image_on_error_event(
    tmp_path: Path,
) -> None:
    client = MagicMock()
    client.api.build.return_value = iter(
        [{"error": "boom", "errorDetail": {"message": "build boom"}}]
    )
    builder = LocalDockerBuildProvider(client=client)
    with pytest.raises(BuildExecutionError, match="build boom"):
        builder.build_image(
            BuildSpec(
                context_dir=_context(tmp_path),
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-err",
            )
        )
    client.images.remove.assert_called_once_with(
        "clouddeploy/demo:build-err", force=True
    )


def test_local_docker_build_provider_rejects_symlink_dockerfile(tmp_path: Path) -> None:
    ctx = tmp_path / "ctx"
    ctx.mkdir()
    real_file = tmp_path / "real-dockerfile"
    real_file.write_text("FROM alpine:3.20\n", encoding="utf-8")
    link = ctx / "Dockerfile"
    try:
        link.symlink_to(real_file)
    except (OSError, NotImplementedError):
        pytest.skip("OS does not permit creating symbolic links without elevation.")

    builder = LocalDockerBuildProvider(client=MagicMock())
    with pytest.raises(BuildValidationError, match="symbolic link"):
        builder.build_image(
            BuildSpec(
                context_dir=ctx,
                dockerfile_rel_path="Dockerfile",
                image_tag="clouddeploy/demo:build-link",
            )
        )
