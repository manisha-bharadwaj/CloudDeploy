# CloudDeploy — Project Status and Agent Handoff

Last updated: 2026-11-13 (after Step 3 implementation and verification)

## 1. Project identity

- **Project:** CloudDeploy — self-service containerized HTTP application deployment platform.
- **Objective:** Let a developer register, create a project, upload source (ZIP with Dockerfile), build an image, deploy it asynchronously, reach it through a generated URL, and manage logs, health, versions, and rollback. Runs locally without an AWS account; AWS is an optional later phase within a verified zero-charge allowance.
- **Current status:** Steps 1–3 implemented and verified. Step 4 is not started.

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

- **Last completed step:** Step 3 — authentication and authorization.
- **Current step:** none; waiting for approval.
- **Next pending step:** Step 4 — project and environment management.
- **Approval status:** Step 3 was approved on 2026-11-13 and is now complete.
- **Stopping point:** Stop after Step 3 and report. Do not start Step 4.

## 4. Implementation progress

| Step | Name | Status |
| --- | --- | --- |
| 1 | Requirements and repository | VERIFIED |
| 2 | Local environment and skeleton | VERIFIED |
| 3 | Authentication and authorization | VERIFIED |
| 4 | Project and environment management | NOT STARTED |
| 5 | Local Docker runtime | NOT STARTED |
| 6 | Source upload and build engine | NOT STARTED |
| 7 | Asynchronous orchestration | NOT STARTED |
| 8 | Networking and generated URLs | NOT STARTED |
| 9 | History, rollback, logs, monitoring | NOT STARTED |
| 10 | Standalone product completion | NOT STARTED |
| 11 | AWS Free Tier eligibility gate | NOT STARTED |
| 12 | AWS storage and registry adapters | NOT STARTED |
| 13 | AWS EC2 Docker runtime | NOT STARTED |
| 14 | Final integration, CI, docs, release | NOT STARTED |

Status meanings: NOT STARTED, IN PROGRESS, IMPLEMENTED — UNVERIFIED, VERIFIED, BLOCKED.

## 5. Actual technology stack

Installed and actively used:

- Python 3.11.9; FastAPI 0.162.4; Uvicorn 0.54.0; python-dotenv 1.2.4; SQLAlchemy 2.1.8; Alembic 1.20.1; psycopg 3.3.9; pwdlib 0.3.1 with argon2-cffi 25.1.0 (Argon2id); PyJWT 2.15.1; pytest 9.2.0; httpx2 2.16.0.
- Node.js 22.19.0; npm 10.9.3; React 19.3.1; Vite 8.3.8; TypeScript 5.9.3; Tailwind CSS 4.3.5.
- PostgreSQL 16 (container), Redis 7 (container), Docker Engine 29.9.2, Docker Compose v5.0.2.

Configured but not yet used by the application: Redis (no client library installed; it is needed from Step 7).

Planned, not installed: Celery, Docker SDK, Traefik, boto3, Vitest, Playwright, GitHub Actions.

## 6. Repository structure

- `backend/app/api/` — `health.py` router and `dependencies.py` (`get_current_user`).
- `backend/app/core/` — `config.py` (validated settings), `logging.py` (JSON logs), `security.py` (Argon2id, JWT, refresh-token hashing).
- `backend/app/domain/exceptions.py` — domain-level errors.
- `backend/app/infrastructure/database/` — `base.py`, `session.py` (engine, `get_db`), `models.py` (`User`, `RefreshToken`).
- `backend/app/modules/auth/` — `schemas.py`, `service.py`, `router.py`, `throttle.py`.
- `backend/app/modules/users/router.py` — `/api/v1/users/me` and password change.
- `backend/migrations/` — Alembic environment and versions; `backend/alembic.ini`.
- `backend/tests/` — `conftest.py` (test database fixtures), `test_health.py`, `test_auth.py`, `test_migrations.py`.
- `frontend/src/services/` — `health.ts`, `auth.ts` (in-memory access token, HttpOnly refresh cookie).
- `frontend/src/features/auth/` — `AuthForms.tsx` (login/register), `ProfilePanel.tsx`.
- `docker-compose.yml` — PostgreSQL and Redis only, loopback ports, health checks, volume `clouddeploy_postgres_data`.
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
- **Tables:** `users` (id, email, password_hash, is_active, created_at, updated_at) and `refresh_tokens` (id, user_id, token_hash, expires_at, revoked_at, created_at), plus `alembic_version`.
- **Applied revision:** `09311f48c781` (head).
- **Migration commands:** `cd backend && .\.venv\Scripts\python.exe -m alembic upgrade head` (macOS/Linux: `.venv/bin/python -m alembic upgrade head`).
- **Migrations verified:** yes — applied to the development database and to the test database by the test suite.

## 9. API inventory

