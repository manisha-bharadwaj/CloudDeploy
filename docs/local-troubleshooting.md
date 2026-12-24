# Local Troubleshooting Guide

## Startup fails on `AUTH_SECRET_KEY` or `ENCRYPTION_KEY`

- Ensure `.env` exists at the repository root (not just inside `backend/`).
- Do not leave `change-me*` placeholders. Generate real values as shown in
  [local-installation.md](local-installation.md).

## Docker Engine unavailable (`errno=1455` or missing named pipe on Windows)

- Restart Docker Desktop and wait until `docker info` succeeds.
- If `errno=1455` occurs, free host RAM/close heavy apps before retrying.

## Traefik returns `404` for a deployed app

- Confirm `docker compose ps` shows `traefik` healthy.
- Confirm the deployment status is `RUNNING` and `routing_status` is `active`.
- On Windows/macOS Docker Desktop, the inline sync loop copies files from
  `/etc/traefik/dynamic-src` to `/etc/traefik/dynamic` every 1 second; allow
  ~1–2 seconds after route activation.
- If your local DNS/tool does not resolve `*.apps.localhost`, pass a `Host`
  header (`curl -H "Host: <hostname>" http://127.0.0.1:8081/`) or add a hosts
  entry mapping `<hostname>` to `127.0.0.1`.

## Deployment stuck in `QUEUED`

- Confirm the Celery worker process is running and connected to Redis
  (`docker compose exec redis redis-cli ping` → `PONG`).
- If Celery enqueue fails, the API automatically transitions the deployment to
  `FAILED` and returns `503` so the environment is not blocked.

## Rollback fails with "image no longer available"

- Rollback requires the previous deployment's Docker image to still exist
  locally. Upload the source archive and trigger a new build/deployment instead.

## Tests skip `test_local_docker_build_provider_rejects_symlink_dockerfile`

- On unprivileged Windows, creating OS symlinks requires elevated privileges.
  This test passes automatically on Linux/CI or elevated Windows shells.
