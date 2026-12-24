# Architecture, Diagrams & Interview Q&A

## System Architecture

```mermaid
flowchart TB
    Browser["React + TypeScript Dashboard (Vite)"]
    API["FastAPI Control Plane (Modular Monolith)"]
    Worker["Celery Worker (Async Orchestration)"]
    PG[(PostgreSQL 16)]
    Redis[(Redis 7 Broker)]
    Storage["Local Filesystem Storage"]
    Docker["Docker Engine API (SDK)"]
    Traefik["Traefik v3.2 Reverse Proxy"]
    App["User App Container (clouddeploy-apps)"]

    Browser <-->|"REST / SSE"| API
    API --> PG
    API --> Redis
    Redis --> Worker
    Worker --> PG
    Worker --> Storage
    Worker --> Docker
    Docker --> App
    Worker -->|"Atomic YAML route files"| Traefik
    Traefik --> App
```

## Database Relationship Overview

```mermaid
erDiagram
    USERS ||--o{ REFRESH_TOKENS : has
    USERS ||--o{ PROJECTS : owns
    USERS ||--o{ AUDIT_LOGS : generates
    PROJECTS ||--o{ ENVIRONMENTS : contains
    PROJECTS ||--o{ BUILDS : produces
    PROJECTS ||--o{ DEPLOYMENTS : tracks
    PROJECTS ||--o{ DOMAINS : exposes
    PROJECTS ||--o| GITHUB_CONNECTIONS : connects
    ENVIRONMENTS ||--o{ ENVIRONMENT_VARIABLES : configures
    ENVIRONMENTS ||--o{ DEPLOYMENTS : hosts
    BUILDS ||--o{ DEPLOYMENTS : supplies
    DEPLOYMENTS ||--o{ DEPLOYMENT_EVENTS : logs
    DEPLOYMENTS ||--o{ HEALTH_CHECKS : checks
    DEPLOYMENTS ||--o{ METRIC_SAMPLES : measures
    GITHUB_CONNECTIONS ||--o{ WEBHOOK_DELIVERIES : records
```

## Deployment Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> VALIDATING
    QUEUED --> CANCELLED
    VALIDATING --> BUILDING
    VALIDATING --> DEPLOYING
    VALIDATING --> FAILED
    BUILDING --> DEPLOYING
    BUILDING --> FAILED
    DEPLOYING --> STARTING
    DEPLOYING --> FAILED
    STARTING --> HEALTH_CHECKING
    STARTING --> FAILED
    HEALTH_CHECKING --> RUNNING
    HEALTH_CHECKING --> FAILED
    RUNNING --> STOPPING
    RUNNING --> DELETING
    STOPPING --> STOPPED
    STOPPED --> STARTING
    STOPPED --> DELETING
    DELETING --> DELETED
```

## Key Interview Q&As

1. **Why FastAPI?** Native Pydantic v2 validation, OpenAPI schema generation, dependency injection for clean provider overrides in tests, and async support for SSE log/event streaming.
2. **Why PostgreSQL?** Authoritative relational source of truth with transactions, foreign-key cascades, unique constraints (slugs, idempotency keys, webhook `delivery_id`), and `SELECT ... FOR UPDATE` row locking for refresh-token rotation and deployment execution.
3. **Why Redis and Celery?** Decouples slow Docker builds/deploys from HTTP requests. Redis acts strictly as the broker/result backend—PostgreSQL stays the source of truth so state is never lost on worker restart.
4. **Why Docker?** Reproducible single-container builds and lifecycle control via the Docker SDK with explicit CPU, memory, PID, capability, and network constraints.
5. **Why Traefik?** Dynamic file-based routing without mounting the Docker socket into the proxy or user containers. Atomic JSON-subset YAML files prevent rule injection.
6. **Why a modular monolith?** Clean module boundaries (`auth`, `projects`, `environments`, `env_vars`, `builds`, `deployments`, `github`, `audit`) plus separate API and worker processes give operational clarity without premature microservice overhead.
7. **How do idempotency and retries work?** Unique `(project_id, idempotency_key)` constraint deduplicates duplicate requests and webhook deliveries (`gh:<delivery_id>`). Transient outages retry with bounded exponential backoff; permanent failures fail immediately.
8. **How are state transitions guarded?** One central domain state machine (`backend/app/domain/deployments.py`) validates every transition and records a timestamped `DeploymentEvent`.
9. **How does rollback work?** Targets a prior `RUNNING`/`STOPPED` deployment, verifies its retained image still exists locally, deploys without rebuilding, runs HTTP health checks, switches Traefik traffic only on healthy pass, and leaves the active release untouched on failure.
10. **Container security trade-offs?** Non-privileged, `cap_drop: ["ALL"]`, `no-new-privileges:true`, CPU/mem/PID limits, no swap overflow, zero host/socket mounts, isolated `clouddeploy-apps` network—balanced with an honest documented caveat that standard Docker is not a hostile-code sandbox (would require gVisor/microVMs for untrusted multi-tenant SaaS).
11. **SSE versus polling?** `2.5s` sequential non-overlapping polling keeps deployment list summaries simple and resilient; SSE (`GET /events/stream` and `GET /logs/stream`) provides real-time line-by-line streaming with a 5 MiB byte cap and clean disconnect cancellation.
12. **Performance bottlenecks?** Measured p50 is ~28.5ms on `/health` vs ~113–161ms on authenticated reads due to `lazy="selectin"` on `User` relationships during `get_current_user` plus single-worker dev Uvicorn.
