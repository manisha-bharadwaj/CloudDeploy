# Performance Benchmark Report

Measured locally with unmodified [`scripts/benchmark_api.py`](../scripts/benchmark_api.py)
against a live Uvicorn (`127.0.0.1:8010`) + PostgreSQL 16.16 instance (no mocked DB).
Raw JSON artifact: [`docs/interview-evidence/benchmark-results.json`](interview-evidence/benchmark-results.json).

## Environment & Server/Database Configuration

- **OS:** `Windows-10-10.0.26200-SP0`
- **CPU:** `Intel(R) Core(TM) Ultra 5 125H` (`18` logical CPUs)
- **Python:** `3.11.9`
- **FastAPI:** `0.162.4`
- **Uvicorn:** `0.54.0` (single worker, no `--reload`, bound to `127.0.0.1:8010`)
- **Database:** `PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit` (Docker Desktop container; `Up 5 seconds` during the `2026-12-24T19:43:47Z` run vs `Up 2 hours` during the earlier warm run)
- **Workload:** `200` requests per endpoint, `concurrency=10` (`5` sequential uncounted warm-up requests per endpoint)
- **Rate-limit override (benchmark Uvicorn process only):** `API_RATE_LIMIT_PER_MINUTE=10000`, `API_SENSITIVE_RATE_LIMIT_PER_MINUTE=10000`

## Latest Reproduced Results (`2026-12-24T19:43:47Z`, cold DB boot)

| Endpoint | Path | p50 (ms) | p95 (ms) | p99 (ms) | RPS | Error % | `< 300ms p95` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | :---: |
| Health check | `GET /health` | 27.13 | 40.46 | 44.88 | 343.3 | 0.00% | PASS |
| Current user profile | `GET /api/v1/users/me` | 135.02 | 216.62 | 302.65 | 69.3 | 0.00% | PASS |
| List projects | `GET /api/v1/projects` | 165.77 | 212.15 | 235.30 | 59.3 | 0.00% | PASS |
| Get project detail | `GET /api/v1/projects/{id}` | 158.13 | 248.10 | 368.63 | 59.2 | 0.00% | PASS |
| List deployments | `GET /api/v1/projects/{id}/deployments` | 175.81 | 234.91 | 246.99 | 55.3 | 0.00% | PASS |
| Project health summary | `GET /api/v1/projects/{id}/health` | 196.45 | 300.22 | 414.03 | 47.0 | 0.00% | FAIL (+0.22 ms) |

**Result summary:** **5/6** tested lightweight endpoints passed `< 300 ms` p95 with **`0.00%` error rate** across all 1,200 timed requests. `GET /api/v1/projects/{id}/health` measured `300.22 ms` p95 (`0.22 ms` above the `300 ms` threshold) immediately after a cold Docker Desktop / PostgreSQL startup.

## Previous (Warm DB) vs Latest (Cold DB) Comparison

