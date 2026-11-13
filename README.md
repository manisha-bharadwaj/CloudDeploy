# CloudDeploy

CloudDeploy is a bounded, self-service platform for deploying containerized HTTP
applications. A developer uploads application source (initially a ZIP containing a
Dockerfile), CloudDeploy builds a Docker image, runs it, and exposes it through a
generated URL. The product also covers deployment history, logs, health, versioning,
and rollback.

The platform is designed to run locally (standalone mode) without an AWS account.
AWS-backed operation (S3, ECR, and an EC2 Docker host) is an optional later phase,
only within the AWS account's verified zero-charge allowance.

This is a deliberately small project, not a general-purpose PaaS. Excluded by design:
Kubernetes, multi-cloud, autoscaling, billing, microservices, and arbitrary
infrastructure-as-code execution.

## Planned technology stack

| Area | Technology |
| --- | --- |
| Frontend | React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Data access | SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Queue and workers | Redis, Celery |
| Containers | Docker Engine, Docker SDK for Python |
| Local routing | Traefik |
| Local storage | Filesystem |
| AWS (optional phase) | S3, ECR, EC2 Docker, boto3, IAM |
| Tests | Pytest, Vitest, Playwright |
| CI | GitHub Actions |

Technologies are introduced only in the phase that needs them. Nothing in this table
is installed or configured yet unless the development status below says so.

## Repository structure

```text
clouddeploy/
├── frontend/                 # Vite + React + TypeScript dashboard
│   ├── src/
│   │   ├── features/auth/    # Login, registration, and profile views
│   │   └── services/        # API clients (health, auth)
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
├── backend/                  # FastAPI API
│   ├── app/
│   │   ├── api/              # Routers and shared dependencies
│   │   ├── core/             # Configuration, logging, security helpers
│   │   ├── domain/           # Provider-neutral exceptions
│   │   ├── infrastructure/   # Database engine, session, and ORM models
│   │   ├── modules/          # auth and users modules
│   │   └── main.py
│   ├── migrations/           # Alembic migration versions
│   ├── tests/
│   ├── alembic.ini
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── pytest.ini
├── infrastructure/
│   ├── local/                # Local infrastructure (currently Compose lives at root)
│   └── aws/                  # AWS configuration and notes (later phase)
├── docs/
│   ├── decisions/            # Architecture Decision Records
│   └── development-conventions.md
├── scripts/                  # Developer and operational helper scripts
├── docker-compose.yml        # PostgreSQL and Redis for local development
├── AGENTS.md                 # Permanent instructions for coding agents
├── PROJECT_STATUS.md         # Verified current state and handoff notes
├── clouddeploy_architecture.md
├── clouddeploy_product_specification.md
├── clouddeploy_execution_plan.md
├── .env.example
└── README.md
```

The three root markdown documents are the approved architecture, product
specification, and execution plan. They are the source of truth for scope.

## Prerequisites

- Git 2.40 or newer.
- Node.js 22.12 or newer and npm (required by Vite 8).
- Python 3.11 or newer.
- Docker Engine with Docker Compose v2 or newer. PostgreSQL and Redis run as
  containers; local installations are not required.

Optional, only for the AWS phase:

- An AWS account eligible for the applicable Free account plan or legacy Free Tier
  allowances. No AWS credentials are required for local development.

Verified on the current development machine during Step 2: Git 2.49.0, Node.js
22.19.0, npm 10.9.3, Python 3.11.9, Docker 29.2.1, Docker Compose v5.0.2.

## Getting started

### 1. Create the local environment file

Run from the repository root. The root `.env` is used by Docker Compose, the backend,
and (through `envDir`) the frontend.

PowerShell:

```powershell
Copy-Item .env.example .env
```

macOS/Linux:

```bash
cp .env.example .env
```

Edit `.env` and replace `POSTGRES_PASSWORD` with a local development password. Set
`AUTH_SECRET_KEY` to a unique random value of at least 32 characters, for example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

The remaining defaults work for local development. `.env` is ignored by Git.

### 2. Start PostgreSQL and Redis

```bash
docker compose up -d
docker compose ps
```

Both services must report `healthy`. PostgreSQL data is kept in the
`clouddeploy_postgres_data` volume; Redis is intentionally ephemeral. PostgreSQL and
Redis ports bind to `127.0.0.1` only.

### 3. Apply database migrations

```bash
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
```

macOS/Linux:

```bash
cd backend
.venv/bin/python -m alembic upgrade head
```

### 4. Start the backend

PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

macOS/Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify the API from another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

Expected response:

