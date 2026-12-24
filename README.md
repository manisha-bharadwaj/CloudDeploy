# CloudDeploy Lite

**Self-Service Containerized HTTP Application Deployment Platform**

[![CloudDeploy CI](https://github.com/manisha-bharadwaj/CloudDeploy/actions/workflows/ci.yml/badge.svg)](https://github.com/manisha-bharadwaj/CloudDeploy/actions/workflows/ci.yml)

CloudDeploy Lite is a local-first, self-service application deployment platform inspired by Render and Heroku. Authenticated developers can create projects, manage encrypted environment variables, upload source code as validated ZIP archives, build Docker images, deploy containers asynchronously through Celery + Redis, route live HTTP traffic through Traefik, inspect logs/health/metrics, roll back versions, deprecate retired apps, and trigger deployments via HMAC-signed GitHub webhooks.

> **Scope note:** This release runs **100% locally** using Docker Desktop, PostgreSQL, Redis, and Traefik. **AWS integration (S3, ECR, EC2) is intentionally not implemented** in this release and remains optional future scope behind a zero-charge eligibility gate.

---

## Dashboard Screenshots

All screenshots below were captured directly from the running application at `1440×900` using demo data (`demo-zsp6r@clouddeploy.local`) and masked secret values.

### Projects Dashboard
![CloudDeploy Projects dashboard showing summary metrics and a running deployment](docs/images/dashboard-overview.png)

### Deployments, Live Route & Event Timeline
![Project deployments tab showing a healthy v1 container, active Traefik URL, controls, and event timeline](docs/images/project-deployments.png)

### Source Archive Builds & Docker Build Logs
![Project builds tab showing ZIP upload limit, succeeded build row, and Docker build log output](docs/images/project-builds.png)

### Environments & Encrypted Secret Variables
![Environments and variables tab showing a plain variable and a masked secret variable](docs/images/environment-variables.png)

### Account Settings & Security Audit Log
![Account settings page showing password update form and recent security audit events](docs/images/account-settings.png)

---

## Features & User Journey

- **Authentication & Authorization:** Registration, login, Argon2id password hashing, HS256 JWT access tokens, rotating SHA-256-hashed HttpOnly refresh cookies with reuse detection, password change, login throttling, and strict project/resource ownership checks.
- **Project & Environment Management:** CRUD with deterministic pagination, `health_check_path` traversal rejection, conflict handling, user quotas (`20` active projects, `10` active deployments, `3` concurrent in-flight deployments), explicit **deprecation** (stops active containers/routes while preserving history), and scoped **deletion** cleanup (containers, Traefik routes, source archives, and project-exclusive Docker images).
- **Encrypted Environment Variables:** Fernet / `MultiFernet` encryption at rest, write-only secret APIs (never echoed back), runtime injection into containers, and automatic redaction of custom secret values in build and runtime logs.
- **Secure ZIP Upload & Docker Builds:** Exact decimal limits — **`25 MB` (`25,000,000` B)** upload, **`100 MB` (`100,000,000` B)** extracted, max nesting depth **`20`**, nested-ZIP rejection (extension & `PK` magic bytes), ZIP Slip/traversal/symlink/special-file/duplicate/CRC/ZIP-bomb checks, build timeouts with stream close & partial-image cleanup, and explicit Dockerfile-only builds.
- **Asynchronous Deployment Orchestration:** Celery + Redis worker, central deployment state machine, timestamped `deployment_events`, idempotency keys, retries, cancellation, stale-job reconciliation, and non-overlapping `2.5s` frontend status polling.
- **Networking & Generated URLs:** Traefik v3.2 watched file provider (zero Docker socket mounted into Traefik or app containers) on an isolated `clouddeploy-apps` bridge network; health-gated route activation & cleanup.
- **Deployment Operations & Monitoring:** Deployment history, one-click rollback to retained images, stop/restart, HTTP health checks with uptime and unexpected crash detection (`CONTAINER_CRASHED`), lightweight Docker CPU/memory/PID metrics, bounded redacted log downloads, and genuine async **`5 MiB` (`5,242,880` B)** SSE live log streaming with disconnect `close()`.
- **GitHub Webhook Integration:** Per-project encrypted webhook secrets, constant-time HMAC-SHA256 `X-Hub-Signature-256` verification, `X-GitHub-Delivery` replay deduplication, exact repository & branch validation, `ping`/`push` allow-list, and idempotent Celery enqueue.
- **Modern SaaS Web UI:** Responsive white-and-blue React + TypeScript + Tailwind dashboard verified across desktop (`1440×900`), tablet (`768×1024`), and mobile (`390×844`) viewports.

---

## Architecture

```mermaid
flowchart TD
    Browser["Browser (React + TypeScript + Vite :5173)"]
    API["FastAPI Control Plane (:8000)"]
    PG[("PostgreSQL 16 (:5432)\nSystem of Record")]
    Redis[("Redis 7 (:6379)\nBroker & Result Backend")]
    Worker["Celery Worker\n(--pool=solo on Windows)"]
    Docker["Docker Engine\n(Build & Runtime Adapters)"]
    Traefik["Traefik v3.2 (:8081)\nFile Provider (No Docker Socket)"]
    Apps["Deployed App Containers\n(clouddeploy-apps bridge)"]
    GitHub["GitHub Webhooks\n(HMAC-SHA256)"]

    Browser -->|"REST / Cookies / SSE"| API
    GitHub -->|"POST /webhooks/github/{id}"| API
    API -->|"SQLAlchemy + Alembic"| PG
    API -->|"Enqueue jobs"| Redis
    API -->|"Upload & Build"| Docker
    Redis --> Worker
    Worker -->|"State transitions & events"| PG
    Worker -->|"Create/start/stop/health"| Docker
    Worker -->|"Write/remove route YAML"| Traefik
    Docker -->|"Isolated containers"| Apps
    Traefik -->|"Host-based HTTP routing"| Apps
```

**Component communication & design boundaries:**
- **Modular monolith** (`backend/app/modules/`) with strict **control-plane vs data-plane** separation and **provider contracts** (`RuntimeProvider`, `BuildProvider`, `StorageProvider`, `RoutingProvider`).
- **PostgreSQL** is the sole system of record (14 application tables + `alembic_version` across 7 migrations, head `f6a9c2d4e3b1`). Redis is used strictly as the Celery broker/result backend.
- **Traefik** watches a dynamic file directory (`infrastructure/local/traefik/dynamic/`) and never receives the Docker socket. On Windows/macOS Docker Desktop, an inline 1-second POSIX `sh` sync loop works around missing `inotify` events on host bind mounts.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, TypeScript 5.9, Vite 8, Tailwind CSS 4 |
| Backend | Python 3.11, FastAPI 0.162, Uvicorn 0.54, SQLAlchemy 2.1, Alembic 1.20 |
| Database | PostgreSQL 16 (`psycopg 3`) |
| Queue & Worker | Redis 7 (`redis 8`), Celery 5 (`celery[redis]`) |
| Auth & Crypto | Argon2id (`pwdlib` + `argon2-cffi`), PyJWT (HS256), `cryptography` (Fernet / `MultiFernet`) |
| Container & Routing | Docker Engine (`docker` SDK), Docker Compose, Traefik v3.2 (HTTP file provider) |
| Testing & CI | Pytest, httpx2, Vitest, Testing Library, Playwright, GitHub Actions |
| Cloud Hosting | **None deployed** (AWS S3/ECR/EC2 are intentionally skipped future scope) |

---

## Prerequisites & Local Setup

- **Python** 3.11+
- **Node.js** 22+ and npm
- **Docker Desktop** (running Docker Engine + Compose v2/v5)
- **Git**

### 1. Clone and configure `.env`

```powershell
git clone https://github.com/manisha-bharadwaj/CloudDeploy.git
cd CloudDeploy
Copy-Item .env.example .env
```

Generate fresh values for `AUTH_SECRET_KEY` and `ENCRYPTION_KEY` in `.env` (never commit `.env`):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 2. Start infrastructure (Terminal 1 — repository root)

```powershell
docker compose up -d
docker compose ps
```

Confirm PostgreSQL (`127.0.0.1:5432`), Redis (`127.0.0.1:6379`), and Traefik (`127.0.0.1:8081`) all report `healthy`.

### 3. Install backend dependencies, migrate & start FastAPI (Terminal 2)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- Health check: `http://127.0.0.1:8000/health`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

### 4. Start Celery worker (Terminal 3)

```powershell
cd backend
.\.venv\Scripts\python.exe -m celery -A app.workers.celery_app worker --loglevel=info --pool=solo
```

### 5. Start React frontend (Terminal 4)

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Stop safely with `Ctrl+C` in each terminal and `docker compose down` (**never** use `docker compose down -v` unless intentionally deleting the PostgreSQL volume).

---

## Demo Walkthrough

1. Register an account in the dashboard (`http://127.0.0.1:5173`).
2. Create a project (e.g., `Hello Alpine Demo`, port `8080`, health path `/health`).
3. In **Environments & Variables**, add a `production` environment, a plain variable (`APP_GREETING`), and a secret variable (`API_SECRET_KEY`, displayed as `••••••••`).
4. Zip one of the included trusted sample apps:
   - [`samples/hello-alpine-http/`](samples/hello-alpine-http/) — lightweight Alpine + BusyBox HTTP service.
   - [`samples/fastapi-hello/`](samples/fastapi-hello/) — FastAPI sample app.
   - [`sample-app/`](sample-app/) — non-root Python stdlib HTTP sample app preserved from the base repository.
5. In **Builds**, upload the ZIP (`≤ 25 MB`) and inspect the Docker build logs.
6. In **Deployments**, queue a deployment to `production`, watch the `2.5s` polling update through `RUNNING`, and open the generated URL (`http://<hostname>:8081`).
7. Inspect **Events**, **Logs** (bounded redacted `5 MiB` SSE stream), **Health** (uptime & status), and **Metrics**.
8. Deploy a second build to test **Rollback**, **Stop**, and **Restart**.
9. Open **Account settings** to view password management and recent security audit events.
10. Test **Deprecate project** (stops active container/route, preserves history) vs **Delete project** (removes container, route, source archives, and exclusive images).

---

## Representative API Endpoints

| Method | Endpoint | Purpose | Auth |
| --- | --- | --- | --- |
| `GET` | `/health` | Control-plane liveness check | None |
| `POST` | `/api/v1/auth/register` · `/login` · `/refresh` · `/logout` | Auth & rotating cookie sessions | None / Cookie |
| `GET` | `/api/v1/users/me` · `POST /api/v1/users/me/password` | Profile & password change | Bearer JWT |
| `GET` | `/api/v1/users/me/audit-logs` | Caller's security audit history | Bearer JWT |
| `POST`/`GET`/`PATCH`/`DELETE` | `/api/v1/projects` · `/projects/{id}` | Project CRUD & pagination | Bearer JWT |
| `POST` | `/api/v1/projects/{id}/deprecate` | Deprecate project (keep history) | Bearer JWT |
| `POST`/`GET`/`PATCH`/`DELETE` | `/api/v1/projects/{id}/environments` · `/environments/{id}` | Environment management | Bearer JWT |
| `GET`/`POST`/`PATCH`/`DELETE` | `/api/v1/environments/{id}/variables` · `/environment-variables/{id}` | Encrypted env vars (masked secrets) | Bearer JWT |
| `POST`/`GET`/`DELETE` | `/api/v1/projects/{id}/builds` · `/builds/{id}` | ZIP upload, Docker build & logs | Bearer JWT |
| `POST`/`GET` | `/api/v1/projects/{id}/deployments` | Queue async deploy (`202`) & history | Bearer JWT |
| `POST` | `/api/v1/deployments/{id}/stop` · `/restart` · `/rollback` · `/cancel` | Lifecycle actions | Bearer JWT |
| `GET` | `/api/v1/deployments/{id}/logs` · `/logs/stream` | Paginated & `5 MiB` SSE log streaming | Bearer JWT |
| `GET` | `/api/v1/deployments/{id}/events` · `/events/stream` | Persisted & SSE lifecycle events | Bearer JWT |
| `GET` | `/api/v1/deployments/{id}/health` · `/metrics` | Health/uptime/crash & resource metrics | Bearer JWT |
| `PUT`/`GET`/`DELETE` | `/api/v1/projects/{id}/github` | GitHub webhook connection CRUD | Bearer JWT |
| `POST` | `/api/v1/webhooks/github/{id}` | HMAC-SHA256 `ping`/`push` receiver | Signature |

---

## Testing Evidence

Every test is assigned to **one** category (**zero double-counting**). Full file-by-file breakdown: [`docs/interview-evidence/testing-summary.md`](docs/interview-evidence/testing-summary.md).

| Suite | Passed | Skipped | Failed | Total |
| --- | ---: | ---: | ---: | ---: |
| Backend full suite (`pytest -v -rs --tb=short`, post-merge) | 234 | 1 | 0 | 235 |
| Frontend unit (`npx vitest run`, post-merge) | 7 | 0 | 0 | 7 |
| Frontend E2E (`npx playwright test`, Chrome `1440`/`768`/`390`) | 1 | 0 | 0 | 1 |
| **Combined** | **242** | **1** | **0** | **243** |

- **Single Windows skip:** `tests/test_storage_and_build_providers_unit.py:400` (`test_local_docker_build_provider_rejects_symlink_dockerfile`) requires elevated OS symlink privileges on Windows (runs on Linux/CI).
- **Real integration verified locally:** PostgreSQL 16, Redis 7, Docker build/runtime, Traefik routing, and the full end-to-end sample-app journey (`test_e2e_local_journey_integration.py`) all ran and passed.

---

## Performance Benchmark

Measured locally with unmodified [`scripts/benchmark_api.py`](scripts/benchmark_api.py) (`200` requests/endpoint, `concurrency=10`, `5` uncounted warm-up requests/endpoint, single-worker Uvicorn without `--reload`, live `PostgreSQL 16.16` on `Intel(R) Core(TM) Ultra 5 125H`, raw JSON artifact: [`docs/interview-evidence/benchmark-results.json`](docs/interview-evidence/benchmark-results.json)).

| Endpoint | p50 (ms) | p95 (ms) | p99 (ms) | RPS | Error % | `< 300ms p95` |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /health` | 27.13 | 40.46 | 44.88 | 343.3 | 0.00% | PASS |
| `GET /api/v1/users/me` | 135.02 | 216.62 | 302.65 | 69.3 | 0.00% | PASS |
| `GET /api/v1/projects` | 165.77 | 212.15 | 235.30 | 59.3 | 0.00% | PASS |
| `GET /api/v1/projects/{id}` | 158.13 | 248.10 | 368.63 | 59.2 | 0.00% | PASS |
| `GET /api/v1/projects/{id}/deployments` | 175.81 | 234.91 | 246.99 | 55.3 | 0.00% | PASS |
| `GET /api/v1/projects/{id}/health` | 196.45 | 300.22 | 414.03 | 47.0 | 0.00% | FAIL (+0.22 ms) |

**Honest reporting:**
- On the latest **cold-database** reproduced run (`2026-12-24T19:43:47Z`, PostgreSQL `Up 5 seconds`), **5 of 6** lightweight endpoints met the `300 ms` p95 target, **`GET /api/v1/projects/{id}/health` measured `300.22 ms` p95** (`+0.22 ms` over target due to 9 synchronous SQL queries per request plus cold DB/WSL2 startup), and the **error rate was `0.00%` across all 1,200 timed requests**.
- On the earlier **warm-database** run (PostgreSQL `Up 2 hours`), all **6 of 6** endpoints were `44.36–209.85 ms` p95 (`GET /projects/{id}/health` was `175.06 ms`).
- **Do not generalize:** This benchmark covers only the 6 small-dataset lightweight read endpoints above—not production-wide latency, ZIP uploads, Docker image builds, or container deployments. See full methodology in [`docs/performance-benchmark.md`](docs/performance-benchmark.md).

---

## Security Architecture & Limitations

- Passwords hashed with **Argon2id**; access tokens are short-lived **HS256 JWTs**; refresh tokens are stored as **SHA-256 hashes**, rotated on use, and revoked on reuse.
- Environment variables & webhook secrets encrypted at rest with **Fernet / `MultiFernet`**; secrets are write-only in API responses and redacted from build/runtime logs.
- Containers run unprivileged with `cap_drop: ["ALL"]`, `no-new-privileges`, CPU/memory/PID caps, and **no Docker socket mounts**.
- Pure ASGI middleware enforces JSON body size limits, bounded sliding-window rate limits, `X-Request-ID`, and security headers.
- **Explicit limitation:** This is a learning/interview deployment platform, **not** a hardened hostile-workload multi-tenant sandbox. Standard Docker builds execute `Dockerfile` instructions directly. See [`docs/security.md`](docs/security.md).

---

## GitHub Actions CI Workflow

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) provides **CI verification** (not production CD) across three jobs:

1. **`backend-ci`** — `ubuntu-latest` with PostgreSQL 16 + Redis 7 services, `compileall`, Alembic `upgrade head`, `alpine:3.20` pull, and full `pytest` suite (pip cache tracks `backend/requirements*.txt`).
2. **`frontend-ci`** — Node.js 22, `npm ci`, `npx tsc --noEmit`, `npx vitest run`, and `npm run build`.
3. **`compose-and-e2e`** — `docker compose config --quiet`, live FastAPI + Vite + PostgreSQL, and Playwright Chromium E2E tests (uploads artifacts on failure).

**Latest verified green CI run (all 3 jobs passed):** [`actions/runs/51659201711`](https://github.com/manisha-bharadwaj/CloudDeploy/actions/runs/51659201711) (`backend-ci`, `frontend-ci`, and `compose-and-e2e` succeeded on commit `7cae489`).

---

## Known Limitations & Future Scope

- **AWS not implemented:** S3, ECR, EC2, and IAM adapters (Steps 11–13) are intentionally skipped in this standalone release.
- **Local HTTP only:** Traefik routes HTTP on `127.0.0.1:8081`; TLS/HTTPS requires a public domain and certificate configuration.
- **Process-local rate limiting & login throttling:** Multi-worker deployments should back these with shared Redis state.
- **GitHub webhook reachability:** GitHub cannot deliver webhooks to `127.0.0.1` without an external tunnel (verified locally with signed requests).
- **Explicit Dockerfile-only builds:** Automatic framework detection / Dockerfile generation is excluded by design.
- **Future optimization:** Removing `lazy="selectin"` on `User` relationships and batching `get_project_health_summary` queries would materially lower authenticated endpoint p95 latency.

---

## Documentation & License

- **Docs index:** [`docs/README.md`](docs/README.md)
- **Specs:** [`clouddeploy_architecture.md`](clouddeploy_architecture.md) · [`clouddeploy_product_specification.md`](clouddeploy_product_specification.md) · [`clouddeploy_execution_plan.md`](clouddeploy_execution_plan.md) · [`PROJECT_STATUS.md`](PROJECT_STATUS.md)
- **Guides:** [`docs/local-installation.md`](docs/local-installation.md) · [`docs/local-troubleshooting.md`](docs/local-troubleshooting.md) · [`docs/local-teardown.md`](docs/local-teardown.md) · [`docs/security.md`](docs/security.md) · [`docs/environment-variables.md`](docs/environment-variables.md) · [`docs/github-webhooks.md`](docs/github-webhooks.md) · [`docs/ci-cd.md`](docs/ci-cd.md) · [`docs/performance-benchmark.md`](docs/performance-benchmark.md)
- **Interview evidence:** [`docs/interview-evidence/README.md`](docs/interview-evidence/README.md) · [`architecture-and-diagrams.md`](docs/interview-evidence/architecture-and-diagrams.md) · [`testing-summary.md`](docs/interview-evidence/testing-summary.md) · [`benchmark-results.json`](docs/interview-evidence/benchmark-results.json) · [`security-decisions.md`](docs/interview-evidence/security-decisions.md) · [`known-limitations.md`](docs/interview-evidence/known-limitations.md)
- **License:** No license is currently specified; choose a license before distributing this project as open source.