| Endpoint | Prev p50 (ms) | New p50 (ms) | Prev p95 (ms) | New p95 (ms) | p95 Δ (ms) | p95 Δ (%) | Prev p99 (ms) | New p99 (ms) | Prev RPS | New RPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /health` | 28.52 | 27.13 | 44.36 | 40.46 | -3.90 | -8.8% | 49.44 | 44.88 | 321.0 | 343.3 |
| `GET /api/v1/users/me` | 126.03 | 135.02 | 193.28 | 216.62 | +23.34 | +12.1% | 307.01 | 302.65 | 71.9 | 69.3 |
| `GET /api/v1/projects` | 161.20 | 165.77 | 198.88 | 212.15 | +13.27 | +6.7% | 217.04 | 235.30 | 60.4 | 59.3 |
| `GET /api/v1/projects/{id}` | 113.96 | 158.13 | 209.85 | 248.10 | +38.25 | +18.2% | 237.97 | 368.63 | 75.2 | 59.2 |
| `GET /api/v1/projects/{id}/deployments` | 113.22 | 175.81 | 151.85 | 234.91 | +83.06 | +54.7% | 191.82 | 246.99 | 84.1 | 55.3 |
| `GET /api/v1/projects/{id}/health` | 121.90 | 196.45 | 175.06 | 300.22 | +125.16 | +71.5% | 196.86 | 414.03 | 78.4 | 47.0 |

*(Previous run: 2026-12-24 earlier session against PostgreSQL `Up 2 hours`; raw JSON was not persisted for that earlier run. Latest reproduced run: `2026-12-24T19:43:47Z`, persisted in [`benchmark-results.json`](interview-evidence/benchmark-results.json).)*

## Variance & Root-Cause Analysis

1. **Query fan-out on `GET /api/v1/projects/{id}/health`:** The endpoint executes **9 synchronous SQL queries per request** even with zero deployments:
   - `get_current_user` + `lazy="selectin"` on `User.refresh_tokens`, `User.projects`, and `Project.environments` = **4 queries**.
   - `get_project_service` + `Project.environments` = **2 queries**.
   - `get_project_health_summary` queries `environments`, `domains`, and `deployments` = **3 queries** (plus 2 additional queries per environment when an active deployment exists).
2. **Cold Docker Desktop / PostgreSQL startup:** PostgreSQL had been running for only `5 seconds` (vs `2 hours` in the previous run). DB-free `GET /health` actually improved (`44.36 ms → 40.46 ms`), confirming the slowdown was specific to DB round-trips / WSL2 TCP proxy / cold buffer cache and scaled proportionally with per-request query count.
3. **Single-worker Uvicorn & no HTTP keep-alive:** A single Uvicorn worker serializes synchronous DB work per threadpool slice, and `scripts/benchmark_api.py` opens a fresh TCP connection per request (including loopback connect/close overhead).
4. **Straightforward future optimizations (not applied during benchmark freeze):** Switch `User` relationships off `lazy="selectin"`, consolidate `get_project_health_summary` into joined/batched queries, and run multi-worker Uvicorn.

## Benchmark Correctness & Methodology Review

1. **True concurrency:** `ThreadPoolExecutor(max_workers=10)` issues 10 concurrent requests using a separate `http.client.HTTPConnection` per request (no keep-alive pooling, so loopback TCP connect/close overhead is included—making numbers slightly conservative).
2. **Failure accounting:** Both HTTP status codes `>= 400` and socket/connection exceptions increment `errors`. `meets_300ms_p95` requires `p95 < 300.0` **and** `errors == 0`.
3. **Percentile formula:** Nearest-rank method `ceil((pct / 100.0) * len(ordered)) - 1` on sorted latencies. For `N = 200`, `p50` is the 100th value, `p95` is the 190th value, and `p99` is the 198th value.
4. **Warm-up:** `5` sequential uncounted `GET` requests run per endpoint immediately before each timed concurrent batch.
5. **Auth & test-data setup:** Registers 1 fresh random user, creates 1 project + 1 `production` environment (`0` builds/deployments), and deletes the temporary project in `finally:`. **Honest caveat:** the temporary user row remains in the dev database, and this workload measures small-dataset read paths rather than high-cardinality production tables.
6. **Rate-limit override:** Setting `API_RATE_LIMIT_PER_MINUTE=10000` and `API_SENSITIVE_RATE_LIMIT_PER_MINUTE=10000` on the benchmark Uvicorn process prevents `429 Too Many Requests` distortion across `1,234` requests (`6 × (200 + 5)` + 4 setup/cleanup requests) in ~15 seconds.
7. **Scope restriction:** Sub-300ms p95 claims apply **strictly** to the 6 measured lightweight read/metadata endpoints above (**5/6** passed on cold DB boot, **6/6** passed on warm DB)—**never** to ZIP uploads, Docker image builds, or async container deployments.

## Streaming & Polling Measurements

- **Frontend polling interval:** `POLL_INTERVAL_MS = 2500` (2.5s sequential non-overlapping `setTimeout`, verified with Vitest fake timers in `frontend/src/__tests__/pollingAndLifecycle.test.tsx`).
- **Log streaming budget:** Hard cap `LOG_STREAM_MAX_BYTES = 5,242,880` bytes (5 MiB) enforced line-by-line via SSE in `GET /api/v1/deployments/{id}/logs/stream`; verified truncation, secret redaction, and handle `close()` on client disconnect in `backend/tests/test_phase_b_lifecycle_and_streaming.py`.

## Reproduce (Windows PowerShell)

```powershell
# Terminal 1 — Start Uvicorn (single worker, no --reload, benchmark rate-limit override)
$env:API_RATE_LIMIT_PER_MINUTE="10000"
$env:API_SENSITIVE_RATE_LIMIT_PER_MINUTE="10000"
cd D:\.vscode\CloudDeploy\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# Terminal 2 — Run benchmark and save raw JSON artifact
cd D:\.vscode\CloudDeploy
.\backend\.venv\Scripts\python.exe scripts\benchmark_api.py `
  --base-url http://127.0.0.1:8010 `
  --requests 200 `
  --concurrency 10 `
  --json-out docs\interview-evidence\benchmark-results.json
```
