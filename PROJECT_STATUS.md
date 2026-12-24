# CloudDeploy — Project Status and Agent Handoff

Last updated: 2026-12-25 (after benchmark reproducibility run, CI cache fix, and interview release finalization)

## 1. Project identity

- **Project:** CloudDeploy — self-service containerized HTTP application deployment platform.
- **Objective:** Let a developer register, create a project, upload source (ZIP with Dockerfile), build an image, deploy it asynchronously, reach it through a generated URL, and manage logs, health, versions, rollback, deprecation, and GitHub webhook triggers. Runs completely locally without an AWS account.
- **Current status:** Steps 1–10, Phase A–G engineering completion, white-and-blue SaaS frontend redesign, GitHub Actions CI workflow, secure GitHub webhooks, performance benchmark, and interview evidence bundle are implemented and verified locally. **AWS (Steps 11–13) is explicitly skipped.**

## 2. Authoritative documentation

| Document | Authority |
| --- | --- |
| `clouddeploy_product_specification.md` | Product scope, MUST requirements, exclusions, acceptance criteria. |
| `clouddeploy_architecture.md` | Technical architecture, module layout, provider contracts, state machine. |
| `clouddeploy_execution_plan.md` | Implementation order (14 steps) and exit gates. |
| `AGENTS.md` | Permanent coding-agent behavior and rules. |
| `PROJECT_STATUS.md` | Verified current implementation state (this file). |
| `README.md` | Setup, commands, environment variables. |
| `docs/development-conventions.md` | Coding, testing, and Git conventions. |
| `docs/decisions/ADR-001..003` | Accepted architecture decisions. |

If documents conflict, do not resolve the conflict silently. Report it and request approval.

## 3. Current milestone

- **Last completed step:** Final Engineering Completion & Step 14 (local): exact `25 MB` / `100 MB` ZIP limits, nesting depth & nested-ZIP rejection, user quotas, project deprecation lifecycle, uptime & crash detection, bounded `5 MiB` SSE log streaming, `2.5s` non-overlapping frontend polling, GitHub HMAC-SHA256 webhooks, `.github/workflows/ci.yml`, `scripts/benchmark_api.py`, and `docs/interview-evidence/`.
- **Current step:** none; complete for local standalone release.
- **Next pending step:** Optional GitHub push to trigger `.github/workflows/ci.yml` on GitHub Actions. AWS Steps 11–13 are explicitly skipped.
- **Approval status:** All local engineering and verification checks passed on 2026-12-24.
- **Stopping point:** Complete and waiting for user review.

## 4. Implementation progress

| Step | Name | Status |
| --- | --- | --- |
| 1 | Requirements and repository | VERIFIED |
| 2 | Local environment and skeleton | VERIFIED (Vitest deferred) |
| 3 | Authentication and authorization | VERIFIED |
| 4 | Project and environment management | VERIFIED |
| 5 | Local Docker runtime | VERIFIED |
| 6 | Source upload and build engine | VERIFIED |
| 7 | Asynchronous orchestration | VERIFIED |
| 8 | Networking and generated URLs | VERIFIED |
| 9 | History, rollback, logs, monitoring | VERIFIED |
| 10 | Standalone product completion | VERIFIED |
| 11 | AWS Free Tier eligibility gate | SKIPPED (out of scope) |
| 12 | AWS storage and registry adapters | SKIPPED (out of scope) |
| 13 | AWS EC2 Docker runtime | SKIPPED (out of scope) |
| 14 | Final integration, CI, webhooks, docs, release | VERIFIED LOCALLY (CI YAML valid; not yet run on GitHub) |

Status meanings: NOT STARTED, IN PROGRESS, IMPLEMENTED — UNVERIFIED, VERIFIED, BLOCKED.

## 5. Actual technology stack

Installed and actively used:

