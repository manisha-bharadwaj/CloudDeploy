# Asynchronous Deployment Orchestration (Step 7)

CloudDeploy connects the Step 6 build pipeline and Step 5 local Docker runtime
through a Celery + Redis worker process and a centrally validated deployment
state machine.

> **Scope note:** Reverse-proxy routing and generated application URLs
> (Traefik) belong to Step 8. Rollback, runtime log streaming, HTTP health
> checks, and resource metrics belong to Step 9.

## Components

- State machine (pure domain, zero framework imports):
  - `backend/app/domain/deployments.py` (`DeploymentState`, `ALLOWED_TRANSITIONS`, `validate_transition`)
- Database models & Alembic migration:
  - `Deployment` (`deployments` table) & `DeploymentEvent` (`deployment_events` table)
  - Revision `c9a2f5e1d7b4`
- Orchestration service & API:
  - `backend/app/modules/deployments/` (`schemas.py`, `service.py`, `router.py`)
- Celery worker & Redis broker:
  - `backend/app/workers/celery_app.py`
  - `backend/app/workers/deployment_tasks.py` (`run_deployment_task`)
- Frontend UI:
  - `frontend/src/services/deployments.ts`
  - `frontend/src/features/deployments/ProjectDeploymentsSection.tsx`

## Running the worker locally

```powershell
cd backend
.\.venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=info --pool=solo
```

(`--pool=solo` is recommended on Windows; on Linux the default prefork pool works.)

## API Endpoints

All endpoints require authentication and enforce ownership (`404` for cross-user access).

| Method | Path | Behavior |
| --- | --- | --- |
| `POST` | `/api/v1/projects/{project_id}/deployments` | Creates a `QUEUED` deployment (`version` auto-incremented per project/environment), enqueues `clouddeploy.deployments.run`, and returns `202 Accepted`. Supports `idempotency_key`; rejects concurrent in-flight deployments for the same environment with `409`. |
| `GET` | `/api/v1/projects/{project_id}/deployments` | Paginated deployment history (`limit` 1–100 default 50, `offset` >= 0). |
| `GET` | `/api/v1/deployments/{deployment_id}` | Deployment status, `provider_metadata`, and persisted `events`. |
| `GET` | `/api/v1/deployments/{deployment_id}/events` | Paginated timestamped lifecycle events (`limit` 1–500 default 200). |
| `POST` | `/api/v1/deployments/{deployment_id}/cancel` | Cancels `QUEUED` deployments immediately or sets `CANCEL_REQUESTED` for in-progress deployments. |

## Reliability guarantees

- **Duplicate-task protection:** worker locks the deployment row with `SELECT ... FOR UPDATE`; terminal or already-`RUNNING` deployments are no-ops on redelivery.
- **Idempotency:** unique `(project_id, idempotency_key)` constraint returns the existing deployment without re-enqueueing.
- **Safe replacement:** prior `RUNNING` deployments on the same project/environment are only stopped and marked `STOPPED` *after* the new container starts and passes initial inspection. Failed builds or crashes leave the previous healthy deployment intact.
- **Bounded retries:** transient provider outages (`BuildUnavailableError`, `RuntimeUnavailableError`) retry with exponential backoff up to `DEPLOYMENT_MAX_RETRIES` (default `2`).
- **Stale-job reconciliation:** `reconcile_stale_deployments()` marks inactive in-flight deployments older than `DEPLOYMENT_STALE_TIMEOUT_SECONDS` (default `900s`) as `FAILED` with a timestamped event.
