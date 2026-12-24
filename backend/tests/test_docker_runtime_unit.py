"""Unit tests for RuntimeProvider contract and LocalDockerProvider using mocks."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from docker import errors as docker_errors

from app.providers.runtime import (
    ContainerNotFoundError,
    ContainerSpec,
    ImageNotFoundError,
    LogOptions,
    RuntimeOperationError,
    RuntimeProvider,
    RuntimeUnavailableError,
    RuntimeValidationError,
)
from app.providers.runtime.docker import (
    MANAGED_LABEL_KEY,
    MANAGED_LABEL_VALUE,
    LocalDockerProvider,
)


def _mock_client() -> MagicMock:
    client = MagicMock()
    client.ping.return_value = True
    client.version.return_value = {
        "Version": "29.9.2",
        "ApiVersion": "1.47",
        "Os": "linux",
        "Arch": "amd64",
    }
    return client


def test_local_docker_provider_satisfies_protocol() -> None:
    provider = LocalDockerProvider(client=_mock_client())
    assert isinstance(provider, RuntimeProvider)
    assert provider.capabilities.supports_native_health_checks is True
    assert provider.capabilities.supports_replicas is False


def test_ping_returns_true_when_reachable_and_false_on_error() -> None:
    client = _mock_client()
    provider = LocalDockerProvider(client=client)
    assert provider.ping() is True

    client.ping.side_effect = docker_errors.DockerException("connection refused")
    assert provider.ping() is False


def test_get_engine_info_normalizes_version_payload() -> None:
    provider = LocalDockerProvider(client=_mock_client())
    info = provider.get_engine_info()

    assert info.provider == "docker"
    assert info.engine_version == "29.9.2"
    assert info.api_version == "1.47"
    assert info.os == "linux"
    assert info.architecture == "amd64"


def test_ensure_network_reuses_existing_or_creates_bridge() -> None:
    client = _mock_client()
    existing = SimpleNamespace(id="net-existing")
    client.networks.get.return_value = existing
    provider = LocalDockerProvider(client=client)

    assert provider.ensure_network("clouddeploy-apps") == "net-existing"
    client.networks.create.assert_not_called()

    client.networks.get.side_effect = docker_errors.NotFound("missing")
    client.networks.create.return_value = SimpleNamespace(id="net-new")
    assert provider.ensure_network("clouddeploy-apps") == "net-new"
    client.networks.create.assert_called_once_with(
        name="clouddeploy-apps",
        driver="bridge",
        check_duplicate=True,
        labels={MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE},
    )


def test_inspect_image_normalizes_metadata_and_maps_missing() -> None:
    client = _mock_client()
    client.images.get.return_value = SimpleNamespace(
        id="sha256:abc123",
        tags=["demo:v1"],
        attrs={
            "RepoDigests": ["demo@sha256:abc123"],
            "Size": 1024,
            "Created": "2026-12-22T00:00:00Z",
        },
    )
    provider = LocalDockerProvider(client=client)

    info = provider.inspect_image("demo:v1")
    assert info.image_id == "sha256:abc123"
    assert info.tags == ("demo:v1",)
    assert info.repo_digests == ("demo@sha256:abc123",)
    assert info.size_bytes == 1024

    client.images.get.side_effect = docker_errors.ImageNotFound("not found")
    with pytest.raises(ImageNotFoundError):
        provider.inspect_image("missing:latest")


def test_create_container_enforces_security_limits_and_hides_env_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = _mock_client()
    client.containers.create.return_value = SimpleNamespace(id="abcdef1234567890")
    provider = LocalDockerProvider(client=client)
    spec = ContainerSpec(
        name="demo-web",
        image="demo:v1",
        container_port=8000,
        host_port=18000,
        env_vars={"API_SECRET": "super-secret-value"},
        cpu_limit=0.5,
        memory_limit_bytes=128 * 1024 * 1024,
        pids_limit=64,
        network_name="clouddeploy-apps",
        labels={"clouddeploy.project": "demo"},
    )

    with caplog.at_level(logging.INFO):
        container_id = provider.create_container(spec)

    assert container_id == "abcdef1234567890"
    kwargs = client.containers.create.call_args.kwargs
    assert kwargs["privileged"] is False
    assert kwargs["security_opt"] == ["no-new-privileges:true"]
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["nano_cpus"] == 500_000_000
    assert kwargs["mem_limit"] == 128 * 1024 * 1024
    assert kwargs["memswap_limit"] == 128 * 1024 * 1024
    assert kwargs["pids_limit"] == 64
    assert kwargs["ports"] == {"8000/tcp": ("127.0.0.1", 18000)}
    assert kwargs["network"] == "clouddeploy-apps"
    assert kwargs["labels"][MANAGED_LABEL_KEY] == MANAGED_LABEL_VALUE
    assert "volumes" not in kwargs
    assert "super-secret-value" not in caplog.text


def test_container_lifecycle_operations() -> None:
    client = _mock_client()
    container = MagicMock()
    container.id = "cid-1234567890"
    container.name = "demo-web"
    container.status = "running"
    container.attrs = {
        "Name": "/demo-web",
        "RestartCount": 1,
        "Config": {"Image": "demo:v1", "Labels": {MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE}},
        "State": {
            "Status": "running",
            "Running": True,
            "ExitCode": 0,
            "StartedAt": "2026-12-22T01:00:00Z",
            "FinishedAt": "0001-01-01T00:00:00Z",
        },
    }
    container.logs.return_value = b"line one\nline two\n"
    client.containers.get.return_value = container
    provider = LocalDockerProvider(client=client)

    provider.start_container("cid-1234567890")
    container.start.assert_called_once()

    status = provider.inspect_container("cid-1234567890")
    assert status.running is True
    assert status.state == "running"
    assert status.name == "demo-web"
    assert status.restart_count == 1
    assert status.exit_code == 0

    provider.stop_container("cid-1234567890", timeout=5)
    container.stop.assert_called_once_with(timeout=5)

    provider.restart_container("cid-1234567890", timeout=7)
    container.restart.assert_called_once_with(timeout=7)

    logs = provider.get_logs("cid-1234567890", LogOptions(tail=50, timestamps=False))
    assert logs == ["line one", "line two"]
    container.logs.assert_called_once_with(
        stdout=True, stderr=True, tail=50, since=None, timestamps=False
    )

    provider.remove_container("cid-1234567890", force=True)
    container.remove.assert_called_once_with(force=True)


def test_error_translation_maps_docker_exceptions() -> None:
    client = _mock_client()
    provider = LocalDockerProvider(client=client)

    client.containers.get.side_effect = docker_errors.NotFound("missing")
    with pytest.raises(ContainerNotFoundError):
        provider.inspect_container("missing")

    client.containers.get.side_effect = docker_errors.DockerException(
        "Error while fetching server API version: connection refused"
    )
    with pytest.raises(RuntimeUnavailableError):
        provider.inspect_container("cid")

    client.containers.get.side_effect = docker_errors.APIError("conflict")
    with pytest.raises(RuntimeOperationError):
        provider.inspect_container("cid")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "../bad", "image": "demo:v1", "container_port": 8000},
        {"name": "ok", "image": "", "container_port": 8000},
        {"name": "ok", "image": "demo:v1", "container_port": 0},
        {"name": "ok", "image": "demo:v1", "container_port": 8000, "host_port": 70000},
        {"name": "ok", "image": "demo:v1", "container_port": 8000, "cpu_limit": 0},
        {
            "name": "ok",
            "image": "demo:v1",
            "container_port": 8000,
            "cpu_limit": float("nan"),
        },
        {
            "name": "ok",
            "image": "demo:v1",
            "container_port": 8000,
            "cpu_limit": float("inf"),
        },
        {
            "name": "ok",
            "image": "demo:v1",
            "container_port": True,
        },
        {
            "name": "ok",
            "image": "demo:v1",
            "container_port": 8000,
            "memory_limit_bytes": 0,
        },
        {"name": "ok", "image": "demo:v1", "container_port": 8000, "pids_limit": 0},
        {
            "name": "ok",
            "image": "demo:v1",
            "container_port": 8000,
            "env_vars": {"BAD-KEY": "val"},
        },
    ],
)
def test_container_spec_rejects_invalid_values(kwargs: dict) -> None:
    with pytest.raises(RuntimeValidationError):
        ContainerSpec(**kwargs)


def test_log_options_rejects_unbounded_tail() -> None:
    with pytest.raises(RuntimeValidationError):
        LogOptions(tail=0)
    with pytest.raises(RuntimeValidationError):
        LogOptions(tail=20_000)


def test_local_docker_provider_validates_timeout() -> None:
    with pytest.raises(RuntimeValidationError):
        LocalDockerProvider(client=_mock_client(), timeout=0)


def test_local_docker_provider_maps_oserror_on_client_init(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.providers.runtime.docker.docker.from_env",
        lambda **kwargs: (_ for _ in ()).throw(OSError("pipe missing")),
    )
    provider = LocalDockerProvider()
    with pytest.raises(RuntimeUnavailableError):
        provider.get_engine_info()
