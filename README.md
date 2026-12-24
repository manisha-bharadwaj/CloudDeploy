# CloudDeploy 🚀

### Self-Service Cloud Application Deployment Platform

CloudDeploy is a self-service application deployment platform designed to simplify the process of building, deploying, and managing containerized web applications.

Inspired by platforms like Render and Heroku, CloudDeploy aims to provide developers with a centralized interface to manage application deployments without manually handling infrastructure, container orchestration, or deployment configurations.

The platform is being built with a local-first architecture, with an optional AWS-backed deployment mode planned for later development.

**Project Status:** Under Active Development

---

## 🎯 Project Objectives

- Simplify application deployment through a self-service interface.
- Automate Docker-based application builds and deployments.
- Provide centralized project and environment management.
- Track deployment status, logs, and application health.
- Support local development and optional AWS infrastructure.
- Maintain a modular architecture that separates deployment orchestration from infrastructure providers.

## ✨ Features

### Implemented

- [x] Git repository initialization and structured project organization.
- [x] FastAPI backend with health monitoring endpoint.
- [x] React + TypeScript frontend.
- [x] Docker Compose-based PostgreSQL and Redis environment.
- [x] Frontend-to-backend connectivity monitoring.
- [x] User registration and authentication.
- [x] Secure password hashing using Argon2id.
- [x] JWT-based access-token authentication.
- [x] Refresh-token rotation and reuse detection.
- [x] HttpOnly refresh-token cookies.
- [x] Protected API endpoints.
- [x] PostgreSQL integration using SQLAlchemy.
- [x] Database migrations using Alembic.
- [x] Automated backend authentication, project, environment, Docker runtime (mocked), and validation unit tests.
- [x] Project and environment management (CRUD, ownership checks, paginated listing).
- [x] Local Docker runtime adapter (`RuntimeProvider` contract and `LocalDockerProvider`).
- [x] ZIP upload, source validation, local storage adapter, Docker build engine (`BuildProvider` / `LocalDockerBuildProvider`), `builds` table, and frontend upload/logs UI.
- [x] Asynchronous deployment orchestration (Celery + Redis worker, central state machine, `deployments` & `deployment_events` tables, idempotency, retries, cancellation, stale-job reconciliation, and frontend status/events polling UI).
- [x] Application routing and generated URLs (local Traefik v3 file provider, `RoutingProvider`, `clouddeploy-apps` network, health-gated route activation & cleanup; HTTP only locally).
- [x] Deployment history, rollback, bounded redacted logs, SSE event stream, HTTP health checks, lightweight Docker resource metrics, and retention cleanup.
- [x] Encrypted environment variables at rest (Fernet / `MultiFernet`), write-only secret APIs, runtime injection, and custom-secret log redaction.
- [x] Security hardening middleware (pure ASGI request-size limits, sliding-window rate limits, `X-Request-ID`, security headers) and `audit_logs` with 90-day retention.
- [x] Account settings UI (password change & recent security activity), environment variable management UI, Vitest unit tests, and Playwright E2E test.
- [x] Scoped project-deletion cleanup (containers, Traefik routes, stored source archives, and project-exclusive Docker images).
- [x] Sample HTTP applications (`samples/hello-alpine-http/` and `samples/fastapi-hello/`).
- [x] Exact ZIP limits aligned to `25 MB` (`25,000,000` B) upload / `100 MB` (`100,000,000` B) extracted, max nesting depth `20`, nested-ZIP rejection, and user-level quotas (`20` projects, `10` active deployments, `3` concurrent in-flight deployments).
- [x] Explicit project deprecation lifecycle (`POST /api/v1/projects/{project_id}/deprecate`) with historical record preservation, uptime & unexpected crash detection (`CONTAINER_CRASHED`), and bounded `5 MiB` (`5,242,880` B) line-by-line SSE log streaming with disconnect `close()`.
- [x] Non-overlapping `2.5s` frontend status polling (`POLL_INTERVAL_MS = 2500`) that stops when settled and cleans up on unmount.
- [x] Secure GitHub webhook integration (HMAC-SHA256 verification, replay deduplication, encrypted secret, idempotent Celery enqueue).
- [x] White-and-blue SaaS frontend redesign (`max-w-[1440px]`, top navigation bar, compact user menu, searchable Projects table, tabbed Project Detail workspace).
- [x] GitHub Actions CI/CD workflow (`.github/workflows/ci.yml`: `backend-ci`, `frontend-ci`, `compose-and-e2e`; validated locally with PyYAML, not yet executed on GitHub).
- [x] Reproducible API latency benchmark (`scripts/benchmark_api.py`), categorized test summary, and interview evidence bundle (`docs/interview-evidence/`).