- Python 3.11.9; FastAPI 0.162.4; Uvicorn 0.54.0; python-dotenv 1.2.4; SQLAlchemy 2.1.8; Alembic 1.20.1; psycopg 3.3.9; pwdlib 0.3.1 with argon2-cffi 25.1.0 (Argon2id); PyJWT 2.15.1; `cryptography==51.0.1` (Fernet / `MultiFernet`); `docker==7.2.0`; `celery[redis]==5.7.0`; `redis==8.2.1`; pytest 9.2.0; httpx2 2.16.0.
- Node.js 22.19.0; npm 10.9.3; React 19.3.1; Vite 8.3.8; TypeScript 5.9.3; Tailwind CSS 4.3.5; Vitest 5.1.2; Testing Library; Playwright.
- PostgreSQL 16 (container), Redis 7 (container), Traefik v3.2 (container, file provider with inline bind-mount sync loop, no Docker socket), Docker Engine 29.9.2, Docker Compose v5.0.2.

Planned, not installed: boto3, GitHub Actions.

## 6. Repository structure

- `backend/app/api/` — `health.py` router and `dependencies.py` (`get_current_user`).
- `backend/app/core/` — `config.py` (validated settings), `logging.py` (JSON logs), `security.py` (Argon2id, JWT, refresh-token hashing), `encryption.py` (Fernet/`MultiFernet`), `rate_limit.py` (bounded sliding-window), `middleware.py` (pure ASGI security headers, request-ID, size limits, rate limits).
- `backend/app/domain/exceptions.py` — domain-level errors.
- `backend/app/infrastructure/database/` — `base.py`, `session.py` (engine, `get_db`), `models.py` (`User`, `RefreshToken`, `Project`, `Environment`, `EnvironmentVariable`, `Build`, `Deployment`, `DeploymentEvent`, `Domain`, `HealthCheck`, `MetricSample`, `AuditLog`).
- `backend/app/modules/auth/` — `schemas.py`, `service.py`, `router.py`, `throttle.py`.
- `backend/app/modules/users/router.py` — `/api/v1/users/me` and password change.
- `backend/app/modules/audit/` — `schemas.py`, `service.py`, `router.py` (`/api/v1/users/me/audit-logs`).
- `backend/app/modules/projects/` — `schemas.py`, `service.py`, `router.py` (CRUD + pagination + scoped resource/archive/image cleanup on delete).
- `backend/app/modules/environments/` — `schemas.py`, `service.py`, `router.py` (CRUD).
- `backend/app/modules/env_vars/` — `schemas.py`, `service.py`, `router.py` (encrypted env vars CRUD, masking, reserved-key validation).
- `backend/app/domain/` — `exceptions.py`, `deployments.py` (central state machine).
- `backend/app/modules/builds/` — `archive.py`, `schemas.py`, `service.py`, `router.py` (ZIP upload, validation, extraction, builds API).
- `backend/app/modules/deployments/` — `schemas.py`, `service.py`, `cleanup.py`, `router.py` (orchestrator, routing, rollback, logs/SSE, health, metrics, retention).
- `backend/app/workers/` — `celery_app.py`, `deployment_tasks.py` (`run_deployment_task`, `cleanup_retention_task`).
- `backend/app/providers/runtime/` — `base.py` (`RuntimeProvider` contract, models, exceptions) and `docker.py` (`LocalDockerProvider`).
- `backend/app/providers/routing/` — `base.py` (`RoutingProvider`, hostname validation/generation) and `traefik.py` (`TraefikFileRoutingProvider`).
- `backend/app/providers/storage/` — `base.py` (`StorageProvider`) and `local.py` (`LocalStorageProvider`).
- `backend/app/providers/build/` — `base.py` (`BuildProvider`, secret redaction) and `docker.py` (`LocalDockerBuildProvider`).
- `backend/migrations/` — Alembic environment and versions (`09311f48c781`, `76ad7aac3017`, `b4f8d2c1e9a3`, `c9a2f5e1d7b4`, `d4e7a9b2c1f8`, `e5f8b1c3d2a9`); `backend/alembic.ini`.
- `infrastructure/local/traefik/` — `traefik.yml` and watched `dynamic/` directory.
- `samples/` — `hello-alpine-http/`, `fastapi-hello/`, `README.md`.
- `backend/tests/` — includes `test_env_vars_and_hardening.py` and `test_e2e_local_journey_integration.py` in addition to Steps 2–9 suites.
- `docs/` — `local-docker-runtime.md`, `source-upload-and-build.md`, `async-deployment-orchestration.md`, `networking-and-routing.md`, `deployment-management.md`, `environment-variables.md`, `security.md`, `local-installation.md`, `local-troubleshooting.md`, `local-teardown.md`.
- `frontend/src/services/` — `health.ts`, `auth.ts`, `projects.ts`, `builds.ts`, `deployments.ts`, `envVars.ts`.
- `frontend/src/features/account/` — `AccountSettingsView.tsx`.
- `frontend/src/features/environments/` — `EnvironmentVariablesSection.tsx`.
- `frontend/src/__tests__/` and `frontend/e2e/` — Vitest unit tests and Playwright E2E test.
- `frontend/src/features/deployments/` — `ProjectDeploymentsSection.tsx`.
- `frontend/src/features/auth/` — `AuthForms.tsx` (login/register), `ProfilePanel.tsx`.
- `frontend/src/features/projects/` — `ProjectsView.tsx`, `ProjectDetailView.tsx`.
- `frontend/src/features/builds/` — `ProjectBuildsSection.tsx`.
- `docker-compose.yml` — PostgreSQL, Redis, and Traefik v3.2 (isolated `clouddeploy-apps` bridge network, loopback-only ports, health checks, volume `clouddeploy_postgres_data`, inline sync loop for Windows/macOS Docker Desktop bind-mount `fsnotify` reloads).
- `docs/decisions/` — ADR-001 modular monolith, ADR-002 control/data plane, ADR-003 provider adapters.

