"""Integration tests for LocalDockerProvider against a real Docker Engine.

These tests skip automatically when Docker Engine is not running or unreachable.
"""

from __future__ import annotations

import uuid

import pytest

from app.providers.runtime import (
    ContainerNotFoundError,
    ContainerSpec,
    ImageNotFoundError,
    LogOptions,
)
from app.providers.runtime.docker import LocalDockerProvider

TEST_IMAGE = "alpine:3.20"


@pytest.fixture(scope="module")
def docker_provider() -> LocalDockerProvider:
    provider = LocalDockerProvider()
    if not provider.ping():
        pytest.skip("Docker Engine is not available for runtime integration tests.")
    return provider


def test_docker_engine_info(docker_provider: LocalDockerProvider) -> None:
    info = docker_provider.get_engine_info()
    assert info.provider == "docker"
    assert info.engine_version


def test_container_full_lifecycle(docker_provider: LocalDockerProvider) -> None:
    try:
        docker_provider.inspect_image(TEST_IMAGE)
    except ImageNotFoundError:
        pytest.skip(f"Test image '{TEST_IMAGE}' is not present locally.")

    container_name = f"clouddeploy-it-{uuid.uuid4().hex[:8]}"
    spec = ContainerSpec(
        name=container_name,
        image=TEST_IMAGE,
        container_port=8080,
        command=("sh", "-c", "echo clouddeploy-ready; sleep 30"),
        cpu_limit=0.25,
        memory_limit_bytes=64 * 1024 * 1024,
        pids_limit=64,
    )

    container_id = docker_provider.create_container(spec)
    try:
        docker_provider.start_container(container_id)
        status = docker_provider.inspect_container(container_id)
        assert status.running is True
        assert status.name == container_name

        logs = docker_provider.get_logs(
            container_id, LogOptions(tail=50, timestamps=False)
        )
        assert any("clouddeploy-ready" in line for line in logs)

        docker_provider.restart_container(container_id, timeout=5)
        assert docker_provider.inspect_container(container_id).running is True

        docker_provider.stop_container(container_id, timeout=5)
        assert docker_provider.inspect_container(container_id).running is False
    finally:
        docker_provider.remove_container(container_id, force=True)

    with pytest.raises(ContainerNotFoundError):
        docker_provider.inspect_container(container_id)