### Skipped / Excluded

- [ ] AWS Free Tier gate and S3/ECR/EC2 integration (Steps 11–13) — **explicitly skipped** for this standalone local release.

---

## 🏗️ Architecture Overview

CloudDeploy follows a modular monolith architecture with a separation between the control plane and deployment infrastructure.

**Control Plane**

Responsible for:
- User authentication and authorization.
- Project and environment management.
- Deployment configuration.
- Deployment lifecycle management.
- Logs, status, and monitoring information.

**Deployment Infrastructure**

Planned responsibilities:
- Application source management.
- Docker image building.
- Container execution.
- Application networking and routing.
- Infrastructure provider integration.

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Styling | Tailwind CSS |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Authentication | JWT, Argon2id, HttpOnly cookies |
| Secret Encryption | `cryptography==51.0.1` (Fernet / `MultiFernet`) |
| Cache / Queue / Worker | Redis 7 (`redis==8.2.1`), Celery (`celery[redis]==5.7.0`) |
| Reverse Proxy | Traefik v3.2 (watched file provider, no Docker socket) |
| Containerization | Docker, Docker Compose |
| Container runtime adapter | Docker SDK for Python (`docker==7.2.0`) |
| Cloud Infrastructure | AWS (planned, Step 11+ gate) |
| Backend Testing | Pytest |
| Frontend Testing & Build | Vitest, Testing Library, Playwright, Vite, TypeScript |

---

## 📁 Repository Structure

```text
CloudDeploy/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── domain/
│   │   ├── infrastructure/
│   │   │   └── database/
│   │   ├── modules/
│   │   │   ├── auth/
│   │   │   ├── users/
│   │   │   ├── projects/
│   │   │   └── environments/
│   │   └── providers/
│   │       └── runtime/
│   │
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   └── alembic.ini
│
├── frontend/
│   ├── src/
│   │   ├── features/
│   │   └── services/
│   ├── package.json
│   └── vite.config.ts
│
├── infrastructure/
│   ├── local/
│   └── aws/
│
├── docs/
│   ├── decisions/
│   └── development-conventions.md
│
├── scripts/
│
├── docker-compose.yml
├── .env.example
├── .gitignore
├── AGENTS.md
├── PROJECT_STATUS.md
├── README.md
│
├── clouddeploy_architecture.md
├── clouddeploy_product_specification.md
└── clouddeploy_execution_plan.md
```

---

## ⚙️ Local Development Setup

### Prerequisites

Install the following:

- Python 3.11+
- Node.js and npm
- Docker Desktop
- Git

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/CloudDeploy.git
cd CloudDeploy
```

### 2. Configure environment variables

Create your local environment file:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

Review `.env` and configure required values, including generated values for both `AUTH_SECRET_KEY` and `ENCRYPTION_KEY`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Never commit `.env` or actual credentials to GitHub. See [docs/local-installation.md](docs/local-installation.md) for the complete setup guide and [docs/environment-variables.md](docs/environment-variables.md) for encryption key rotation details.

### 3. Start PostgreSQL, Redis, and Traefik

```bash
docker compose up -d
```

Verify the services:

```bash
docker compose ps
```

PostgreSQL (`127.0.0.1:5432`), Redis (`127.0.0.1:6379`), and Traefik (`127.0.0.1:8081`) should all report healthy.

Start the Celery worker in a separate terminal (needed for asynchronous deployments and rollbacks):

```powershell
cd backend
.\.venv\Scripts\python.exe -m celery -A app.workers.celery_app worker --loglevel=info --pool=solo
```

### 4. Set up the backend

Open a terminal:

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Apply database migrations:

```powershell
python -m alembic upgrade head
```

Start FastAPI:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Backend:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

### 5. Set up the frontend

Open another terminal:

```powershell
cd frontend

npm install