```json
{"status":"ok","service":"CloudDeploy API","environment":"development"}
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 5. Start the frontend

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The page reports `Backend connected` and shows the
service name and environment. If the backend is stopped, the page reports
`Backend unreachable` and offers a retry button instead of failing silently.

The frontend reads `VITE_API_BASE_URL` from the repository-root `.env`. Restart the
Vite dev server after changing it.

### 6. Run backend tests

The test suite uses a separate PostgreSQL database (`clouddeploy_test` by default),
creates it when needed, and applies all migrations to it. Development data is never
modified. The tests skip themselves when PostgreSQL is not reachable.

PowerShell:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

macOS/Linux:

```bash
cd backend
.venv/bin/python -m pytest
```

### 7. Stop the development environment

- Stop the backend and frontend with `Ctrl+C` in their terminals.
- Stop and remove the containers while keeping PostgreSQL data:

  ```bash
  docker compose down
  ```

- To also delete the PostgreSQL volume (all local database data):

  ```bash
  docker compose down -v
  ```

  This destroys the development database. Do not run it without approval.

## Authentication

Authentication is implemented in `backend/app/modules/auth/`. Passwords are hashed
with Argon2id. Access tokens are short-lived JWTs returned in the response body and
kept in memory by the frontend. Refresh tokens are opaque random values, stored
only as SHA-256 hashes, rotated on every use, and delivered as an `HttpOnly`
cookie (`SameSite=Lax`, `Secure` in production) scoped to `/api/v1/auth`. Presenting
an already rotated refresh token is treated as reuse and revokes that user's
sessions.

```http
POST /api/v1/auth/register
POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
GET  /api/v1/users/me
POST /api/v1/users/me/password
```

The dashboard at `http://127.0.0.1:5173` provides registration, sign-in, sign-out,
and an authenticated profile panel.

## Environment variables

`.env.example` is the reference. Copy it to `.env`; never commit `.env`.

| Variable | Purpose |
| --- | --- |
| `CLOUDDEPLOY_ENV` | Runtime environment: `development`, `test`, or `production`. |
| `BACKEND_HOST` | Backend bind address. Default `127.0.0.1`. |
| `BACKEND_PORT` | Backend port. Default `8000`. |
| `CORS_ALLOW_ORIGINS` | Comma-separated browser origins allowed to call the API. |
| `POSTGRES_USER` | Local PostgreSQL user used by Compose. |
| `POSTGRES_PASSWORD` | Local PostgreSQL password used by Compose; replace the placeholder. |
| `POSTGRES_DB` | Local PostgreSQL database name. |
| `POSTGRES_PORT` | Host port bound to PostgreSQL on `127.0.0.1`. Default `5432`. |
| `REDIS_PORT` | Host port bound to Redis on `127.0.0.1`. Default `6379`. |
| `DATABASE_URL` | SQLAlchemy connection URL. The `postgresql+psycopg` driver suffix selects psycopg 3. |
| `REDIS_URL` | Reserved for the queue connection introduced in a later step. |
| `TEST_DATABASE_NAME` | Database used by the test suite. Default `clouddeploy_test`. |
| `AUTH_SECRET_KEY` | Signing key for access tokens and application secrets. Required, minimum 32 characters. |
| `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime. Default `15`. |
| `AUTH_REFRESH_TOKEN_EXPIRE_DAYS` | Refresh-token lifetime. Default `7`. |
| `AUTH_LOGIN_MAX_ATTEMPTS` | Failed logins before a temporary lockout. Default `5`. |
| `AUTH_LOGIN_LOCKOUT_SECONDS` | Lockout duration after too many failed logins. Default `300`. |
| `VITE_API_BASE_URL` | Backend base URL used by the frontend. |

The backend validates every variable above at startup and fails fast with a clear
error for invalid or missing values.

## Development status

| Execution step | Status |
| --- | --- |
| 1. Requirements freeze and repository initialization | Complete |
| 2. Local development environment and application skeleton | Complete |
| 3. Authentication and authorization | Complete |
| 4. Project and environment management | Not started |
| 5. Local Docker runtime integration | Not started |
| 6. ZIP upload, source validation, and build engine | Not started |
| 7. Asynchronous deployment orchestration | Not started |
| 8. Application routing and generated URLs | Not started |
| 9. History, rollback, logs, and monitoring | Not started |
| 10. Standalone product completion | Not started |
| 11. AWS Free Tier eligibility verification | Not started |
| 12. AWS storage and image registry adapters | Not started |
| 13. AWS EC2 Docker runtime | Not started |
| 14. Final integration, CI, documentation, and release | Not started |

Implemented: a FastAPI process with `GET /health`, SQLAlchemy and Alembic with a
PostgreSQL-backed `users` and `refresh_tokens` schema, registration, login,
refresh-token rotation, logout, a protected current-user endpoint, a React
dashboard with sign-in/sign-out and a profile panel, and local PostgreSQL/Redis
containers with health checks.

Not implemented: project or deployment models, Docker builds, workers, routing,
AWS integration, or any Step 4+ feature. Redis is not used by the application yet;
the container is ready for the steps that need it.

## Documentation

- [Architecture](clouddeploy_architecture.md)
- [Product specification](clouddeploy_product_specification.md)
- [Execution plan](clouddeploy_execution_plan.md)
- [Agent instructions](AGENTS.md)
- [Project status and handoff](PROJECT_STATUS.md)
- [Development conventions](docs/development-conventions.md)
- [Architecture Decision Records](docs/decisions/)

## Security notes

- Never commit real `.env` files, credentials, tokens, or private keys.
- Deployed application containers must never receive the platform Docker socket.
- Docker containers alone are not a complete security boundary for hostile code;
  stronger build and runtime isolation is required before accepting arbitrary
  untrusted workloads.
