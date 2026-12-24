"""Local Docker Engine implementation of the BuildProvider contract.

Security limitation: standard Docker builds execute arbitrary commands inside
Dockerfile ``RUN`` instructions and are NOT a complete sandbox for hostile,
untrusted code. Accepting arbitrary public workloads requires dedicated,
isolated build workers (rootless Docker, gVisor, or microVMs) with restricted
network egress and no host credentials.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from pathlib import Path
from typing import Any

import docker
from docker import errors as docker_errors

from app.providers.build.base import (
    BuildExecutionError,
    BuildResult,
    BuildSpec,
    BuildTimeoutError,
    BuildUnavailableError,
    BuildValidationError,
    redact_build_logs,
)
from app.providers.runtime.docker import (
    DEFAULT_DOCKER_TIMEOUT_SECONDS,
    MANAGED_LABEL_KEY,
    MANAGED_LABEL_VALUE,
    _is_connection_error,
)

logger = logging.getLogger(__name__)

_STREAM_SENTINEL = object()


class _BoundedLogBuffer:
    """Accumulate redacted build log output up to a hard UTF-8 byte cap.

    Buffers the trailing incomplete line so secrets split across adjacent
    stream chunks are still caught by ``redact_build_logs``.
    """

    def __init__(self, max_bytes: int) -> None:
        self._max_bytes = max_bytes
        self._chunks: list[str] = []
        self._size_bytes = 0
        self._pending_line = ""
        self.truncated = False

    def _emit(self, text: str) -> None:
        if not text:
            return
        safe_text = redact_build_logs(text)
        encoded = safe_text.encode("utf-8", errors="replace")
        remaining = self._max_bytes - self._size_bytes
        if remaining <= 0:
            self.truncated = True
            return
        if len(encoded) > remaining:
            clipped = encoded[:remaining].decode("utf-8", errors="ignore")
            self._chunks.append(clipped)
            self._size_bytes += len(clipped.encode("utf-8"))
            self.truncated = True
            return
        self._chunks.append(safe_text)
        self._size_bytes += len(encoded)

    def append(self, text: str) -> None:
        if not text:
            return
        if self._size_bytes >= self._max_bytes:
            self.truncated = True
            return
        combined = self._pending_line + text
        if "\n" not in combined:
            # Flush overly long single lines so an attacker cannot grow pending memory.
            if len(combined.encode("utf-8", errors="replace")) >= self._max_bytes:
                self._pending_line = ""
                self._emit(combined)
            else:
                self._pending_line = combined
            return
        head, tail = combined.rsplit("\n", 1)
        self._pending_line = tail
        self._emit(head + "\n")

    def value(self) -> str:
        if self._pending_line:
            pending = self._pending_line
            self._pending_line = ""
            self._emit(pending)
        combined = redact_build_logs("".join(self._chunks))
        encoded = combined.encode("utf-8", errors="replace")
        if len(encoded) > self._max_bytes:
            self.truncated = True
            return encoded[: self._max_bytes].decode("utf-8", errors="ignore")
        return combined


def _close_stream_safely(stream: Any) -> None:
    """Close a Docker SDK build stream and abort its underlying socket if present."""
    if stream is None:
        return
    # Close the raw urllib3/socket handle first so a blocking read wakes up immediately.
    raw_candidates = [
        getattr(stream, "raw", None),
        getattr(getattr(stream, "gi_frame", None), "f_locals", {}).get("response")
        if hasattr(stream, "gi_frame")
        else None,
    ]
    for candidate in raw_candidates:
        if candidate is None:
            continue
        close_fn = getattr(candidate, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
    close_fn = getattr(stream, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _validate_build_context(spec: BuildSpec) -> tuple[Path, Path]:
    context_dir = Path(spec.context_dir).resolve()
    if not context_dir.is_dir():
        raise BuildValidationError("Build context directory does not exist.")
    rel = spec.dockerfile_rel_path.replace("\\", "/")
    if rel.startswith("/") or ".." in rel.split("/"):
        raise BuildValidationError("Dockerfile path escapes the build context.")
    candidate = context_dir / rel
    if candidate.is_symlink():
        raise BuildValidationError("Dockerfile must not be a symbolic link.")
    dockerfile = candidate.resolve()
    try:
        dockerfile.relative_to(context_dir)
    except ValueError as error:
        raise BuildValidationError(
            "Dockerfile path escapes the build context."
        ) from error
    if not dockerfile.is_file():
        raise BuildValidationError(
            f"Dockerfile '{spec.dockerfile_rel_path}' was not found in the build context."
        )
    return context_dir, dockerfile


class LocalDockerBuildProvider:
    """Build single-image Docker artifacts using the Docker SDK for Python."""

    def __init__(
        self,
        *,
        client: Any | None = None,
        base_url: str | None = None,
        timeout: int = DEFAULT_DOCKER_TIMEOUT_SECONDS,
    ) -> None:
        if timeout <= 0:
            raise BuildValidationError("Docker client timeout must be greater than 0.")
        self._client = client
        self._base_url = base_url
        self._timeout = timeout

    def _create_client(self, timeout_seconds: int) -> tuple[Any, bool]:
        if self._client is not None:
            return self._client, False
        effective_timeout = max(1, min(self._timeout, timeout_seconds))
        try:
            if self._base_url:
                client = docker.DockerClient(
                    base_url=self._base_url, timeout=effective_timeout
                )
            else:
                client = docker.from_env(timeout=effective_timeout)
            return client, True
        except (docker_errors.DockerException, OSError) as error:
            raise BuildUnavailableError(
                "Docker Engine is unavailable or could not be initialized."
            ) from error

    def _cleanup_image_best_effort(self, client: Any, image_tag: str) -> None:
        try:
            client.images.remove(image_tag, force=True)
        except Exception:
            pass

    def _stream_build_events(
        self,
        client: Any,
        context_dir: Path,
        spec: BuildSpec,
        event_queue: queue.Queue[Any],
        stop_event: threading.Event,
        stream_holder: list[Any],
        stream_lock: threading.Lock,
    ) -> None:
        stream: Any = None
        try:
            labels = {**spec.labels, MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE}
            stream = client.api.build(
                path=str(context_dir),
                dockerfile=spec.dockerfile_rel_path.replace("\\", "/"),
                tag=spec.image_tag,
                rm=True,
                forcerm=True,
                pull=False,
                use_config_proxy=False,
                timeout=spec.timeout_seconds,
                container_limits={
                    "memory": spec.memory_limit_bytes,
                    "memswap": spec.memory_limit_bytes,
                },
                decode=True,
                labels=labels,
            )
            with stream_lock:
                stream_holder.append(stream)
                already_stopped = stop_event.is_set()
            if already_stopped:
                _close_stream_safely(stream)
                return
            for event in stream:
                if stop_event.is_set():
                    break
                event_queue.put(("event", event))
        except Exception as error:  # pragma: no cover - forwarded to main thread
            if not stop_event.is_set():
                event_queue.put(("error", error))
        finally:
            _close_stream_safely(stream)
            event_queue.put(("done", _STREAM_SENTINEL))

    def build_image(self, spec: BuildSpec) -> BuildResult:
        context_dir, _ = _validate_build_context(spec)
        client, owns_client = self._create_client(spec.timeout_seconds)

        start_time = time.monotonic()
        deadline = start_time + spec.timeout_seconds
        log_buffer = _BoundedLogBuffer(spec.max_log_bytes)
        error_message: str | None = None
        stream_exception: Exception | None = None

        event_queue: queue.Queue[Any] = queue.Queue()
        stop_event = threading.Event()
        stream_lock = threading.Lock()
        stream_holder: list[Any] = []
        worker = threading.Thread(
            target=self._stream_build_events,
            args=(client, context_dir, spec, event_queue, stop_event, stream_holder, stream_lock),
            daemon=True,
        )
        worker.start()

        timed_out = False

        def _abort_active_stream() -> None:
            stop_event.set()
            with stream_lock:
                active = list(stream_holder)
            for stream in active:
                _close_stream_safely(stream)
            if owns_client:
                close_client = getattr(client, "close", None)
                if callable(close_client):
                    try:
                        close_client()
                    except Exception:
                        pass

        def _raise_timeout() -> None:
            nonlocal timed_out
            timed_out = True
            _abort_active_stream()
            worker.join(timeout=1.0)
            cleanup_client = client
            cleanup_owns = False
            if owns_client:
                try:
                    cleanup_client, cleanup_owns = self._create_client(5)
                except BuildUnavailableError:
                    cleanup_client = None
            if cleanup_client is not None:
                try:
                    self._cleanup_image_best_effort(cleanup_client, spec.image_tag)
                finally:
                    if cleanup_owns:
                        close_cleanup = getattr(cleanup_client, "close", None)
                        if callable(close_cleanup):
                            try:
                                close_cleanup()
                            except Exception:
                                pass
            duration_ms = int((time.monotonic() - start_time) * 1000)
            logger.warning(
                "Docker build timed out",
                extra={
                    "image_tag": spec.image_tag,
                    "timeout_seconds": spec.timeout_seconds,
                    "duration_ms": duration_ms,
                    "worker_stopped": not worker.is_alive(),
                },
            )
            raise BuildTimeoutError(
                f"Build exceeded the {spec.timeout_seconds}-second timeout.",
                logs=log_buffer.value(),
                log_truncated=log_buffer.truncated,
                duration_ms=duration_ms,
            )

        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _raise_timeout()
                try:
                    kind, payload = event_queue.get(timeout=min(remaining, 0.25))
                except queue.Empty:
                    continue

                if kind == "done":
                    if time.monotonic() >= deadline:
                        _raise_timeout()
                    break
                if kind == "error":
                    stream_exception = payload
                    break
                if kind == "event" and isinstance(payload, dict):
                    if "stream" in payload and payload["stream"] is not None:
                        log_buffer.append(str(payload["stream"]))
                    elif "status" in payload and payload["status"] is not None:
                        progress = payload.get("progress")
                        line = (
                            f"{payload['status']} {progress}\n"
                            if progress
                            else f"{payload['status']}\n"
                        )
                        log_buffer.append(line)
                    if "error" in payload and payload["error"]:
                        detail = payload.get("errorDetail") or {}
                        error_message = str(detail.get("message") or payload["error"]).strip()
                        log_buffer.append(f"ERROR: {error_message}\n")

            duration_ms = int((time.monotonic() - start_time) * 1000)

            if stream_exception is not None:
                if isinstance(stream_exception, docker_errors.DockerException) and _is_connection_error(
                    stream_exception
                ):
                    raise BuildUnavailableError(
                        "Docker Engine became unavailable during image build."
                    ) from stream_exception
                if isinstance(stream_exception, OSError) and not isinstance(
                    stream_exception, docker_errors.APIError
                ):
                    raise BuildUnavailableError(
                        "Docker Engine became unavailable during image build."
                    ) from stream_exception
                self._cleanup_image_best_effort(client, spec.image_tag)
                safe_error = redact_build_logs(str(stream_exception))
                raise BuildExecutionError(
                    f"Docker image build failed: {safe_error}",
                    logs=log_buffer.value(),
                    log_truncated=log_buffer.truncated,
                    duration_ms=duration_ms,
                ) from stream_exception

            if error_message is not None:
                self._cleanup_image_best_effort(client, spec.image_tag)
                safe_error = redact_build_logs(error_message)
                raise BuildExecutionError(
                    safe_error,
                    logs=log_buffer.value(),
                    log_truncated=log_buffer.truncated,
                    duration_ms=duration_ms,
                )

            try:
                image = client.images.get(spec.image_tag)
            except docker_errors.DockerException as error:
                raise BuildExecutionError(
                    "Build completed but the resulting image could not be inspected.",
                    logs=log_buffer.value(),
                    log_truncated=log_buffer.truncated,
                    duration_ms=duration_ms,
                ) from error

            attrs = getattr(image, "attrs", {}) or {}
            image_id = str(getattr(image, "id", "") or attrs.get("Id", ""))
            repo_digests = attrs.get("RepoDigests") or []
            image_digest = str(repo_digests[0]) if repo_digests else (image_id or None)

            logger.info(
                "Built Docker image",
                extra={
                    "image_tag": spec.image_tag,
                    "image_id": image_id[:24],
                    "duration_ms": duration_ms,
                    "log_truncated": log_buffer.truncated,
                },
            )
            return BuildResult(
                image_tag=spec.image_tag,
                image_id=image_id,
                image_digest=image_digest,
                duration_ms=duration_ms,
                logs=log_buffer.value(),
                log_truncated=log_buffer.truncated,
            )
        finally:
            stop_event.set()
            if not timed_out:
                worker.join(timeout=1.0)
            if owns_client:
                close_client = getattr(client, "close", None)
                if callable(close_client):
                    try:
                        close_client()
                    except Exception:
                        pass
