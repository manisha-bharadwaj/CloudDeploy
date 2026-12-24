"""Integration test for LocalDockerBuildProvider against a real Docker Engine.

Auto-skips when Docker Engine is unavailable or the local base image is missing.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import docker
import pytest

from app.providers.build import BuildSpec
from app.providers.build.docker import LocalDockerBuildProvider
from app.providers.runtime import ImageNotFoundError
from app.providers.runtime.docker import LocalDockerProvider

BASE_IMAGE = "alpine:3.20"


def test_real_docker_build_from_context(tmp_path: Path) -> None:
    runtime = LocalDockerProvider()
    if not runtime.ping():
        pytest.skip("Docker Engine is not available for build integration tests.")
    try:
        runtime.inspect_image(BASE_IMAGE)
    except ImageNotFoundError:
        pytest.skip(f"Base image '{BASE_IMAGE}' is not present locally.")

    context_dir = tmp_path / "sample-app"
    context_dir.mkdir()
    (context_dir / "Dockerfile").write_text(
        f"FROM {BASE_IMAGE}\n"
        "RUN echo clouddeploy-build-ok > /ok.txt\n"
        'CMD ["cat", "/ok.txt"]\n',
        encoding="utf-8",
    )

    tag = f"clouddeploy-it/build-{uuid.uuid4().hex[:8]}:v1"
    builder = LocalDockerBuildProvider()
    docker_client = docker.from_env()
    try:
        result = builder.build_image(
            BuildSpec(
                context_dir=context_dir,
                dockerfile_rel_path="Dockerfile",
                image_tag=tag,
                timeout_seconds=120,
            )
        )
        assert result.image_tag == tag
        assert result.image_id.startswith("sha256:")
        assert result.duration_ms >= 0
        assert "FROM" in result.logs
    finally:
        try:
            docker_client.images.remove(tag, force=True)
        except Exception:
            pass


def test_real_docker_build_timeout_aborts_and_leaves_no_image(tmp_path: Path) -> None:
    import time
    from app.providers.build import BuildTimeoutError

    runtime = LocalDockerProvider()
    if not runtime.ping():
        pytest.skip("Docker Engine is not available for build integration tests.")
    try:
        runtime.inspect_image(BASE_IMAGE)
    except ImageNotFoundError:
        pytest.skip(f"Base image '{BASE_IMAGE}' is not present locally.")

    context_dir = tmp_path / "slow-app"
    context_dir.mkdir()
    (context_dir / "Dockerfile").write_text(
        f"FROM {BASE_IMAGE}\nRUN sleep 20\n",
        encoding="utf-8",
    )

    tag = f"clouddeploy-it/timeout-{uuid.uuid4().hex[:8]}:v1"
    builder = LocalDockerBuildProvider()
    docker_client = docker.from_env()
    start = time.monotonic()
    try:
        with pytest.raises(BuildTimeoutError):
            builder.build_image(
                BuildSpec(
                    context_dir=context_dir,
                    dockerfile_rel_path="Dockerfile",
                    image_tag=tag,
                    timeout_seconds=2,
                )
            )
        elapsed = time.monotonic() - start
        assert elapsed < 12, f"Timed-out build did not abort promptly ({elapsed:.1f}s)"
        with pytest.raises(ImageNotFoundError):
            runtime.inspect_image(tag)
    finally:
        try:
            docker_client.images.remove(tag, force=True)
        except Exception:
            pass
