# Performance Benchmark Evidence

Full report & methodology review: [`docs/performance-benchmark.md`](../performance-benchmark.md).
Reproducible script: [`scripts/benchmark_api.py`](../../scripts/benchmark_api.py).
Raw reproduced JSON artifact: [`benchmark-results.json`](benchmark-results.json) (`2026-12-24T19:43:47Z`).

Measured on `Windows-10-10.0.26200-SP0`, `Intel(R) Core(TM) Ultra 5 125H` (18 CPUs), Python `3.11.9`, FastAPI `0.162.4`, Uvicorn `0.54.0` (single worker, no `--reload`), PostgreSQL `16.16` (Docker Desktop, cold boot `Up 5s`), `200` requests/endpoint, `concurrency=10`, `0.00%` error rate:

| Endpoint | Prev p95 (warm DB) | New p95 (cold DB) | New p50 | New p99 | New RPS | Err % | `< 300ms p95` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /health` | 44.36 | 40.46 | 27.13 | 44.88 | 343.3 | 0.00% | PASS |
| `GET /api/v1/users/me` | 193.28 | 216.62 | 135.02 | 302.65 | 69.3 | 0.00% | PASS |
| `GET /api/v1/projects` | 198.88 | 212.15 | 165.77 | 235.30 | 59.3 | 0.00% | PASS |
| `GET /api/v1/projects/{id}` | 209.85 | 248.10 | 158.13 | 368.63 | 59.2 | 0.00% | PASS |
| `GET /api/v1/projects/{id}/deployments` | 151.85 | 234.91 | 175.81 | 246.99 | 55.3 | 0.00% | PASS |
| `GET /api/v1/projects/{id}/health` | 175.06 | 300.22 | 196.45 | 414.03 | 47.0 | 0.00% | FAIL (+0.22 ms) |

**Why `GET /api/v1/projects/{id}/health` hit `300.22 ms`:** it executes **9 synchronous SQL queries per request** (4 from `get_current_user` + `lazy="selectin"`, 2 from `get_project_service`, 3 from `get_project_health_summary`), so the cold Docker Desktop / PostgreSQL startup (`Up 5 seconds` vs `Up 2 hours`) amplified DB round-trip latency while DB-free `GET /health` improved (`44.36 → 40.46 ms`).

**Scope:** Applies strictly to the 6 measured lightweight endpoints above—never to ZIP uploads, Docker image builds, or async container deployments.