## 7. Implemented functionality

| Feature | Status | Locations | Verification | Result |
| --- | --- | --- | --- | --- |
| Backend `GET /health` | VERIFIED | `backend/app/api/health.py` | pytest + live request | 200 with service and environment |
| Env config validation | VERIFIED | `backend/app/core/config.py` | startup + pytest | Fails fast on invalid or missing values |
| Structured JSON logging | VERIFIED | `backend/app/core/logging.py` | server output | One JSON object per record |
| SQLAlchemy engine and `get_db` dependency | VERIFIED | `backend/app/infrastructure/database/session.py` | pytest integration run | Sessions open and close per request |
| Alembic migration `09311f48c781` | VERIFIED | `backend/migrations/versions/` | `alembic upgrade head`, `alembic current`, pytest | `users`, `refresh_tokens`, `alembic_version` present in PostgreSQL |
| Registration, login, refresh, logout | VERIFIED | `backend/app/modules/auth/router.py` | pytest + browser | 201/200/401/204 as expected |
| Password hashing (Argon2id) | VERIFIED | `backend/app/core/security.py` | pytest | Hashes start `$argon2id$`, salted, never equal the password |
| Refresh-token rotation and reuse rejection | VERIFIED | `backend/app/modules/auth/service.py` | pytest + browser | Old token rejected; reuse revokes the user's sessions |
| Protected current-user endpoint | VERIFIED | `backend/app/api/dependencies.py`, `backend/app/modules/users/router.py` | pytest | 401 without a token, 200 with a valid one; client-supplied `user_id` ignored |
| Login throttling | VERIFIED (unit path only) | `backend/app/modules/auth/throttle.py` | code + manual review | 429 after 5 failed attempts, per process |
| Frontend auth flow | VERIFIED in browser | `frontend/src/services/auth.ts`, `frontend/src/features/auth/` | manual browser run | Register, sign out, wrong-password error, sign in, session restored after reload |
| PostgreSQL / Redis containers | VERIFIED | `docker-compose.yml` | `docker compose ps`, `pg_isready`, `redis-cli ping` | Both healthy |

