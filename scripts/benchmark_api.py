"""Reproducible local latency benchmark for CloudDeploy lightweight API endpoints.

Uses Python standard library only (zero external packages). Measures p50, p95,
p99, RPS, and error rate across a documented workload against a live local
FastAPI + PostgreSQL instance, and cleans up its temporary project afterward.

Usage:
    # Start API in a separate terminal with higher rate limit for benchmarking:
    #   $env:API_RATE_LIMIT_PER_MINUTE="10000"
    #   .\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    #
    # Then run:
    #   .\backend\.venv\Scripts\python.exe scripts/benchmark_api.py --requests 200 --concurrency 10
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import platform
import statistics
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def _request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict | None = None,
    timeout: float = 10.0,
) -> tuple[int, float, bytes]:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Accept": "application/json", **(headers or {})}
    if payload is not None:
        req_headers["Content-Type"] = "application/json"
    start = time.perf_counter()
    try:
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        data = resp.read()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return resp.status, elapsed_ms, data
    finally:
        conn.close()


def _bench_endpoint(
    host: str,
    port: int,
    name: str,
    path: str,
    headers: dict[str, str],
    total_requests: int,
    concurrency: int,
) -> dict:
    # Warm-up (not counted).
    for _ in range(5):
        _request(host, port, "GET", path, headers=headers)

    latencies: list[float] = []
    errors = 0
    wall_start = time.perf_counter()

    def _one(_: int) -> tuple[int, float]:
        status, elapsed_ms, _ = _request(host, port, "GET", path, headers=headers)
        return status, elapsed_ms

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_one, i) for i in range(total_requests)]
        for future in as_completed(futures):
            try:
                status, elapsed_ms = future.result()
                latencies.append(elapsed_ms)
                if status >= 400:
                    errors += 1
            except Exception:
                errors += 1

    wall_seconds = max(0.0001, time.perf_counter() - wall_start)
    p50 = _percentile(latencies, 50)
    p95 = _percentile(latencies, 95)
    p99 = _percentile(latencies, 99)
    mean_ms = statistics.fmean(latencies) if latencies else 0.0
    error_rate = (errors / total_requests) * 100.0
    return {
        "name": name,
        "path": path,
        "requests": total_requests,
        "concurrency": concurrency,
        "errors": errors,
        "error_rate_pct": round(error_rate, 2),
        "rps": round(total_requests / wall_seconds, 1),
        "mean_ms": round(mean_ms, 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
        "meets_300ms_p95": p95 < 300.0 and errors == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark CloudDeploy API latency.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    parsed = urlparse(args.base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 8000

    # Register a temporary benchmark user and project.
    suffix = uuid.uuid4().hex[:8]
    email = f"bench-{suffix}@example.com"
    password = f"bench-pass-{suffix}-1234"
    status, _, reg_data = _request(
        host,
        port,
        "POST",
        "/api/v1/auth/register",
        body={"email": email, "password": password},
    )
    if status != 201:
        print(f"ERROR: Could not register benchmark user (HTTP {status}): {reg_data}", file=sys.stderr)
        return 1
    token = json.loads(reg_data)["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    status, _, proj_data = _request(
        host,
        port,
        "POST",
        "/api/v1/projects",
        headers=auth_headers,
        body={"name": f"Bench App {suffix}", "application_port": 8080},
    )
    if status != 201:
        print(f"ERROR: Could not create benchmark project (HTTP {status}): {proj_data}", file=sys.stderr)
        return 1
    project_id = json.loads(proj_data)["id"]

    env_status, _, env_data = _request(
        host,
        port,
        "POST",
        f"/api/v1/projects/{project_id}/environments",
        headers=auth_headers,
        body={"name": "production"},
    )
    if env_status != 201:
        print(f"WARNING: Could not create benchmark env (HTTP {env_status})", file=sys.stderr)

    endpoints = [
        ("Health check", "/health", {}),
        ("Current user profile", "/api/v1/users/me", auth_headers),
        ("List projects", "/api/v1/projects", auth_headers),
        ("Get project detail", f"/api/v1/projects/{project_id}", auth_headers),
        ("List deployments", f"/api/v1/projects/{project_id}/deployments", auth_headers),
        ("Project health summary", f"/api/v1/projects/{project_id}/health", auth_headers),
    ]

    results = []
    try:
        for name, path, hdrs in endpoints:
            results.append(
                _bench_endpoint(
                    host, port, name, path, hdrs, args.requests, args.concurrency
                )
            )
    finally:
        # Clean up temporary benchmark project.
        _request(host, port, "DELETE", f"/api/v1/projects/{project_id}", headers=auth_headers)

    report = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
            "base_url": args.base_url,
            "requests_per_endpoint": args.requests,
            "concurrency": args.concurrency,
        },
        "results": results,
    }

    print(f"Environment: {report['environment']['os']} | Python {report['environment']['python']} | CPUs: {report['environment']['cpu_count']}")
    print(f"Workload: {args.requests} requests/endpoint, concurrency={args.concurrency}")
    print()
    print(f"{'Endpoint':<26} {'p50 (ms)':>9} {'p95 (ms)':>9} {'p99 (ms)':>9} {'RPS':>7} {'Err%':>6} {'<300ms':>8}")
    print("-" * 80)
    for row in results:
        verdict = "PASS" if row["meets_300ms_p95"] else "FAIL"
        print(
            f"{row['name']:<26} {row['p50_ms']:>9.2f} {row['p95_ms']:>9.2f} "
            f"{row['p99_ms']:>9.2f} {row['rps']:>7.1f} {row['error_rate_pct']:>6.2f} {verdict:>8}"
        )

    if args.json_out:
        from pathlib import Path

        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
