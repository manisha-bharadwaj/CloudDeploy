# Automated Testing Summary

Last verified: **2026-12-25** (post-merge against target `manisha-bharadwaj/CloudDeploy` history `c8c42ef`)

Every test is assigned to **one** category below — **zero double-counting**.

## Grand Total

| Suite | Passed | Skipped | Failed | Total |
| --- | ---: | ---: | ---: | ---: |
| Backend (`pytest -v -rs --tb=short`) | 234 | 1 | 0 | 235 |
| Frontend unit (`npx vitest run`) | 7 | 0 | 0 | 7 |
| Frontend E2E (`npx playwright test`) | 1 | 0 | 0 | 1 |
| **Combined** | **242** | **1** | **0** | **243** |

- **Backend execution (post-merge):** `234 passed, 1 skipped in 150.16s (0:02:30)`, `0` warnings.
- **Single skip reason:** `tests/test_storage_and_build_providers_unit.py:400` (`test_local_docker_build_provider_rejects_symlink_dockerfile`) — `OS does not permit creating symbolic links without elevation.` (unprivileged Windows host; runs on Linux/CI or elevated Windows).
- **Frontend unit execution (post-merge):** `2 passed (2)` files, `7 passed (7)` tests (`7.84s`; `envVarsAndAuth.test.tsx`, `pollingAndLifecycle.test.tsx`).
- **Frontend E2E execution:** `1 passed (5.5s)` (`e2e/local-journey.spec.ts` against live FastAPI + Vite + PostgreSQL + Chrome, including responsive overflow checks at `1440×900`, `768×1024`, and `390×844`).
- **Static & build checks (post-merge):** `npx tsc --noEmit` (passed, 0 errors), `npm run build` (passed, `373ms`, `dist/assets/index-DGg8OdQK.js` `305.38 kB`), `docker compose config --quiet` (exit `0`), `alembic current` (`f6a9c2d4e3b1 (head)`).

## Categorized Breakdown (Zero Double-Counting)

### 1. Authentication & Authorization (`35 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_auth.py` | 20 | 0 | 0 |
| `backend/tests/test_env_vars_and_hardening.py` | 15 | 0 | 0 |

Covers Argon2id hashing, HS256 JWT validation/expiry, refresh-token rotation & reuse revocation, login throttling, Fernet/`MultiFernet` encryption & secret masking, reserved env-var rejection, audit logs, request-size & rate-limit middleware, and cross-user isolation.

### 2. ZIP Validation & Security (`57 passed, 1 skipped`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_archive_unit.py` | 29 | 0 | 0 |
| `backend/tests/test_builds_api.py` | 7 | 0 | 0 |
| `backend/tests/test_storage_and_build_providers_unit.py` | 21 | 1 | 0 |

Covers exact `25 MB` (`25,000,000` B) upload / `100 MB` (`100,000,000` B) extracted caps, path traversal / ZIP Slip, absolute & Windows paths, symlinks & special files, duplicate entries, encrypted/corrupted CRC archives, nesting depth (`20`), nested ZIP rejection (extension & `PK` magic bytes), build timeout termination, secret redaction, and temp/archive cleanup.

### 3. Application & Deployment APIs (`81 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_health.py` | 1 | 0 | 0 |
| `backend/tests/test_projects.py` | 23 | 0 | 0 |
| `backend/tests/test_environments.py` | 17 | 0 | 0 |
| `backend/tests/test_validation_unit.py` | 21 | 0 | 0 |
| `backend/tests/test_deployment_state_machine_unit.py` | 10 | 0 | 0 |
| `backend/tests/test_deployments_api_and_worker.py` | 6 | 0 | 0 |
| `backend/tests/test_deployments_step8_step9.py` | 3 | 0 | 0 |

Covers CRUD, ownership checks, deterministic pagination, health-check path validation, conflict mapping, state-machine transition rules, idempotency, retries, cancellation, rollback, stop/restart, and Celery task orchestration.

### 4. Docker Lifecycle & Routing (`43 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_docker_runtime_unit.py` | 22 | 0 | 0 |
| `backend/tests/test_docker_runtime_integration.py` | 2 | 0 | 0 |
| `backend/tests/test_docker_build_integration.py` | 2 | 0 | 0 |
| `backend/tests/test_routing_provider_unit.py` | 15 | 0 | 0 |
| `backend/tests/test_traefik_routing_integration.py` | 1 | 0 | 0 |
| `backend/tests/test_e2e_local_journey_integration.py` | 1 | 0 | 0 |

Covers container security defaults (`cap_drop: ["ALL"]`, `no-new-privileges`, CPU/mem/PID caps, no Docker socket mount), real Docker build & runtime integration, hostname validation & injection prevention, Traefik file-provider routing, and full real PG + Redis + Docker + Traefik deployment journey.

### 5. Monitoring & Log Streaming (`11 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_runtime_monitoring_unit.py` | 7 | 0 | 0 |
| `backend/tests/test_phase_b_lifecycle_and_streaming.py` | 4 | 0 | 0 |

Covers HTTP health checks, CPU/memory/PID/network metrics normalization, uptime calculation, unexpected container crash detection (`CONTAINER_CRASHED`), user quotas, project deprecation lifecycle, and bounded `5 MiB` (`5,242,880` B) SSE log streaming with secret redaction and disconnect `close()`.

### 6. Database Integrity & Isolation (`5 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_migrations.py` | 5 | 0 | 0 |

Covers full Alembic upgrade/downgrade chain through head `f6a9c2d4e3b1` and schema integrity on an isolated test database.

### 7. GitHub Integration (`2 passed`)

| Test file | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `backend/tests/test_github_webhooks.py` | 2 | 0 | 0 |

Covers encrypted webhook-secret CRUD (never echoed), HMAC-SHA256 constant-time signature verification, invalid-signature rejection, replay/duplicate delivery deduplication, exact repository & branch matching, deprecated-project blocking, and enqueue-failure recovery.

### 8. Frontend Functionality (`8 passed`)

| Suite / File | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| `frontend/src/__tests__/envVarsAndAuth.test.tsx` + `pollingAndLifecycle.test.tsx` (Vitest) | 7 | 0 | 0 |
| `frontend/e2e/local-journey.spec.ts` (Playwright) | 1 | 0 | 0 |

Covers auth & secret masking UI, `2.5s` non-overlapping polling loop and unmount cleanup, deprecation action UX, full browser user journey, and responsive overflow checks across desktop (`1440×900`), tablet (`768×1024`), and mobile (`390×844`).

## Reproducible Commands

```powershell
# Backend (from backend/)
.\.venv\Scripts\python.exe -m pytest -v -rs --tb=short

# Frontend (from frontend/)
npx tsc --noEmit
npx vitest run
npm run build
# With backend (127.0.0.1:8000) and Vite (127.0.0.1:5173) running:
npx playwright test
```
