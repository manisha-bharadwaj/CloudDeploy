"""Local Docker Engine implementation of the RuntimeProvider contract."""

from __future__ import annotations

import logging
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

import docker
from docker import errors as docker_errors

from app.providers.runtime.base import (
    DEFAULT_STOP_TIMEOUT_SECONDS,
    ContainerMetrics,
    ContainerNotFoundError,
    ContainerSpec,
    ContainerStatus,
    HealthCheckResult,
    ImageInfo,
    ImageNotFoundError,
    LogOptions,
    RuntimeCapabilities,
    RuntimeInfo,
    RuntimeOperationError,
    RuntimeUnavailableError,
    RuntimeValidationError,
)

logger = logging.getLogger(__name__)

MANAGED_LABEL_KEY = "clouddeploy.managed"
MANAGED_LABEL_VALUE = "true"
DEFAULT_DOCKER_TIMEOUT_SECONDS = 30
_NETWORK_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_HEALTH_PATH_PATTERN = re.compile(r"^/[A-Za-z0-9._~/?=&-]*$")
_NANO_CPU_FACTOR = 1_000_000_000
_STATUS_CODE_PATTERN = re.compile(r"\b([1-5][0-9]{2})\b")

# Safe POSIX sh probe passed target URL via env vars (never interpolated).
_EXEC_HEALTH_SCRIPT = (
    'URL="http://127.0.0.1:${CD_PORT}${CD_PATH}"; '
    'if command -v curl >/dev/null 2>&1; then '
    'curl -sS -o /dev/null -w "%{http_code}" --max-time "${CD_TIMEOUT}" "$URL"; '
    'elif command -v wget >/dev/null 2>&1; then '
    'wget -S -O /dev/null -T "${CD_TIMEOUT}" "$URL" 2>&1 | awk "/^  HTTP\\//{code=\\$2} END{print code}"; '
    'elif command -v python3 >/dev/null 2>&1; then '
    'python3 -c "import os,urllib.request,urllib.error; '
    'u=\'http://127.0.0.1:\'+os.environ[\'CD_PORT\']+os.environ[\'CD_PATH\']; '
    't=int(os.environ[\'CD_TIMEOUT\']); '
    'exec(\'try:\\n r=urllib.request.urlopen(u,timeout=t); print(r.status)\\n'
    'except urllib.error.HTTPError as e:\\n print(e.code)\')"; '
    'elif command -v node >/dev/null 2>&1; then '
    'node -e "const h=require(\'http\');'
    'const r=h.get({host:\'127.0.0.1\',port:process.env.CD_PORT,path:process.env.CD_PATH,timeout:process.env.CD_TIMEOUT*1000},'
    'res=>{console.log(res.statusCode);res.resume();});'
    'r.on(\'error\',()=>process.exit(1));"; '
    'else echo "NO_HTTP_CLIENT"; exit 127; fi'
)
_LOCAL_CAPABILITIES = RuntimeCapabilities(
    supports_replicas=False,
    supports_rolling_update=False,
    supports_blue_green=False,
    supports_native_health_checks=True,
    supports_remote_logs=False,
    supports_resource_metrics=True,
)


def _is_connection_error(error: Exception) -> bool:
    """Heuristically identify Docker daemon connectivity failures."""
    # docker.errors.APIError inherits from requests.HTTPError -> OSError,
    # so HTTP-level Docker API errors must not be misclassified as outages.
    if isinstance(error, docker_errors.APIError):
        return False
    if isinstance(error, (ConnectionError, TimeoutError, OSError)):
        return True
    cause = getattr(error, "__cause__", None)
    if isinstance(cause, (ConnectionError, TimeoutError, OSError)):
        return True
    message = str(error).lower()
    return any(
        marker in message
        for marker in (
            "connection refused",
            "cannot connect to the docker daemon",
            "docker desktoplinuxengine",
            "file not found",
            "error while fetching server api version",
            "system cannot find the file specified",
        )
    )