npm run dev
```

Frontend:

```text
http://127.0.0.1:5173
```

### 6. Verify backend health

Open:

```text
http://127.0.0.1:8000/health
```

Expected response:

```json
{
  "status": "ok",
  "service": "CloudDeploy API",
  "environment": "development"
}
```

### 7. Run backend and frontend tests

From the backend directory:

```powershell
.\.venv\Scripts\python.exe -m pytest -v -rs --tb=short
```

From the frontend directory:

```powershell
npx tsc --noEmit
npm test
npm run build
npm run test:e2e
```

### 8. Stop the local environment

Stop the frontend, backend, and Celery worker using `Ctrl+C`.

Then stop Docker services:

```bash
docker compose down
```

See [docs/local-teardown.md](docs/local-teardown.md) and [docs/local-troubleshooting.md](docs/local-troubleshooting.md).

**Important:** Do not use `docker compose down -v` unless you intentionally want to delete the persistent PostgreSQL volume and its data.

---

## 🔌 API Endpoints

The following endpoints are currently implemented.

| Method | Endpoint | Description | Authentication |
|---|---|---|---|
| GET | `/health` | Backend health check | No |
| POST | `/api/v1/auth/register` | Register a user | No |
| POST | `/api/v1/auth/login` | Authenticate a user | No |
| POST | `/api/v1/auth/refresh` | Refresh access token | Refresh cookie |
| POST | `/api/v1/auth/logout` | Invalidate refresh session | Refresh cookie |
| GET | `/api/v1/users/me` | Retrieve current user | Yes |
| POST | `/api/v1/users/me/password` | Change account password | Yes |
| POST | `/api/v1/projects` | Create a project | Yes |
| GET | `/api/v1/projects` | List owned projects (`limit`, `offset`) | Yes |
| GET | `/api/v1/projects/{project_id}` | Retrieve an owned project with environments | Yes |
| PATCH | `/api/v1/projects/{project_id}` | Update an owned project | Yes |
| DELETE | `/api/v1/projects/{project_id}` | Delete an owned project | Yes |
| POST | `/api/v1/projects/{project_id}/environments` | Create an environment | Yes |
| GET | `/api/v1/projects/{project_id}/environments` | List environments of a project | Yes |
| GET | `/api/v1/environments/{environment_id}` | Retrieve an environment | Yes |
| PATCH | `/api/v1/environments/{environment_id}` | Update an environment | Yes |
| DELETE | `/api/v1/environments/{environment_id}` | Delete an environment | Yes |
| POST | `/api/v1/projects/{project_id}/builds` | Upload source ZIP and build Docker image | Yes |
| GET | `/api/v1/projects/{project_id}/builds` | List project builds (`limit`, `offset`) | Yes |
| GET | `/api/v1/builds/{build_id}` | Retrieve build details and bounded redacted logs | Yes |
| DELETE | `/api/v1/builds/{build_id}` | Delete build record and stored source archive | Yes |
| POST | `/api/v1/projects/{project_id}/deployments` | Queue async deployment (`202 Accepted`) | Yes |
| GET | `/api/v1/projects/{project_id}/deployments` | List deployment history (`limit`, `offset`) | Yes |
| GET | `/api/v1/deployments/{deployment_id}` | Retrieve deployment status and events | Yes |
| GET | `/api/v1/deployments/{deployment_id}/events` | List timestamped deployment events | Yes |
| POST | `/api/v1/deployments/{deployment_id}/cancel` | Cancel queued or in-progress deployment | Yes |
| GET | `/api/v1/projects/{project_id}/routes` | List generated hostname routes | Yes |
| GET | `/api/v1/projects/{project_id}/health` | Project environment health & route summary | Yes |
| GET | `/api/v1/deployments/{deployment_id}/events/stream` | SSE stream of deployment events | Yes |
| POST | `/api/v1/deployments/{deployment_id}/stop` | Stop deployment and deactivate route | Yes |
| POST | `/api/v1/deployments/{deployment_id}/restart` | Restart deployment and re-verify health | Yes |
| POST | `/api/v1/deployments/{deployment_id}/rollback` | Queue rollback to a retained image (`202`) | Yes |
| DELETE | `/api/v1/deployments/{deployment_id}` | Remove container/route and mark deleted | Yes |
| GET | `/api/v1/deployments/{deployment_id}/logs` | Paginated, redacted logs (supports `download=true`) | Yes |
| GET | `/api/v1/deployments/{deployment_id}/health` | Container status & HTTP health checks | Yes |
| GET | `/api/v1/deployments/{deployment_id}/metrics` | CPU, memory, PID, and restart metrics | Yes |
| GET | `/api/v1/environments/{environment_id}/variables` | List environment variables (secrets masked) | Yes |
| POST | `/api/v1/environments/{environment_id}/variables` | Create encrypted environment variable | Yes |
| PATCH | `/api/v1/environment-variables/{variable_id}` | Update encrypted environment variable | Yes |
| DELETE | `/api/v1/environment-variables/{variable_id}` | Delete environment variable | Yes |
| GET | `/api/v1/users/me/audit-logs` | List caller's security audit events | Yes |
| POST | `/api/v1/projects/{project_id}/deprecate` | Deprecate project (stop active containers/routes, keep history) | Yes |
| GET | `/api/v1/deployments/{deployment_id}/logs/stream` | Bounded `5 MiB` redacted SSE runtime log stream | Yes |
| PUT/GET/DELETE | `/api/v1/projects/{project_id}/github` | Manage GitHub webhook connection (secret encrypted, never echoed) | Yes |
| POST | `/api/v1/webhooks/github/{project_id}` | Receive HMAC-SHA256 signed GitHub `ping`/`push` events | Signature |

AWS adapters (Steps 11–13) are intentionally skipped in this standalone local release.

---

## 🔐 Security

Security is considered throughout the development process.

Current security measures include:

- Argon2id password hashing.
- JWT signature and expiration validation.
- Short-lived access tokens.
- Hashed refresh-token storage.
- Refresh-token rotation and reuse detection.
- HttpOnly refresh-token cookies.
- Environment-based secret management.
- Protected API endpoints.
- User identity derived from validated authentication credentials.
- Restricted CORS configuration.
- Generic authentication error responses.

Additional infrastructure and application isolation controls will be addressed as deployment functionality is introduced.

---

## ☁️ AWS Integration

CloudDeploy is being designed to support two execution modes:

1. **Standalone Mode:** Local infrastructure using Docker.
2. **AWS Mode:** Cloud-backed deployment infrastructure.

The AWS implementation will be introduced only after the standalone deployment workflow is functional.

The project follows a strict AWS cost constraint:

- Use only services covered by the account's verified Free Tier allowance or credits.
- Verify account eligibility before provisioning.
- Avoid services that introduce unapproved charges.
- Keep AWS integration optional.
- Preserve local functionality independently of AWS.

No AWS deployment functionality is currently implemented.

---

## 🗺️ Development Roadmap

| Phase | Milestone | Status |
|---|---|---|
| 1 | Repository initialization | Completed |
| 2 | Development environment and project skeleton | Completed |
| 3 | Authentication and database foundation | Implemented |
| 4 | Project and environment management | Implemented |
| 5 | Local Docker runtime integration | Verified |
| 6 | ZIP upload and Docker image building | Verified |
| 7 | Asynchronous deployment orchestration | Verified |
| 8 | Application routing and generated URLs | Verified |
| 9 | Deployment history, rollback, logs and monitoring | Verified |
| 10 | Standalone product hardening | Verified |
| 11 | AWS Free Tier eligibility and cost verification | Skipped (out of scope for local release) |
| 12 | AWS storage and container registry integration | Skipped |
| 13 | AWS EC2 deployment runtime | Skipped |
| 14 | Final integration, CI/CD, webhooks, and interview evidence | Verified locally (CI YAML valid; not yet run on GitHub) |

---

## 🧪 Testing Strategy

The project uses automated backend tests to verify:

- Authentication and authorization.
- Database operations.
- API behavior.
- Input validation.
- Token lifecycle and security.
- Database migration compatibility.

Frontend production builds are verified using TypeScript and Vite.

Additional integration and end-to-end tests will be introduced as deployment features are implemented.

---

## 📌 Project Development Principles

- Local-first development.
- Modular monolith architecture.
- Clear separation of control plane and deployment infrastructure.
- Minimal dependencies and services.
- Secure authentication and authorization.
- Automated testing at every development milestone.
- Incremental implementation with verified checkpoints.
- Strict adherence to AWS cost constraints.

---

## 📄 Project Documentation

Detailed project documentation is available in the repository:

- `clouddeploy_architecture.md` — System architecture and technical design.
- `clouddeploy_product_specification.md` — Product requirements and scope.
- `clouddeploy_execution_plan.md` — Sequential implementation plan.
- `AGENTS.md` — Permanent instructions for coding agents.
- `PROJECT_STATUS.md` — Current implementation status and portable agent handoff.
- `docs/decisions/` — Architecture decision records.
- `docs/environment-variables.md` — Encryption at rest, key rotation, and masking rules.
- `docs/security.md` — Threat model, implemented controls, and explicit limitations.
- `docs/local-installation.md`, `docs/local-troubleshooting.md`, `docs/local-teardown.md` — Local operations guides.
- `docs/ci-cd.md`, `docs/github-webhooks.md`, `docs/performance-benchmark.md`, `docs/testing.md` — CI/CD, webhook, benchmark, and testing guides.
- `docs/interview-evidence/` — Architecture/ER/state diagrams, security decisions, testing summary, benchmark evidence, CI/CD summary, and known limitations.
- `scripts/benchmark_api.py` — Reproducible local API latency benchmark (stdlib only).
- `samples/README.md` — Sample HTTP applications (`hello-alpine-http`, `fastapi-hello`).

---

## 👨‍💻 Development Status

CloudDeploy is actively under development.

The initial development foundation, authentication system, and database migration infrastructure have been implemented and verified. The next milestone is project and environment management, followed by local Docker-based application deployment.

The goal is to build a functional, understandable, and cost-conscious deployment platform while keeping the architecture practical and extensible.

---

**CloudDeploy — Simplifying Application Deployment.**