## 8. Database state

- **Engine:** PostgreSQL 16 container, development database `clouddeploy`, user `clouddeploy`.
- **Configuration:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `DATABASE_URL` (`postgresql+psycopg://`), `TEST_DATABASE_NAME`.
- **Tables:** 14 application tables (`users`, `refresh_tokens`, `projects`, `environments`, `environment_variables`, `builds`, `deployments`, `deployment_events`, `domains`, `health_checks`, `metric_samples`, `audit_logs`, `github_connections`, `webhook_deliveries`) plus `alembic_version`.
- **Applied revision:** `f6a9c2d4e3b1` (head; 7 migrations total: `09311f48c781`, `76ad7aac3017`, `b4f8d2c1e9a3`, `c9a2f5e1d7b4`, `d4e7a9b2c1f8`, `e5f8b1c3d2a9`, `f6a9c2d4e3b1`).
- **Migration commands:** `cd backend && .\.venv\Scripts\python.exe -m alembic upgrade head` (macOS/Linux: `.venv/bin/python -m alembic upgrade head`).
- **Migrations verified:** yes — applied to the development database and to the test database by the test suite.

## 9. API inventory

| Method | Path | Auth | Status |
| --- | --- | --- | --- |
| GET | `/health` | None | Verified (unit test) |
| POST | `/api/v1/auth/register` | None | Implemented |
| POST | `/api/v1/auth/login` | None | Implemented |
| POST | `/api/v1/auth/refresh` | HttpOnly refresh cookie | Implemented |
| POST | `/api/v1/auth/logout` | HttpOnly refresh cookie | Implemented |
| GET | `/api/v1/users/me` | Bearer access token | Implemented |
| POST | `/api/v1/users/me/password` | Bearer access token | Implemented |
| POST | `/api/v1/projects` | Bearer access token | Implemented |
| GET | `/api/v1/projects` (`limit`, `offset`) | Bearer access token | Implemented |
| GET | `/api/v1/projects/{project_id}` | Bearer access token | Implemented |
| PATCH | `/api/v1/projects/{project_id}` | Bearer access token | Implemented |
| DELETE | `/api/v1/projects/{project_id}` | Bearer access token | Implemented |
| POST | `/api/v1/projects/{project_id}/environments` | Bearer access token | Implemented |
| GET | `/api/v1/projects/{project_id}/environments` | Bearer access token | Implemented |
| GET | `/api/v1/environments/{environment_id}` | Bearer access token | Implemented |
| PATCH | `/api/v1/environments/{environment_id}` | Bearer access token | Implemented |
| DELETE | `/api/v1/environments/{environment_id}` | Bearer access token | Implemented |
| POST | `/api/v1/projects/{project_id}/builds` | Bearer access token | Implemented (Step 6) |
| GET | `/api/v1/projects/{project_id}/builds` (`limit`, `offset`) | Bearer access token | Implemented (Step 6) |
| GET | `/api/v1/builds/{build_id}` | Bearer access token | Implemented (Step 6) |
| DELETE | `/api/v1/builds/{build_id}` | Bearer access token | Implemented (Step 6) |
| POST | `/api/v1/projects/{project_id}/deployments` | Bearer access token | Implemented (Step 7) |
| GET | `/api/v1/projects/{project_id}/deployments` (`limit`, `offset`) | Bearer access token | Implemented (Step 7) |
| GET | `/api/v1/deployments/{deployment_id}` | Bearer access token | Implemented (Step 7) |
| GET | `/api/v1/deployments/{deployment_id}/events` | Bearer access token | Implemented (Step 7) |
| POST | `/api/v1/deployments/{deployment_id}/cancel` | Bearer access token | Implemented (Step 7) |
| GET | `/api/v1/projects/{project_id}/routes` | Bearer access token | Implemented (Step 8) |
| GET | `/api/v1/projects/{project_id}/health` | Bearer access token | Implemented (Step 9) |
| GET | `/api/v1/deployments/{deployment_id}/events/stream` | Bearer access token | Implemented (Step 9, SSE) |
| POST | `/api/v1/deployments/{deployment_id}/stop` | Bearer access token | Implemented (Step 9) |
| POST | `/api/v1/deployments/{deployment_id}/restart` | Bearer access token | Implemented (Step 9) |
| POST | `/api/v1/deployments/{deployment_id}/rollback` | Bearer access token | Implemented (Step 9) |
| DELETE | `/api/v1/deployments/{deployment_id}` | Bearer access token | Implemented (Step 9) |
| GET | `/api/v1/deployments/{deployment_id}/logs` | Bearer access token | Implemented (Step 9) |
| GET | `/api/v1/deployments/{deployment_id}/health` | Bearer access token | Implemented (Step 9) |
| GET | `/api/v1/deployments/{deployment_id}/metrics` | Bearer access token | Implemented (Step 9) |
| GET | `/api/v1/environments/{environment_id}/variables` | Bearer access token | Verified (Step 10) |
| POST | `/api/v1/environments/{environment_id}/variables` | Bearer access token | Verified (Step 10) |
| PATCH | `/api/v1/environment-variables/{variable_id}` | Bearer access token | Verified (Step 10) |
| DELETE | `/api/v1/environment-variables/{variable_id}` | Bearer access token | Verified (Step 10) |
| GET | `/api/v1/users/me/audit-logs` | Bearer access token | Verified (Step 10) |
| POST | `/api/v1/projects/{project_id}/deprecate` | Bearer access token | Verified |
| GET | `/api/v1/deployments/{deployment_id}/logs/stream` | Bearer access token | Verified (`5 MiB` bounded SSE) |
| PUT | `/api/v1/projects/{project_id}/github` | Bearer access token | Verified |
| GET | `/api/v1/projects/{project_id}/github` | Bearer access token | Verified |
| DELETE | `/api/v1/projects/{project_id}/github` | Bearer access token | Verified |
| POST | `/api/v1/webhooks/github/{project_id}` | `X-Hub-Signature-256` HMAC | Verified |

