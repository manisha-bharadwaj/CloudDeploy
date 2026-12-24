# Local Docker Runtime Configuration (Step 5)

CloudDeploy controls the local Docker Engine through `LocalDockerProvider`,
which implements the provider-neutral `RuntimeProvider` contract:

- Contract and models: `backend/app/providers/runtime/base.py`
- Docker adapter: `backend/app/providers/runtime/docker.py`

## Prerequisites

- Docker Engine (or Docker Desktop) running locally.
- Python dependency `docker==7.2.0` (pinned in `backend/requirements.txt`).
- Optional environment variable `DOCKER_HOST` if connecting to a non-default
  Docker socket or named pipe; otherwise `docker.from_env()` is used.

## Supported operations

- Engine connectivity (`ping`) and version inspection (`get_engine_info`)
- Bridge network provisioning (`ensure_network`)
- Image inspection (`inspect_image`)
- Container create, start, inspect/status, stop, restart, bounded logs, and remove

## Security and resource defaults

Every container created by `LocalDockerProvider` applies:

- `privileged=False`
- `security_opt=["no-new-privileges:true"]`
- `cap_drop=["ALL"]`
- CPU limit: `0.5` cores default (`nano_cpus`)
- Memory limit: `256 MiB` default (`mem_limit` and matching `memswap_limit` to disable unbounded swap)
- PID limit: `128` default (`pids_limit`)
- No host filesystem mounts and no Docker socket mount (`ContainerSpec` does not accept `volumes`)
- Loopback-only binding (`127.0.0.1`) whenever a `host_port` is explicitly requested
- Label `clouddeploy.managed=true` on managed containers and networks
- Environment variable values are never written to application logs

## Error mapping

Docker SDK errors are translated to platform exceptions in `base.py`:

| Docker condition | Platform exception |
| --- | --- |
| Daemon unreachable / connection failure | `RuntimeUnavailableError` |
| Missing container or resource (`NotFound`) | `ContainerNotFoundError` |
| Missing image (`ImageNotFound`) | `ImageNotFoundError` |
| Invalid `ContainerSpec` / `LogOptions` / timeout | `RuntimeValidationError` |
| Other Docker API failures | `RuntimeOperationError` |

## Limitations

A standard Docker container is **not** a complete sandbox for hostile, untrusted
code. Production hostile-workload isolation would require stronger boundaries
(dedicated worker hosts, rootless Docker, gVisor, or microVMs).

## Running tests

- Mocked unit tests (no Docker required):
  `pytest tests/test_docker_runtime_unit.py`
- Real Docker integration tests (auto-skip when Docker Engine is unavailable):
  `pytest tests/test_docker_runtime_integration.py`
