# Local Teardown Guide

## Stop application processes

Press `Ctrl+C` in the terminals running:
- FastAPI (`uvicorn`)
- Celery worker
- Vite dev server (`npm run dev`)

## Stop Docker infrastructure (preserving database data)

```powershell
docker compose down
```

> **Important:** Never run `docker compose down -v` unless you intentionally
> want to permanently erase the PostgreSQL volume (`clouddeploy_postgres_data`).

## Clean up leftover app containers, routes, or images

Deleting projects through the CloudDeploy UI/API automatically removes their:
- Docker containers
- Traefik dynamic route files (`infrastructure/local/traefik/dynamic/*.yml`)
- Stored ZIP source archives (`tmp/clouddeploy_storage/projects/<project_id>/`)
- Project-exclusive Docker images

To inspect any remaining CloudDeploy-managed containers manually:

```powershell
docker ps -a --filter "label=clouddeploy.managed=true"
```

To inspect local images built by CloudDeploy:

```powershell
docker images "clouddeploy/*"
```

## Full reset (destructive — only when intentionally wiping local state)

```powershell
docker compose down -v
Remove-Item -Recurse -Force tmp\clouddeploy_storage -ErrorAction SilentlyContinue
Remove-Item -Force infrastructure\local\traefik\dynamic\*.yml -ErrorAction SilentlyContinue
```