| Method | Path | Auth | Verification |
| --- | --- | --- | --- |
| GET | `/health` | None | VERIFIED |
| POST | `/api/v1/auth/register` | None | VERIFIED |
| POST | `/api/v1/auth/login` | None | VERIFIED |
| POST | `/api/v1/auth/refresh` | HttpOnly refresh cookie | VERIFIED |
| POST | `/api/v1/auth/logout` | HttpOnly refresh cookie | VERIFIED |
| GET | `/api/v1/users/me` | Bearer access token | VERIFIED |
| POST | `/api/v1/users/me/password` | Bearer access token | VERIFIED |

## 10. Configuration and environment

- Root `.env` (untracked, copied from `.env.example`) is read by Docker Compose, the backend (`python-dotenv`), Alembic, and the frontend (`envDir`).
- Required variables: `CLOUDDEPLOY_ENV`, `BACKEND_HOST`, `BACKEND_PORT`, `CORS_ALLOW_ORIGINS`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT`, `REDIS_PORT`, `DATABASE_URL`, `TEST_DATABASE_NAME`, `AUTH_SECRET_KEY`, `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS`, `AUTH_LOGIN_MAX_ATTEMPTS`, `AUTH_LOGIN_LOCKOUT_SECONDS`, `VITE_API_BASE_URL`.
- Services and ports: PostgreSQL `127.0.0.1:5432`, Redis `127.0.0.1:6379`, API `127.0.0.1:8000`, Vite `127.0.0.1:5173`.
- Start: `docker compose up -d`; `cd backend && .\.venv\Scripts\python.exe -m alembic upgrade head`; `uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`; `cd frontend && npm run dev`.
- Stop: `Ctrl+C` in both terminals, then `docker compose down`. Never `docker compose down -v`.
- Tests: `cd backend && .\.venv\Scripts\python.exe -m pytest` (macOS/Linux: `.venv/bin/python -m pytest`).

## 11. Architecture decisions

Existing ADRs: ADR-001 modular monolith, ADR-002 control-plane/data-plane separation, ADR-003 provider adapters. No new ADR was required for Step 3: the architecture already prescribes Argon2id hashing, short-lived access tokens, hashed and rotated refresh tokens, revocation on logout, and secure cookie storage. Implementation choices made inside that mandate: `pwdlib` Argon2id, PyJWT HS256 access tokens, opaque random refresh tokens stored as SHA-256 hashes, `SameSite=Lax` HttpOnly cookie scoped to `/api/v1/auth`, in-process login throttling, and single-flight refresh in the frontend.

## 12. Git checkpoint

- **Branch:** `main`.
- **Latest verified commit:** `8032a02 feat(auth): add authentication, authorization, and database foundation`.
- **Earlier commits:** `9bde0a0` Step 2 skeleton, `c13561b` repository baseline.
- **Working tree:** the commit that records this status update follows the hash above; confirm with `git status` before starting new work.

## 13. Known issues and deferred work

- Login throttling is process-local; it does not coordinate across workers or hosts.
- Refresh-token reuse detection is strict: a genuine race between two browser tabs refreshing at the same moment invalidates that user's sessions. The frontend avoids this with a single in-flight refresh, but cross-tab races remain possible.
- On first page load the browser logs a `401` for the session-restore request when no session exists; this is expected but noisy.
- No frontend automated test suite exists; frontend behaviour was verified manually in a browser.
- Deferred: Celery and the Redis client, Docker SDK, Traefik, project and deployment models, Vitest, Playwright, CI.

## 14. AWS status and cost restrictions

- AWS integration status: not started (Step 11 is the eligibility gate).
- AWS resources existing: none.
- AWS account plan verification: not performed.
- No AWS resource may be created without explicit approval and a verified zero-charge allowance. Do not upgrade the account plan. Allowed only after the gate: one EC2 instance, one region, one S3 bucket, one ECR repository, IAM roles. Never: RDS, load balancers, NAT Gateway, Elastic IP, Route 53, EFS, ElastiCache, CloudFront, ECS.

## 15. Next approved task

- **Step:** Execution-plan Step 4 — project and environment management (pending approval).
- **Objective:** Project CRUD with ownership checks, environment labels (development, staging, production), slug uniqueness, application port and health-path configuration, and runtime selection.
- **Prerequisites:** Steps 1–3 complete; PostgreSQL running; migrations applied.
- **Expected output:** `projects` and `environments` tables with migrations, versioned project APIs under `/api/v1/projects`, ownership enforcement on every route, and project screens in the dashboard.
- **Acceptance criteria:** users manage multiple projects; cross-user access is denied; invalid ports and settings are rejected; listing is bounded or paginated.
- **Exclusions:** team invitations, complex RBAC, custom domains, deployment records, Celery, AWS.

## 16. Agent handoff instructions

1. Read `AGENTS.md`.
2. Read `PROJECT_STATUS.md`.
3. Inspect `git status` and the recent commits.
4. Verify the files relevant to the assigned task.
5. Consult the authoritative project documents only where needed.
6. Continue from the documented checkpoint; do not repeat completed work.
7. Ask before changing architectural decisions.
8. Update `PROJECT_STATUS.md` with verified results before stopping.
