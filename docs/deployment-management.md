# Deployment History, Rollback, Logs & Monitoring (Step 9)

CloudDeploy provides lifecycle management, rollback, bounded redacted logs,
Server-Sent Events (SSE), configurable HTTP health checks, lightweight Docker
resource stats, and retention cleanup.

## API Endpoints

All endpoints require Bearer authentication and enforce owner-only access (`404`
for cross-user requests).

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/api/v1/projects/{project_id}/deployments` | Paginated deployment history (optional `environment_id` filter). |
| `GET` | `/api/v1/projects/{project_id}/routes` | Generated hostnames, URLs, and routing status per environment. |
| `GET` | `/api/v1/projects/{project_id}/health` | Per-environment active deployment, route, health check, and latest metrics. |
| `GET` | `/api/v1/deployments/{deployment_id}` | Deployment status, routing info, and persisted events. |
| `GET` | `/api/v1/deployments/{deployment_id}/events` | Paginated timestamped lifecycle events. |
| `GET` | `/api/v1/deployments/{deployment_id}/events/stream` | SSE stream of persisted events (`?once=true` for snapshot). |
| `POST` | `/api/v1/deployments/{deployment_id}/stop` | Stops a `RUNNING` deployment and removes its active route. |
| `POST` | `/api/v1/deployments/{deployment_id}/restart` | Restarts container, re-checks HTTP health, and updates route. |
| `POST` | `/api/v1/deployments/{deployment_id}/rollback` | Queues a rollback deployment reusing a previous successful image (`202 Accepted`). |
| `DELETE` | `/api/v1/deployments/{deployment_id}` | Removes container and route (if active) and marks `DELETED` (`204`). |
| `GET` | `/api/v1/deployments/{deployment_id}/logs` | Bounded, redacted logs (`source=all|build|runtime`, `tail`, `offset`, `limit`, `download=true`). |
| `GET` | `/api/v1/deployments/{deployment_id}/health` | Container status, restart count, and HTTP health check (`live=true|false`). |
| `GET` | `/api/v1/deployments/{deployment_id}/metrics` | Lightweight CPU/memory/PID/restart metrics (`live=true|false`). |

## Rollback behavior & limitations

- Rollback selects a previously successful deployment (`STOPPED` or non-active `RUNNING`), verifies its image still exists on Docker Engine, and queues a new versioned deployment referencing that retained image **without rebuilding source**.
- Traffic is switched in Traefik only **after** the rolled-back container starts and passes HTTP health verification.
- The currently active healthy deployment is not stopped if the replacement fails.
- **Limitation:** Rollback redeploys a previous container image only. It does **not** reverse database migrations, external API mutations, or persistent data changes.

## Retention & cleanup defaults

- `RETENTION_DAYS=7`: `cleanup_retention_and_images()` (and Celery task `clouddeploy.deployments.cleanup`) deletes `health_checks` and `metric_samples` older than 7 days.
- `IMAGE_RETENTION_COUNT=5`: protects every active/in-flight deployment's image plus the 5 most recent successful deployments/builds per project before removing unreferenced build images.
- Deleting a project (`DELETE /api/v1/projects/{id}`), environment (`DELETE /api/v1/environments/{id}`), or deployment removes its managed containers and Traefik route files.
