# CloudDeploy Lite — Interview Evidence & Resume Claim Verification

This directory provides verified, source-grounded evidence for every architectural
choice, security control, test count, and performance claim made for CloudDeploy Lite.
**AWS integration is intentionally skipped in this local release.**

## Resume Claim Verification Table

| Claim | Enforced / Actual Value | Evidence |
| --- | --- | --- |
| FastAPI modular monolith + PostgreSQL + Alembic | 14 application tables (+ `alembic_version`) across 7 migrations (head `f6a9c2d4e3b1`) | `backend/app/modules/`, `backend/migrations/versions/` |
| JWT + Argon2id + refresh rotation & reuse detection | Argon2id (`pwdlib`), HS256 JWT, SHA-256 hashed rotating cookies | `backend/app/core/security.py`, `backend/tests/test_auth.py` |
| ZIP upload & extraction limits | Upload: **25 MB (`25,000,000` B)**; Extracted: **100 MB (`100,000,000` B)**; Max depth: **20**; nested ZIPs rejected | `backend/app/core/config.py`, `backend/app/modules/builds/archive.py`, `backend/tests/test_archive_unit.py` |
| Docker builds & runtime isolation | Non-privileged, `cap_drop: ["ALL"]`, `no-new-privileges`, CPU/mem/PID caps, no Docker socket mounts | `backend/app/providers/runtime/docker.py`, `backend/app/providers/build/docker.py` |
| User-level resource quotas | 20 active projects, 10 active deployments, 3 concurrent in-flight deployments | `backend/app/core/config.py`, `backend/tests/test_phase_b_lifecycle_and_streaming.py` |
| Bounded live log streaming | **5 MiB (`5,242,880` B)** line-by-line SSE stream with secret redaction & disconnect `close()` | `backend/app/modules/deployments/router.py`, `backend/tests/test_phase_b_lifecycle_and_streaming.py` |
| Non-overlapping status polling | **2.5s (`POLL_INTERVAL_MS = 2500`)** sequential `setTimeout`, stops when settled, cleans up on unmount | `frontend/src/features/deployments/ProjectDeploymentsSection.tsx`, `frontend/src/__tests__/pollingAndLifecycle.test.tsx` |
| Sub-300ms p95 lightweight API latency | **5/6** endpoints `< 300 ms` p95 across both warm & cold runs (**40.46 – 248.10 ms**, `0.00%` errors); `GET /projects/{id}/health` was `175.06 ms` warm / **`300.22 ms`** on cold DB boot (`+0.22 ms`) | `scripts/benchmark_api.py`, [`benchmark-results.json`](benchmark-results.json), [`performance-benchmark.md`](performance-benchmark.md) |
| Encrypted env vars & audit logging | Fernet / `MultiFernet` at rest, write-only secret APIs, 90-day `audit_logs` retention | `backend/app/core/encryption.py`, `backend/tests/test_env_vars_and_hardening.py` |
| Secure GitHub webhooks | HMAC-SHA256 constant-time verification, replay dedup, exact repo & branch check | `backend/app/modules/github/`, `backend/tests/test_github_webhooks.py` |
| Automated CI/CD pipeline | 3-job GitHub Actions workflow (`backend-ci`, `frontend-ci`, `compose-and-e2e`) | `.github/workflows/ci.yml` |
| Comprehensive automated test suite | Backend Pytest + Frontend Vitest + Playwright E2E (see exact counts in `testing-summary.md`) | `testing-summary.md` |

## Documents

- [`architecture-and-diagrams.md`](architecture-and-diagrams.md) — Mermaid architecture, ER, and deployment state diagrams + 12 technical Q&As.
- [`security-decisions.md`](security-decisions.md) — Defense-in-depth decisions & explicit Docker sandbox limitations.
- [`testing-summary.md`](testing-summary.md) — Categorized test breakdown with zero double-counting.
- [`performance-benchmark.md`](performance-benchmark.md) — Real measured latency report.
- [`ci-cd-and-webhooks.md`](ci-cd-and-webhooks.md) — CI/CD workflow & webhook security summary.
- [`known-limitations.md`](known-limitations.md) — Honest engineering limitations & trade-offs.