## 10. Configuration and environment

- Root `.env` (untracked, copied from `.env.example`) is read by Docker Compose, the backend (`python-dotenv`), Alembic, and the frontend (`envDir`).
- Required variables: `CLOUDDEPLOY_ENV`, `BACKEND_HOST`, `BACKEND_PORT`, `CORS_ALLOW_ORIGINS`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `REDIS_PORT`, `REDIS_URL`, `DATABASE_URL`, `TEST_DATABASE_NAME`, `AUTH_SECRET_KEY`, `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_LOGIN_MAX_ATTEMPTS`, `AUTH_LOGIN_LOCKOUT_SECONDS`, `ENCRYPTION_KEY`, `API_MAX_JSON_BODY_BYTES`, `API_RATE_LIMIT_PER_MINUTE`, `API_SENSITIVE_RATE_LIMIT_PER_MINUTE`, `AUDIT_RETENTION_DAYS`, `STORAGE_LOCAL_ROOT`, `BUILD_MAX_UPLOAD_BYTES`, `BUILD_TIMEOUT_SECONDS`, `ROUTING_BASE_DOMAIN`, `TRAEFIK_HTTP_PORT`, `TRAEFIK_DYNAMIC_DIR`, `HEALTH_CHECK_TIMEOUT_SECONDS`, `HEALTH_CHECK_STARTUP_ATTEMPTS`, `HEALTH_CHECK_STARTUP_INTERVAL_SECONDS`, `RETENTION_DAYS`, `IMAGE_RETENTION_COUNT`, `VITE_API_BASE_URL`.
- Services and ports: PostgreSQL `127.0.0.1:5432`, Redis `127.0.0.1:6379`, Traefik HTTP `127.0.0.1:8081`, API `127.0.0.1:8000`, Vite `127.0.0.1:5173`.
- Start: `docker compose up -d`; `cd backend && .\.venv\Scripts\python.exe -m alembic upgrade head`; `uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`; `.\.venv\Scripts\python.exe -m celery -A app.workers.celery_app worker --loglevel=info --pool=solo`; `cd frontend && npm run dev`.
- Stop: `Ctrl+C` in terminals, then `docker compose down`. Never `docker compose down -v`.
- Tests & verification (2026-12-24 / 2026-12-25):
  - Backend full suite (2026-12-24, unchanged app/test code): `234 passed, 1 skipped, 0 failed, 0 warnings` in `106.79s` (`0:01:46`). Skip: Windows symlink elevation in `tests/test_storage_and_build_providers_unit.py:400` (`test_local_docker_build_provider_rejects_symlink_dockerfile`).
  - Frontend (freshly re-run 2026-12-25): `npx tsc --noEmit` passed (`0` errors); `npx vitest run` `7 passed (7)` across 2 files (`11.10s`, harmless React `act(...)` warning in `pollingAndLifecycle.test.tsx`); `npm run build` passed (`386ms`, `dist/assets/index-DGg8OdQK.js` `305.38 kB`).
  - Playwright E2E (2026-12-24, unchanged app/test code): `1 passed (5.5s)` (`1440×900`, `768×1024`, `390×844` overflow checks).
  - API benchmark (reproduced `2026-12-24T19:43:47Z`, raw JSON `docs/interview-evidence/benchmark-results.json`, `200` reqs × `10` concurrency, single-worker Uvicorn without `--reload`, live PostgreSQL `16.16` cold boot `Up 5s`): **5/6** lightweight endpoints `< 300 ms` p95 (`40.46 – 248.10 ms`, `0.00%` error rate); `GET /api/v1/projects/{id}/health` measured `300.22 ms` p95 (`+0.22 ms`, vs `175.06 ms` on the earlier warm DB run).
  - Infrastructure (2026-12-25): `docker compose config --quiet` exit `0`; Postgres, Redis, and Traefik all `healthy`; `alembic current` is `f6a9c2d4e3b1 (head)`; `0` orphaned managed containers; Traefik dynamic dir clean (only `.gitkeep`).
  - CI workflow (2026-12-25): `.github/workflows/ci.yml` `cache-dependency-path` fixed to `backend/requirements*.txt`; fixed `.gitignore` unanchored `build/` rule excluding `backend/app/providers/build/` (`7cae489`). **Verified green on GitHub Actions:** run [`51659201711`](https://github.com/manisha-bharadwaj/CloudDeploy/actions/runs/51659201711) (`backend-ci`, `frontend-ci`, and `compose-and-e2e` all `success`).

## 11. Architecture decisions

Existing ADRs: ADR-001 modular monolith, ADR-002 control-plane/data-plane separation, ADR-003 provider adapters. No new ADR was required for Step 3: the architecture already prescribes Argon2id hashing, short-lived access tokens, hashed and rotated refresh tokens, revocation on logout, and secure cookie storage. Implementation choices made inside that mandate: `pwdlib` Argon2id, PyJWT HS256 access tokens, opaque random refresh tokens stored as SHA-256 hashes, `SameSite=Lax` HttpOnly cookie scoped to `/api/v1/auth`, in-process login throttling, and single-flight refresh in the frontend.

## 12. Git checkpoint

- **Branch:** `main`.
- **Latest commit in history:** `1ed2e9f` (Steps 1–10 changes are currently uncommitted in the working tree; confirm with `git status` before starting new work).
- **Earlier commits:** `8032a02` Step 3 auth, `9bde0a0` Step 2 skeleton, `c13561b` repository baseline.
- **Verified checks (post-merge `c8c42ef`):** Backend `234 passed, 1 skipped, 0 failed, 0 warnings` (`150.16s`); Alembic `f6a9c2d4e3b1 (head)` (7 migrations, 14 app tables); `docker compose config --quiet` valid; real Docker + Traefik + PG E2E journey test passed; frontend freshly verified via `tsc --noEmit`, Vitest (`7 passed`), `vite build` (`373ms`), and 5 real `1440×900` screenshots captured into `docs/images/`; reproduced API benchmark `5/6` `< 300 ms` p95 on cold DB boot (`GET /projects/{id}/health` `300.22 ms`, `0.00%` errors, raw artifact `docs/interview-evidence/benchmark-results.json`).

## 13. Known issues and deferred work

- Local Traefik routing serves HTTP only (`http://<hostname>:8081`); HTTPS requires a developer-owned public domain and TLS certificate configuration.
- On Windows/macOS Docker Desktop, host bind mounts do not reliably emit Linux `inotify` events inside containers; `docker-compose.yml` uses an inline 1-second POSIX `sh` sync loop from `/etc/traefik/dynamic-src` to container-local `/etc/traefik/dynamic` to work around this without mounting the Docker socket.
- Standard Docker builds execute `Dockerfile` instructions and are **not** a complete hostile-code sandbox. Also, closing the Docker HTTP stream cancels client waiting and cleans up partial images best-effort, but cannot forcibly guarantee instantaneous abort of an arbitrary `RUN` instruction on remote/BuildKit daemons without dedicated worker isolation.
- On unprivileged Windows hosts, `test_local_docker_build_provider_rejects_symlink_dockerfile` skips because OS symlink creation requires elevated privileges; it runs on Linux/CI or elevated Windows.
- Deleting a project now removes its containers, Traefik routes, stored source archives (scoped to `projects/{project_id}/`), and project-exclusive Docker images. Partial `StorageError` failures are logged without blocking remaining cleanup.
- Login throttling and API rate limiting are process-local (bounded memory + TTL eviction); multi-worker deployments require shared state (e.g., Redis).
- Refresh-token rotation uses `SELECT ... FOR UPDATE` to serialize concurrent DB requests; strict reuse detection can still revoke sessions if a client intentionally replays a rotated token.
- `User.refresh_tokens`, `User.projects`, and `Project.environments` use `lazy="selectin"`, causing extra eager queries on every authenticated request via `get_current_user` (acceptable at small scale; optimize later if needed).
- Deferred / skipped: AWS Steps 11–13 explicitly skipped for this standalone local release. GitHub Actions workflow `.github/workflows/ci.yml` is validated locally via PyYAML but has not yet been pushed to execute in GitHub Actions cloud runners. Automatic Dockerfile generation is intentionally excluded per Product Specification Section 6. GitHub webhooks cannot hit `127.0.0.1` directly without an external tunnel.

## 14. AWS status and cost restrictions

- AWS integration status: not started (Step 11 is the eligibility gate).
- AWS resources existing: none.
- AWS account plan verification: not performed.
- No AWS resource may be created without explicit approval and a verified zero-charge allowance. Do not upgrade the account plan. Allowed only after the gate: one EC2 instance, one region, one S3 bucket, one ECR repository, IAM roles. Never: RDS, load balancers, NAT Gateway, Elastic IP, Route 53, EFS, ElastiCache, CloudFront, ECS.

## 15. Next approved task

- **Step:** Review final engineering completion report; optionally commit and push changes to GitHub to run `.github/workflows/ci.yml` in GitHub Actions.
- **Prerequisites:** AWS remains explicitly skipped unless re-requested with a zero-charge verification gate.

## 16. Agent handoff instructions

1. Read `AGENTS.md`.
2. Read `PROJECT_STATUS.md`.
3. Inspect `git status` and the recent commits.
4. Verify the files relevant to the assigned task.
5. Consult the authoritative project documents only where needed.
6. Continue from the documented checkpoint; do not repeat completed work.
7. Ask before changing architectural decisions.
8. Update `PROJECT_STATUS.md` with verified results before stopping.
                                                                     