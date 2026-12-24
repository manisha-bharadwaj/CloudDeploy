"""Unit tests for LocalDockerProvider health checks, stats, and image removal."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from docker import errors as docker_errors

from app.providers.runtime import ImageNotFoundError, RuntimeValidationError
from app.providers.runtime.docker import LocalDockerProvider


def test_check_http_health_exec_probe_healthy_and_unhealthy() -> None:
    client = MagicMock()
    container = MagicMock()
    container.attrs = {
        "State": {"Status": "running", "Running": True},
        "NetworkSettings": {"Ports": {}, "Networks": {}},
    }
    container.exec_run.return_value = SimpleNamespace(exit_code=0, output=b"200\n")
    client.containers.get.return_value = container

    provider = LocalDockerProvider(client=client)
    ok = provider.check_http_health("cid-1", 8000, "/health", timeout_seconds=3)
    assert ok.healthy is True
    assert ok.status_code == 200
    assert ok.latency_ms is not None
    assert container.exec_run.call_args.kwargs["environment"] == {
        "CD_PORT": "8000",
        "CD_PATH": "/health",
        "CD_TIMEOUT": "3",
    }

    container.exec_run.return_value = SimpleNamespace(exit_code=0, output=b"503\n")
    bad = provider.check_http_health("cid-1", 8000, "/health", timeout_seconds=3)
    assert bad.healthy is False
    assert bad.status_code == 503


def test_check_http_health_reports_stopped_container_without_exec() -> None:
    client = MagicMock()
    container = MagicMock()
    container.attrs = {
        "State": {"Status": "exited", "Running": False},
        "NetworkSettings": {"Ports": {}, "Networks": {}},
    }
    client.containers.get.return_value = container

    provider = LocalDockerProvider(client=client)
    result = provider.check_http_health("cid-1", 8000, "/health")
    assert result.healthy is False
    assert "exited" in result.detail
    container.exec_run.assert_not_called()


@pytest.mark.parametrize("bad_path", ["health", "/../secret", "/bad path"])
def test_check_http_health_rejects_invalid_paths(bad_path: str) -> None:
    provider = LocalDockerProvider(client=MagicMock())
    with pytest.raises(RuntimeValidationError):
        provider.check_http_health("cid-1", 8000, bad_path)


def test_get_container_stats_normalizes_cpu_memory_pids_and_network() -> None:
    client = MagicMock()
    container = MagicMock()
    container.stats.return_value = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 200_000_000},
            "system_cpu_usage": 2_000_000_000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100_000_000},
            "system_cpu_usage": 1_000_000_000,
        },
        "memory_stats": {
            "usage": 64 * 1024 * 1024,
            "limit": 256 * 1024 * 1024,
            "stats": {"inactive_file": 16 * 1024 * 1024},
        },
        "pids_stats": {"current": 7},
        "networks": {
            "eth0": {"rx_bytes": 1200, "tx_bytes": 3400},
        },
    }
    client.containers.get.return_value = container

    provider = LocalDockerProvider(client=client)
    metrics = provider.get_container_stats("cid-1")
    assert metrics.cpu_percent == 20.0
    assert metrics.memory_usage_bytes == 48 * 1024 * 1024
    assert metrics.memory_limit_bytes == 256 * 1024 * 1024
    assert metrics.memory_percent == 18.75
    assert metrics.pids == 7
    assert metrics.network_rx_bytes == 1200
    assert metrics.network_tx_bytes == 3400


def test_remove_image_calls_docker_and_maps_missing() -> None:
    client = MagicMock()
    provider = LocalDockerProvider(client=client)

    provider.remove_image("clouddeploy/demo:build-1")
    client.images.remove.assert_called_once_with(
        image="clouddeploy/demo:build-1", force=False
    )

    client.images.remove.side_effect = docker_errors.ImageNotFound("missing")
    with pytest.raises(ImageNotFoundError):
        provider.remove_image("clouddeploy/demo:missing")