class LocalDockerProvider:
    """Manage single-host Docker containers through the Docker SDK for Python.

    All created containers run unprivileged, with dropped Linux capabilities,
    `no-new-privileges`, explicit CPU/memory/PID limits, no swap overflow, and
    no host filesystem or Docker socket mounts.
    """

    def __init__(
        self,
        *,
        client: Any | None = None,
        base_url: str | None = None,
        timeout: int = DEFAULT_DOCKER_TIMEOUT_SECONDS,
    ) -> None:
        if timeout <= 0:
            raise RuntimeValidationError("Docker client timeout must be greater than 0.")
        self._client = client
        self._base_url = base_url
        self._timeout = timeout

    @property
    def capabilities(self) -> RuntimeCapabilities:
        return _LOCAL_CAPABILITIES

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            if self._base_url:
                self._client = docker.DockerClient(
                    base_url=self._base_url, timeout=self._timeout
                )
            else:
                self._client = docker.from_env(timeout=self._timeout)
            return self._client
        except (docker_errors.DockerException, OSError) as error:
            raise RuntimeUnavailableError(
                "Docker Engine is unavailable or could not be initialized."
            ) from error

    def _translate_error(self, error: docker_errors.DockerException, action: str) -> Exception:
        if isinstance(error, docker_errors.ImageNotFound):
            return ImageNotFoundError(f"Docker image not found during {action}.")
        if isinstance(error, docker_errors.NotFound):
            return ContainerNotFoundError(f"Docker resource not found during {action}.")
        if _is_connection_error(error):
            return RuntimeUnavailableError(f"Docker Engine unavailable during {action}.")
        return RuntimeOperationError(f"Docker operation failed during {action}: {error}")

    def ping(self) -> bool:
        try:
            return bool(self._get_client().ping())
        except (docker_errors.DockerException, RuntimeUnavailableError, OSError):
            return False

    def get_engine_info(self) -> RuntimeInfo:
        client = self._get_client()
        try:
            version = client.version()
        except docker_errors.DockerException as error:
            raise self._translate_error(error, "engine version inspection") from error

        return RuntimeInfo(
            provider="docker",
            engine_version=str(version.get("Version", "")),
            api_version=str(version.get("ApiVersion", "")),
            os=str(version.get("Os", "")),
            architecture=str(version.get("Arch", "")),
        )

    def ensure_network(self, name: str) -> str:
        if not name or not _NETWORK_NAME_PATTERN.match(name):
            raise RuntimeValidationError(
                "Network name must start with an alphanumeric character and contain "
                "only letters, digits, underscores, dots, or hyphens."
            )
        client = self._get_client()
        try:
            existing = client.networks.get(name)
            return str(existing.id)
        except docker_errors.NotFound:
            pass
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"network lookup '{name}'") from error

        try:
            created = client.networks.create(
                name=name,
                driver="bridge",
                check_duplicate=True,
                labels={MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE},
            )
            logger.info("Created Docker network", extra={"network": name})
            return str(created.id)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"network creation '{name}'") from error

    def inspect_image(self, image_ref: str) -> ImageInfo:
        if not image_ref or not image_ref.strip():
            raise RuntimeValidationError("Image reference must not be empty.")
        client = self._get_client()
        try:
            image = client.images.get(image_ref)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"image inspection '{image_ref}'") from error

        attrs = getattr(image, "attrs", {}) or {}
        tags = tuple(getattr(image, "tags", None) or attrs.get("RepoTags") or ())
        digests = tuple(attrs.get("RepoDigests") or ())
        return ImageInfo(
            image_id=str(getattr(image, "id", "") or attrs.get("Id", "")),
            tags=tags,
            repo_digests=digests,
            size_bytes=int(attrs.get("Size", 0) or 0),
            created=attrs.get("Created"),
        )

    def _build_container_kwargs(self, spec: ContainerSpec) -> dict[str, Any]:
        labels = {**spec.labels, MANAGED_LABEL_KEY: MANAGED_LABEL_VALUE}
        kwargs: dict[str, Any] = {
            "image": spec.image,
            "name": spec.name,
            "detach": True,
            "environment": dict(spec.env_vars),
            "labels": labels,
            "privileged": False,
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],
            "nano_cpus": max(1, int(round(spec.cpu_limit * _NANO_CPU_FACTOR))),
            "mem_limit": spec.memory_limit_bytes,
            "memswap_limit": spec.memory_limit_bytes,
            "pids_limit": spec.pids_limit,
        }
        if spec.command is not None:
            kwargs["command"] = list(spec.command)
        if spec.network_name is not None:
            kwargs["network"] = spec.network_name
        if spec.host_port is not None:
            # Bind only to loopback when an explicit host port is requested.
            kwargs["ports"] = {f"{spec.container_port}/tcp": ("127.0.0.1", spec.host_port)}
        return kwargs

    def create_container(self, spec: ContainerSpec) -> str:
        client = self._get_client()
        kwargs = self._build_container_kwargs(spec)
        try:
            container = client.containers.create(**kwargs)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"container creation '{spec.name}'") from error

        container_id = str(container.id)
        logger.info(
            "Created Docker container",
            extra={
                "container_id": container_id[:12],
                "container_name": spec.name,
                "image": spec.image,
                "cpu_limit": spec.cpu_limit,
                "memory_limit_bytes": spec.memory_limit_bytes,
                "pids_limit": spec.pids_limit,
                "env_var_count": len(spec.env_vars),
                "network": spec.network_name,
            },
        )
        return container_id

    def start_container(self, container_id: str) -> None:
        container = self._get_container(container_id, "container start")
        try:
            container.start()
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"container start '{container_id}'") from error
        logger.info("Started Docker container", extra={"container_id": container_id[:12]})

    def inspect_container(self, container_id: str) -> ContainerStatus:
        container = self._get_container(container_id, "container inspection")
        try:
            container.reload()
        except docker_errors.DockerException as error:
            raise self._translate_error(
                error, f"container inspection '{container_id}'"
            ) from error

        attrs = getattr(container, "attrs", {}) or {}
        state = attrs.get("State") or {}
        config = attrs.get("Config") or {}
        status_text = str(state.get("Status") or getattr(container, "status", "unknown"))
        raw_exit_code = state.get("ExitCode")
        exit_code = int(raw_exit_code) if isinstance(raw_exit_code, int) else None

        return ContainerStatus(
            container_id=str(getattr(container, "id", container_id)),
            name=str(attrs.get("Name") or getattr(container, "name", "")).lstrip("/"),
            image=str(config.get("Image", "")),
            state=status_text,
            running=bool(state.get("Running", status_text == "running")),
            exit_code=exit_code,
            restart_count=int(attrs.get("RestartCount", 0) or 0),
            started_at=state.get("StartedAt"),
            finished_at=state.get("FinishedAt"),
            labels=dict(config.get("Labels") or {}),
        )

    def stop_container(
        self, container_id: str, timeout: int = DEFAULT_STOP_TIMEOUT_SECONDS
    ) -> None:
        if timeout < 0:
            raise RuntimeValidationError("Stop timeout must be >= 0 seconds.")
        container = self._get_container(container_id, "container stop")
        try:
            container.stop(timeout=timeout)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"container stop '{container_id}'") from error
        logger.info("Stopped Docker container", extra={"container_id": container_id[:12]})

    def restart_container(
        self, container_id: str, timeout: int = DEFAULT_STOP_TIMEOUT_SECONDS
    ) -> None:
        if timeout < 0:
            raise RuntimeValidationError("Restart timeout must be >= 0 seconds.")
        container = self._get_container(container_id, "container restart")
        try:
            container.restart(timeout=timeout)
        except docker_errors.DockerException as error:
            raise self._translate_error(
                error, f"container restart '{container_id}'"
            ) from error
        logger.info("Restarted Docker container", extra={"container_id": container_id[:12]})

    def get_logs(
        self, container_id: str, options: LogOptions | None = None
    ) -> list[str]:
        opts = options or LogOptions()
        container = self._get_container(container_id, "log retrieval")
        try:
            raw = container.logs(
                stdout=True,
                stderr=True,
                tail=opts.tail,
                since=opts.since,
                timestamps=opts.timestamps,
            )
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"log retrieval '{container_id}'") from error

        if isinstance(raw, (bytes, bytearray)):
            text = raw.decode("utf-8", errors="replace")
        else:
            text = str(raw)
        if not text:
            return []
        return text.splitlines()

    def stream_logs(
        self,
        container_id: str,
        options: LogOptions | None = None,
        *,
        follow: bool = False,
    ) -> "RuntimeLogStream":
        """Open a line-by-line streaming handle to container stdout/stderr."""
        opts = options or LogOptions()
        container = self._get_container(container_id, "log streaming")
        try:
            raw_stream = container.logs(
                stdout=True,
                stderr=True,
                stream=True,
                follow=follow,
                tail=opts.tail,
                since=opts.since,
                timestamps=opts.timestamps,
            )
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"log streaming '{container_id}'") from error
        return RuntimeLogStream(raw_stream)

    def remove_container(self, container_id: str, force: bool = False) -> None:
        container = self._get_container(container_id, "container removal")
        try:
            container.remove(force=force)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"container removal '{container_id}'") from error
        logger.info(
            "Removed Docker container",
            extra={"container_id": container_id[:12], "force": force},
        )

    def remove_image(self, image_ref: str, force: bool = False) -> None:
        if not image_ref or not image_ref.strip():
            raise RuntimeValidationError("Image reference must not be empty.")
        client = self._get_client()
        try:
            client.images.remove(image=image_ref, force=force)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"image removal '{image_ref}'") from error
        logger.info(
            "Removed Docker image",
            extra={"image": image_ref, "force": force},
        )

    def _probe_http_url(self, url: str, timeout_seconds: int) -> HealthCheckResult:
        started = time.monotonic()
        checked_at = datetime.now(timezone.utc)
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
                code = int(getattr(response, "status", response.getcode()))
                latency_ms = int((time.monotonic() - started) * 1000)
                healthy = 200 <= code < 400
                return HealthCheckResult(
                    healthy=healthy,
                    status_code=code,
                    latency_ms=latency_ms,
                    detail=f"HTTP {code}",
                    checked_at=checked_at,
                )
        except urllib.error.HTTPError as error:
            latency_ms = int((time.monotonic() - started) * 1000)
            return HealthCheckResult(
                healthy=False,
                status_code=int(error.code),
                latency_ms=latency_ms,
                detail=f"HTTP {error.code}",
                checked_at=checked_at,
            )
        except Exception as error:
            latency_ms = int((time.monotonic() - started) * 1000)
            return HealthCheckResult(
                healthy=False,
                status_code=None,
                latency_ms=latency_ms,
                detail=f"Probe failed: {error}"[:500],
                checked_at=checked_at,
            )

    def check_http_health(
        self,
        container_id: str,
        port: int,
        path: str,
        timeout_seconds: int = 5,
    ) -> HealthCheckResult:
        if isinstance(port, bool) or not (1 <= port <= 65535):
            raise RuntimeValidationError("port must be between 1 and 65535.")
        if (
            not path
            or not _HEALTH_PATH_PATTERN.match(path)
            or ".." in path.split("?")[0].split("/")
        ):
            raise RuntimeValidationError(
                "Health check path must start with '/', contain no spaces, and contain no '..' segments."
            )
        if isinstance(timeout_seconds, bool) or timeout_seconds <= 0:
            raise RuntimeValidationError("timeout_seconds must be greater than 0.")

        checked_at = datetime.now(timezone.utc)
        container = self._get_container(container_id, "health check")
        try:
            container.reload()
        except docker_errors.DockerException as error:
            raise self._translate_error(
                error, f"health check '{container_id}'"
            ) from error

        attrs = getattr(container, "attrs", {}) or {}
        state = attrs.get("State") or {}
        status_text = str(state.get("Status") or getattr(container, "status", "unknown"))
        if not bool(state.get("Running", status_text == "running")):
            return HealthCheckResult(
                healthy=False,
                status_code=None,
                latency_ms=None,
                detail=f"Container is not running (state={status_text})",
                checked_at=checked_at,
            )

        network_settings = attrs.get("NetworkSettings") or {}
        ports = network_settings.get("Ports") or {}
        bindings = ports.get(f"{port}/tcp") or []
        for binding in bindings:
            host_ip = binding.get("HostIp")
            host_port = binding.get("HostPort")
            if host_port and host_ip in ("127.0.0.1", "0.0.0.0", ""):
                return self._probe_http_url(
                    f"http://127.0.0.1:{host_port}{path}", timeout_seconds
                )

        # Probe inside the container so no host port needs to be exposed.
        started = time.monotonic()
        try:
            exec_result = container.exec_run(
                cmd=["sh", "-c", _EXEC_HEALTH_SCRIPT],
                environment={
                    "CD_PORT": str(port),
                    "CD_PATH": path,
                    "CD_TIMEOUT": str(timeout_seconds),
                },
                demux=False,
            )
            exit_code = int(getattr(exec_result, "exit_code", 1))
            raw_output = getattr(exec_result, "output", b"") or b""
            output = (
                raw_output.decode("utf-8", errors="replace").strip()
                if isinstance(raw_output, (bytes, bytearray))
                else str(raw_output).strip()
            )
            latency_ms = int((time.monotonic() - started) * 1000)

            match = _STATUS_CODE_PATTERN.search(output)
            if match and "NO_HTTP_CLIENT" not in output:
                code = int(match.group(1))
                return HealthCheckResult(
                    healthy=200 <= code < 400,
                    status_code=code,
                    latency_ms=latency_ms,
                    detail=f"HTTP {code}",
                    checked_at=datetime.now(timezone.utc),
                )

            if exit_code == 127 or "NO_HTTP_CLIENT" in output:
                # Fallback to direct container bridge IP (works on Linux hosts).
                networks = network_settings.get("Networks") or {}
                for net_info in networks.values():
                    ip_addr = (net_info or {}).get("IPAddress")
                    if ip_addr:
                        return self._probe_http_url(
                            f"http://{ip_addr}:{port}{path}", timeout_seconds
                        )
                return HealthCheckResult(
                    healthy=False,
                    status_code=None,
                    latency_ms=latency_ms,
                    detail="No HTTP probe client (curl/wget/python3/node) available in container.",
                    checked_at=datetime.now(timezone.utc),
                )

            return HealthCheckResult(
                healthy=False,
                status_code=None,
                latency_ms=latency_ms,
                detail=(output or f"Health probe exited with code {exit_code}")[:500],
                checked_at=datetime.now(timezone.utc),
            )
        except docker_errors.DockerException as error:
            raise self._translate_error(
                error, f"health check exec '{container_id}'"
            ) from error

    def get_container_stats(self, container_id: str) -> ContainerMetrics:
        container = self._get_container(container_id, "container stats")
        try:
            raw = container.stats(stream=False)
        except docker_errors.DockerException as error:
            raise self._translate_error(
                error, f"container stats '{container_id}'"
            ) from error

        stats = raw if isinstance(raw, dict) else {}
        collected_at = datetime.now(timezone.utc)

        cpu_percent: float | None = None
        cpu_stats = stats.get("cpu_stats") or {}
        precpu_stats = stats.get("precpu_stats") or {}
        cpu_total = (cpu_stats.get("cpu_usage") or {}).get("total_usage")
        precpu_total = (precpu_stats.get("cpu_usage") or {}).get("total_usage")
        system_cpu = cpu_stats.get("system_cpu_usage")
        presystem_cpu = precpu_stats.get("system_cpu_usage")
        online_cpus = cpu_stats.get("online_cpus") or len(
            (cpu_stats.get("cpu_usage") or {}).get("percpu_usage") or []
        )
        if (
            isinstance(cpu_total, (int, float))
            and isinstance(precpu_total, (int, float))
            and isinstance(system_cpu, (int, float))
            and isinstance(presystem_cpu, (int, float))
            and online_cpus
        ):
            cpu_delta = cpu_total - precpu_total
            system_delta = system_cpu - presystem_cpu
            if system_delta > 0 and cpu_delta >= 0:
                cpu_percent = round((cpu_delta / system_delta) * online_cpus * 100.0, 2)

        memory_usage: int | None = None
        memory_limit: int | None = None
        memory_percent: float | None = None
        mem_stats = stats.get("memory_stats") or {}
        raw_usage = mem_stats.get("usage")
        raw_limit = mem_stats.get("limit")
        mem_detail = mem_stats.get("stats") or {}
        cache_bytes = mem_detail.get("inactive_file")
        if cache_bytes is None:
            cache_bytes = mem_detail.get("cache", 0)
        if isinstance(raw_usage, (int, float)):
            memory_usage = max(0, int(raw_usage) - int(cache_bytes or 0))
        if isinstance(raw_limit, (int, float)) and raw_limit > 0:
            memory_limit = int(raw_limit)
        if memory_usage is not None and memory_limit:
            memory_percent = round((memory_usage / memory_limit) * 100.0, 2)

        pids_raw = (stats.get("pids_stats") or {}).get("current")
        pids = int(pids_raw) if isinstance(pids_raw, (int, float)) else None

        rx_total = 0
        tx_total = 0
        has_net = False
        networks = stats.get("networks") or {}
        if isinstance(networks, dict):
            for net_metrics in networks.values():
                if isinstance(net_metrics, dict):
                    has_net = True
                    rx_total += int(net_metrics.get("rx_bytes", 0) or 0)
                    tx_total += int(net_metrics.get("tx_bytes", 0) or 0)

        return ContainerMetrics(
            cpu_percent=cpu_percent,
            memory_usage_bytes=memory_usage,
            memory_limit_bytes=memory_limit,
            memory_percent=memory_percent,
            pids=pids,
            network_rx_bytes=rx_total if has_net else None,
            network_tx_bytes=tx_total if has_net else None,
            collected_at=collected_at,
        )

    def _get_container(self, container_id: str, action: str) -> Any:
        if not container_id or not container_id.strip():
            raise RuntimeValidationError("Container identifier must not be empty.")
        client = self._get_client()
        try:
            return client.containers.get(container_id)
        except docker_errors.DockerException as error:
            raise self._translate_error(error, f"{action} '{container_id}'") from error


class RuntimeLogStream:
    """Line-by-line container log stream with safe close/abort on disconnect."""

    def __init__(self, raw_stream: Any) -> None:
        self._raw_stream = raw_stream
        self._closed = False

    def __iter__(self):
        pending = b""
        try:
            for chunk in self._raw_stream:
                if self._closed:
                    break
                if isinstance(chunk, str):
                    data = chunk.encode("utf-8", errors="replace")
                elif isinstance(chunk, (bytes, bytearray)):
                    data = bytes(chunk)
                else:
                    data = str(chunk).encode("utf-8", errors="replace")
                if not data:
                    continue
                pending += data
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    yield line.decode("utf-8", errors="replace").rstrip("\r")
            if pending and not self._closed:
                yield pending.decode("utf-8", errors="replace").rstrip("\r")
        finally:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        raw_handle = getattr(self._raw_stream, "_response", None) or getattr(
            self._raw_stream, "raw", None
        )
        for target in (raw_handle, self._raw_stream):
            close_fn = getattr(target, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
