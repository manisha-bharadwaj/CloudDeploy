# CloudDeploy --- System Architecture

**Document type:** Technical Architecture Specification\
**Project:** CloudDeploy\
**Version:** 1.0\
**Status:** Proposed\
**Architecture style:** Modular monolith, asynchronous workers,
provider-based infrastructure abstraction\
**Primary deployment modes:** Standalone / self-hosted and AWS-backed

------------------------------------------------------------------------

## 1. Purpose

CloudDeploy is a self-service container deployment and management
platform. It enables developers to upload source code or connect a Git
repository, build container images, deploy applications, expose them
through public URLs, inspect logs, monitor health, manage versions, and
roll back deployments.

The platform must operate in two infrastructure modes:

1.  **Standalone mode:** CloudDeploy uses a Docker-compatible host,
    local PostgreSQL, local storage, a local image registry when needed,
    and a reverse proxy.
2.  **AWS-backed mode:** CloudDeploy uses AWS services such as S3, ECR,
    EC2 or ECS, and CloudWatch where appropriate.

The same product APIs and core business workflows should work across
supported providers. Provider-specific behavior must be isolated behind
explicit interfaces and capability contracts.

This document describes the target architecture. It is not a requirement
to implement every component at once. Implementation is phased, and
optional components should only be introduced when their corresponding
feature is built.

------------------------------------------------------------------------

## 2. Goals and non-goals

### 2.1 Goals

-   Provide a self-service interface for deploying containerized
    applications.
-   Support ZIP uploads initially and Git repository integration in a
    later phase.
-   Build Docker images from user-provided source and Dockerfiles.
-   Deploy and manage applications through local Docker or AWS runtimes.
-   Provide stable application routing and generated URLs.
-   Track deployment lifecycle, build history, logs, health, and
    versions.
-   Support restart, stop, delete, and rollback operations.
-   Execute long-running build and deployment tasks asynchronously.
-   Recover safely from worker crashes and transient infrastructure
    failures.
-   Enforce user ownership, project authorization, resource limits, and
    secret protection.
-   Keep the control plane independent from the selected workload
    runtime.
-   Make the system testable through provider contract tests and
    integration tests.

### 2.2 Non-goals for the initial architecture

-   Kubernetes orchestration.
-   Building a custom container runtime.
-   A custom distributed message broker.
-   Microservices for every business domain.
-   Multi-cloud support beyond local infrastructure and AWS.
-   Billing, metering, and payment processing.
-   Arbitrary virtual machine hosting.
-   Guaranteed zero-downtime deployment for every provider and
    application.
-   Running untrusted code directly on the control-plane host without
    isolation.

------------------------------------------------------------------------

## 3. Architectural principles

1.  **Modular monolith first:** Keep business domains in one backend
    codebase with clear module boundaries. Run API and worker processes
    separately when needed.
2.  **Control plane versus data plane:** The control plane manages
    projects, configuration, deployments, and desired state. The data
    plane builds and runs user workloads.
3.  **Provider abstraction:** Local and AWS-specific operations are
    implemented behind interfaces with explicit capabilities.
4.  **PostgreSQL is authoritative:** Persistent business state and
    deployment state live in PostgreSQL. Redis is not the source of
    truth.
5.  **Asynchronous execution:** Builds, image pushes, deployments,
    health checks, and cleanup run in background workers.
6.  **Idempotent operations:** Retried jobs must not create uncontrolled
    duplicate resources.
7.  **Observable lifecycle:** Every meaningful deployment transition
    creates a timestamped event.
8.  **Secure by default:** User workloads, build contexts, secrets,
    credentials, and infrastructure permissions are treated as untrusted
    or sensitive.
9.  **Incremental delivery:** Local deployment is completed before AWS
    integration; advanced features build on stable contracts.
10. **No technology without a requirement:** Add Redis, Prometheus, ECS,
    CloudWatch, or other infrastructure only when a defined feature
    needs it.

------------------------------------------------------------------------

## 4. System context

### 4.1 External actors

-   **Developer:** Creates projects, configures applications, deploys
    versions, views logs, and manages runtime settings.
-   **GitHub:** Provides source repositories and webhook events in the
    Git integration phase.
-   **Local Docker Engine:** Builds images and runs containers in
    standalone mode.
-   **AWS:** Provides cloud storage, image registry, compute, logging,
    and managed database capabilities in AWS mode.
-   **End-user traffic:** Accesses deployed applications through
    generated domains and the reverse proxy.

### 4.2 System context diagram

``` mermaid
flowchart LR
    Developer[Developer / User]
    Browser[Web Browser]
    GitHub[GitHub]
    CloudDeploy[CloudDeploy Control Plane]
    Local[Local Docker Infrastructure]
    AWS[AWS Infrastructure]
    Visitors[Application Visitors]

    Developer --> Browser
    Browser <-->|HTTPS / REST / WebSocket| CloudDeploy
    GitHub -->|Webhooks / Source| CloudDeploy
    CloudDeploy -->|Provider APIs| Local
    CloudDeploy -->|AWS SDK / APIs| AWS
    Visitors -->|HTTPS| Local
    Visitors -->|HTTPS| AWS
```

------------------------------------------------------------------------

## 5. High-level architecture

CloudDeploy consists of these logical layers:

1.  **Presentation layer:** React, TypeScript, and Tailwind CSS
    dashboard.
2.  **API layer:** FastAPI routes, request validation, authentication,
    and response serialization.
3.  **Application layer:** Use cases and business workflows for
    projects, builds, deployments, logs, and monitoring.
4.  **Domain layer:** Entities, state transitions, provider-neutral
    contracts, and business rules.
5.  **Infrastructure adapters:** PostgreSQL, Redis queue, local storage,
    S3, Docker, ECR, EC2, ECS, reverse proxy, and CloudWatch
    integrations.
6.  **Worker layer:** Asynchronous execution of build, deployment,
    monitoring, and cleanup jobs.
7.  **Runtime/data plane:** User application containers, networks, and
    routing.

### 5.1 Logical component diagram

``` mermaid
flowchart TB
    UI[React Dashboard]
    API[FastAPI API]
    AUTH[Authentication and Authorization]
    PROJECT[Project Management]
    BUILD[Build Management]
    DEPLOY[Deployment Management]
    ORCH[Deployment Orchestrator]
    LOGS[Logs and Events]
    MON[Monitoring]
    PROVIDERS[Provider Interfaces]
    DB[(PostgreSQL)]
    REDIS[(Redis Queue)]
    WORKER[Background Workers]
    STORAGE[Storage Adapter]
    REGISTRY[Image Registry Adapter]
    RUNTIME[Runtime Adapter]
    ROUTING[Routing Adapter]

    UI <--> API
    API --> AUTH
    API --> PROJECT
    API --> BUILD
    API --> DEPLOY
    API --> LOGS
    API --> MON
    AUTH --> DB
    PROJECT --> DB
    BUILD --> DB
    DEPLOY --> DB
    LOGS --> DB
    DEPLOY --> ORCH
    ORCH --> DB
    ORCH --> REDIS
    REDIS --> WORKER
    WORKER --> PROVIDERS
    PROVIDERS --> STORAGE
    PROVIDERS --> REGISTRY
    PROVIDERS --> RUNTIME
    PROVIDERS --> ROUTING
    WORKER --> DB
```

The diagram is logical rather than a requirement to create one
deployable service per box. In the initial implementation, these modules
live inside the backend application and worker codebase.

------------------------------------------------------------------------

## 6. Control plane and data plane

### 6.1 Control plane

The control plane is responsible for:

-   User authentication and authorization.
-   Project and environment configuration.
-   Deployment requests and desired state.
-   Build and deployment job scheduling.
-   Deployment status and version records.
-   Provider selection and configuration.
-   Logs, events, metrics metadata, and audit records.
-   Dashboard APIs.

The control plane should not perform lengthy build or deployment
operations inside an HTTP request.

### 6.2 Data plane

The data plane performs workload-related operations:

-   Validating and preparing source code.
-   Building container images.
-   Pushing images to registries.
-   Creating, updating, stopping, and deleting workloads.
-   Running health checks.
-   Collecting runtime logs and metrics.
-   Configuring application routing.

The data plane may be local Docker infrastructure or AWS infrastructure.

### 6.3 Separation requirement

The control plane stores provider-neutral deployment state and
provider-specific resource references. It does not assume that every
provider has a Docker container ID. For example:

-   Local Docker may return a container ID.
-   ECS may return a cluster, service, task definition, and task
    references.

Provider-specific identifiers are stored as structured metadata
associated with the deployment.

------------------------------------------------------------------------

## 7. Deployment modes and topology

### 7.1 Standalone mode

``` mermaid
flowchart TB
    User[Developer Browser]
    Proxy[Ingress Reverse Proxy]
    Frontend[React Frontend]
    API[FastAPI API]
    Worker[Deployment Worker]
    Queue[(Redis)]
    DB[(PostgreSQL)]
    Files[Local Source and Artifact Storage]
    Docker[Docker Engine]
    App[User Application Containers]

    User --> Proxy
    Proxy --> Frontend
    Proxy --> API
    API --> DB
    API --> Queue
    Queue --> Worker
    Worker --> DB
    Worker --> Files
    Worker --> Docker
    Docker --> App
    Proxy --> App
```

Standalone mode may run on a developer workstation for development or on
a Linux server for self-hosting.

Requirements:

-   Docker Engine must be available to the trusted runtime adapter.
-   Persistent volumes must be configured for PostgreSQL and required
    platform data.
-   Application traffic must be routed through a reverse proxy.
-   The control plane must not expose the Docker socket to users or
    deployed containers.
-   Build and workload isolation must be strengthened before accepting
    arbitrary untrusted workloads.

### 7.2 AWS-backed mode

The initial AWS topology should use a deliberately small set of
services. The exact compute option is selected per deployment provider.

``` mermaid
flowchart TB
    User[Developer Browser]
    Edge[HTTPS Entry Point / Load Balancer]
    API[CloudDeploy API on EC2 or ECS]
    Worker[CloudDeploy Worker]
    DB[(PostgreSQL: local or RDS)]
    S3[(Amazon S3)]
    ECR[(Amazon ECR)]
    ECS[Amazon ECS Runtime]
    EC2[EC2 Docker Runtime]
    CW[CloudWatch]

    User --> Edge
    Edge --> API
    API --> DB
    API --> S3
    API --> Worker
    Worker --> S3
    Worker --> ECR
    Worker --> ECS
    Worker --> EC2
    ECS --> CW
    EC2 --> CW
    Worker --> CW
```

AWS deployment choices:

-   **EC2 Docker provider:** CloudDeploy uses an EC2 host running
    Docker. This is the simpler initial AWS path and resembles
    standalone Docker operations.
-   **ECS provider:** CloudDeploy uses ECS services and task
    definitions. This is the more advanced managed-container path.

Do not combine both execution models into one implementation
prematurely. Implement EC2 first if the goal is to reuse the local
Docker runtime model, then add ECS as a separate runtime adapter.

### 7.3 Control plane and runtime combinations

  -----------------------------------------------------------------------
  Control plane location  Workload runtime        Support
  ----------------------- ----------------------- -----------------------
  Local                   Local Docker            Primary standalone mode

  AWS                     AWS EC2 Docker          Supported

  AWS                     AWS ECS                 Supported in advanced
                                                  AWS phase

  Local                   AWS runtime             Supported when
                                                  credentials and network
                                                  access are configured
                                                  securely

  AWS                     Local Docker            Advanced; requires
                                                  secure outbound
                                                  connectivity or an
                                                  agent
  -----------------------------------------------------------------------

The control plane location and workload runtime are independent
architectural choices. They should not be represented by one ambiguous
`deployment_mode` field.

------------------------------------------------------------------------

## 8. Backend module architecture

The backend should be a modular monolith with domain-oriented modules.

Suggested structure:

``` text
backend/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── v1/
│   │   │   ├── auth.py
│   │   │   ├── users.py
│   │   │   ├── projects.py
│   │   │   ├── environments.py
│   │   │   ├── builds.py
│   │   │   ├── deployments.py
│   │   │   ├── logs.py
│   │   │   ├── domains.py
│   │   │   └── monitoring.py
│   │   └── dependencies.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── errors.py
│   │   └── observability.py
│   ├── domain/
│   │   ├── entities/
│   │   ├── enums/
│   │   ├── events/
│   │   ├── exceptions/
│   │   └── contracts/
│   ├── modules/
│   │   ├── auth/
│   │   ├── users/
│   │   ├── projects/
│   │   ├── environments/
│   │   ├── builds/
│   │   ├── deployments/
│   │   ├── logs/
│   │   ├── domains/
│   │   ├── monitoring/
│   │   ├── github/
│   │   └── audit/
│   ├── providers/
│   │   ├── storage/
│   │   │   ├── base.py
│   │   │   ├── local.py
│   │   │   └── s3.py
│   │   ├── registry/
│   │   │   ├── base.py
│   │   │   ├── local.py
│   │   │   └── ecr.py
│   │   ├── runtime/
│   │   │   ├── base.py
│   │   │   ├── docker.py
│   │   │   ├── ec2_docker.py
│   │   │   └── ecs.py
│   │   ├── routing/
│   │   │   ├── base.py
│   │   │   └── traefik.py
│   │   └── observability/
│   │       ├── base.py
│   │       └── cloudwatch.py
│   ├── workers/
│   │   ├── worker_app.py
│   │   ├── build_tasks.py
│   │   ├── deployment_tasks.py
│   │   ├── monitoring_tasks.py
│   │   └── cleanup_tasks.py
│   ├── infrastructure/
│   │   ├── database/
│   │   ├── queue/
│   │   ├── storage/
│   │   └── logging/
│   └── schemas/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   └── e2e/
└── pyproject.toml
```

### 8.1 Module responsibilities

  Module         Responsibility
  -------------- ---------------------------------------------------
  Auth           Registration, login, token lifecycle
  Users          User profile and account state
  Projects       Project ownership and configuration
  Environments   Development, staging, production settings
  Builds         Source validation and image build records
  Deployments    Deployment lifecycle and desired state
  Logs           Build/runtime logs and event retrieval
  Domains        Generated domains and custom domain configuration
  Monitoring     Health checks, resource samples, alerts
  GitHub         Repository connections and webhook handling
  Audit          Security-sensitive user and system actions

### 8.2 Dependency rules

-   API routes call application services/use cases.
-   Application services depend on domain contracts, not concrete
    provider SDKs.
-   Provider adapters implement domain contracts.
-   Repositories encapsulate database access.
-   Workers call the same application services or dedicated job
    handlers.
-   Domain code must not import FastAPI, SQLAlchemy, Docker SDK, boto3,
    or Redis clients directly.
-   Provider-specific data must not leak into generic API responses
    unless exposed through a documented provider metadata field.

------------------------------------------------------------------------

## 9. Provider abstraction architecture

Provider abstraction is a central design requirement, but it must
reflect real differences between infrastructure providers.

### 9.1 Provider categories

Use separate interfaces for different infrastructure responsibilities:

-   `StorageProvider`
-   `ImageRegistryProvider`
-   `BuildProvider`
-   `RuntimeProvider`
-   `RoutingProvider`
-   `LogProvider`
-   `MetricsProvider`
-   `SecretProvider`

Do not create one enormous `CloudProvider` interface that forces every
provider to implement unrelated operations.

### 9.2 Example contracts

``` python
from typing import Protocol

class StorageProvider(Protocol):
    def put_object(self, key: str, source_path: str) -> str: ...
    def get_object(self, key: str, destination_path: str) -> None: ...
    def delete_object(self, key: str) -> None: ...


class ImageRegistryProvider(Protocol):
    def push_image(self, local_image: str, target_tag: str) -> str: ...
    def delete_image(self, image_reference: str) -> None: ...


class RuntimeProvider(Protocol):
    def deploy(self, specification: dict) -> dict: ...
    def get_status(self, resource_reference: dict) -> dict: ...
    def stop(self, resource_reference: dict) -> None: ...
    def restart(self, resource_reference: dict) -> None: ...
    def delete(self, resource_reference: dict) -> None: ...
    def get_logs(self, resource_reference: dict, options: dict) -> list: ...
```

These are illustrative contracts. Production interfaces should use typed
request/response models, explicit exceptions, timeouts, and documented
lifecycle semantics.

### 9.3 Provider capability model

Not every provider supports every operation in the same way. Expose
capabilities explicitly.

Example:

``` json
{
  "supports_replicas": true,
  "supports_rolling_update": true,
  "supports_blue_green": false,
  "supports_native_health_checks": true,
  "supports_remote_logs": true,
  "supports_resource_metrics": true
}
```

The API and frontend can use these capabilities to show only supported
operations.

### 9.4 Provider selection

Provider configuration should identify each responsibility independently
where necessary:

``` json
{
  "storage_provider": "s3",
  "registry_provider": "ecr",
  "runtime_provider": "ecs",
  "routing_provider": "aws_load_balancer",
  "log_provider": "cloudwatch"
}
```

A local deployment might use:

``` json
{
  "storage_provider": "local",
  "registry_provider": "local",
  "runtime_provider": "docker",
  "routing_provider": "traefik",
  "log_provider": "docker"
}
```

Provider selection should be validated against the deployment
environment and configured credentials before a job is accepted.

------------------------------------------------------------------------

## 10. Core deployment workflow

### 10.1 ZIP upload to local Docker

``` mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Q as Redis Queue
    participant W as Worker
    participant S as Local Storage
    participant D as Docker
    participant P as Reverse Proxy

    User->>UI: Upload source and select Deploy
    UI->>API: Create deployment request
    API->>API: Authenticate and authorize
    API->>DB: Create build and deployment records
    API->>Q: Enqueue deployment job
    API-->>UI: Return deployment ID
    Q->>W: Deliver job
    W->>S: Retrieve source archive
    W->>W: Validate and prepare build context
    W->>D: Build image
    W->>DB: Persist build result
    W->>D: Start new container
    W->>D: Run health check
    W->>P: Register or update route
    W->>DB: Mark deployment running
    UI->>API: Subscribe to status/log updates
    API-->>UI: Stream deployment events
```

### 10.2 Deployment workflow requirements

-   The API returns a deployment ID promptly after accepting a valid
    request.
-   The worker owns the long-running operation.
-   Every state transition is persisted.
-   The worker records structured errors.
-   A failed build must not replace the currently healthy deployment.
-   A new container should pass health checks before traffic is switched
    when the provider supports that strategy.
-   Temporary workspaces are removed after completion or failure.
-   Retries must be safe and must inspect existing resources before
    creating new ones.
-   The user can query the current status even after reconnecting to the
    dashboard.

------------------------------------------------------------------------

## 11. Deployment lifecycle and state machine

Use a documented state machine. Avoid arbitrary status strings scattered
throughout the code.

Suggested states:

``` text
QUEUED
VALIDATING
BUILDING
PUSHING_IMAGE
DEPLOYING
STARTING
HEALTH_CHECKING
RUNNING
FAILED
CANCEL_REQUESTED
CANCELLED
STOPPING
STOPPED
DELETING
DELETED
ROLLING_BACK
```

Not every provider uses every state. The platform should map provider
events to the common lifecycle while preserving provider-specific
details.

### 11.1 State transition rules

-   `QUEUED` can move to `VALIDATING` or `CANCELLED`.
-   `VALIDATING` can move to `BUILDING`, `FAILED`, or `CANCELLED`.
-   `BUILDING` can move to `PUSHING_IMAGE`, `DEPLOYING` for a local
    image, `FAILED`, or `CANCELLED`.
-   `PUSHING_IMAGE` can move to `DEPLOYING`, `FAILED`, or `CANCELLED`.
-   `DEPLOYING` can move to `STARTING`, `FAILED`, or `CANCELLED`.
-   `STARTING` can move to `HEALTH_CHECKING`, `FAILED`, or `CANCELLED`.
-   `HEALTH_CHECKING` can move to `RUNNING` or `FAILED`.
-   `RUNNING` can move to `STOPPING`, `ROLLING_BACK`, or `DELETING`.
-   `STOPPING` can move to `STOPPED` or `FAILED`.
-   `ROLLING_BACK` can move to `RUNNING` or `FAILED`.
-   `DELETING` can move to `DELETED` or `FAILED`.

All transitions must be validated in one domain-level state transition
component.

### 11.2 Event history

Persist events such as:

-   Deployment requested.
-   Source validated.
-   Build started.
-   Build completed.
-   Image pushed.
-   Runtime resource created.
-   Health check passed.
-   Traffic switched.
-   Deployment failed.
-   Rollback requested.
-   Rollback completed.

Events should include timestamp, deployment ID, event type, safe
structured metadata, and correlation ID. Never include secret values.

------------------------------------------------------------------------

## 12. Build architecture and source handling

### 12.1 Supported source types

Initial: - ZIP upload containing application source and Dockerfile.

Later: - GitHub repository and commit reference. - Configurable branch
and build context. - Optional build configuration file.

### 12.2 Build pipeline

1.  Authenticate the user and verify project access.
2.  Enforce upload size and file type limits.
3.  Store the archive using the configured storage provider.
4.  Validate archive contents before extraction.
5.  Reject path traversal, symlinks where unsafe, and malformed
    archives.
6.  Extract into a unique temporary workspace.
7.  Validate Dockerfile and build context.
8.  Execute the build in a restricted build environment.
9.  Enforce timeout, CPU, memory, disk, and output limits.
10. Capture build logs.
11. Tag the resulting image immutably.
12. Push to a configured registry when required.
13. Persist image digest and build metadata.
14. Clean temporary files.

### 12.3 Image identity

Use immutable image digests for deployment and rollback wherever
possible. Human-readable tags such as project version tags are useful
labels but should not be the only identity used for reproducible
rollbacks.

Example metadata:

``` json
{
  "image_repository": "clouddeploy/portfolio",
  "image_tag": "deployment-42",
  "image_digest": "sha256:...",
  "build_id": "build-uuid"
}
```

### 12.4 Build security

A Docker build can execute arbitrary commands. Do not run untrusted
builds with unrestricted access to the control-plane host, Docker
socket, cloud credentials, or internal network.

The production design should use isolated build workers or a stronger
sandbox boundary. Restrict network egress where feasible, never mount
host secrets into build contexts, and clean up the build environment
after execution.

------------------------------------------------------------------------

## 13. Application networking and routing

### 13.1 Local routing

Use a reverse proxy such as Traefik or Nginx to route hostnames to
application containers.

Example:

``` text
https://portfolio.<configured-domain>
                 |
                 v
          Reverse Proxy
                 |
                 v
        CloudDeploy Route Table
                 |
                 v
        Application Container
```

### 13.2 Routing responsibilities

-   Generate a unique application hostname.
-   Associate hostname with a deployment/runtime target.
-   Configure routing only after health checks pass.
-   Switch traffic to the new target during supported deployment
    strategies.
-   Remove routes when applications are deleted.
-   Support custom domains in a later phase.
-   Automate TLS certificates where domain ownership and DNS
    configuration permit.

### 13.3 Networking security

-   Do not expose every container port publicly.
-   Only the reverse proxy should accept public application traffic.
-   Separate platform management endpoints from user application
    networks.
-   Prevent deployed workloads from reaching internal metadata endpoints
    and sensitive control-plane services.
-   Apply network policies or host firewall rules appropriate to the
    selected runtime.
-   Treat custom domain and hostname input as untrusted.

------------------------------------------------------------------------

## 14. Data architecture

PostgreSQL is the system of record for user, project, build, deployment,
and configuration metadata.

### 14.1 Core entities

  Entity                     Main purpose
  -------------------------- -------------------------------------
  users                      User accounts
  refresh_tokens             Refresh token sessions
  roles                      Authorization roles
  projects                   Application projects
  project_members            Project access and collaboration
  environments               Development, staging, production
  environment_variables      Encrypted runtime configuration
  builds                     Build executions and results
  deployments                Deployment records
  deployment_versions        Version and image references
  deployment_events          State transition history
  deployment_logs            Persisted or indexed log metadata
  infrastructure_providers   Provider configuration references
  domains                    Generated and custom domains
  health_checks              Application health history
  metric_samples             Selected resource metrics
  github_connections         GitHub authorization metadata
  webhook_events             Received webhook event records
  audit_logs                 Security-sensitive activity history

### 14.2 Relationship overview

``` mermaid
erDiagram
    USERS ||--o{ PROJECTS : owns
    USERS ||--o{ REFRESH_TOKENS : has
    PROJECTS ||--o{ PROJECT_MEMBERS : has
    PROJECTS ||--o{ ENVIRONMENTS : contains
    ENVIRONMENTS ||--o{ BUILDS : produces
    ENVIRONMENTS ||--o{ DEPLOYMENTS : contains
    BUILDS ||--o{ DEPLOYMENTS : supplies
    DEPLOYMENTS ||--o{ DEPLOYMENT_EVENTS : records
    DEPLOYMENTS ||--o{ DEPLOYMENT_VERSIONS : references
    DEPLOYMENTS ||--o{ HEALTH_CHECKS : monitors
    PROJECTS ||--o{ DOMAINS : exposes
    PROJECTS ||--o{ ENVIRONMENT_VARIABLES : configures
    USERS ||--o{ AUDIT_LOGS : generates
```

This is a conceptual relationship diagram. The final schema may add join
tables, constraints, indexes, and ownership fields.

### 14.3 Data management rules

-   Use UUIDs or another non-guessable identifier for externally visible
    resources.
-   Enforce foreign keys and uniqueness constraints.
-   Index common filters such as owner, project, status, and creation
    time.
-   Use database transactions for related state updates.
-   Store secrets encrypted using a managed key or a properly protected
    application encryption key.
-   Store hashes rather than plaintext refresh tokens.
-   Do not store unlimited raw logs or high-frequency metrics in
    ordinary relational tables.
-   Apply retention policies to logs, events, and metric samples.
-   Keep deployment image digests and provider resource references for
    reproducibility.

------------------------------------------------------------------------

## 15. Background jobs and reliability

### 15.1 Why workers are required

Builds and deployments can take seconds or minutes. Running them inside
an HTTP request risks request timeouts, duplicated work, and poor
failure recovery.

The API should validate and enqueue a job. Workers execute the operation
and persist progress.

### 15.2 Queue architecture

Redis may be used as the broker or queue backend. A worker framework
such as Celery or RQ should be selected rather than building a custom
queue.

PostgreSQL remains authoritative for job-related business state.

### 15.3 Job categories

-   Source validation.
-   Image build.
-   Image push.
-   Deployment.
-   Health check.
-   Rollback.
-   Runtime log collection.
-   Metrics collection.
-   Cleanup.
-   GitHub webhook processing.

### 15.4 Reliability requirements

-   Jobs have unique IDs and correlation IDs.
-   Operations are idempotent where possible.
-   Jobs have bounded retries and backoff.
-   Permanent errors are not retried indefinitely.
-   Worker leases or framework acknowledgement semantics prevent silent
    job loss.
-   A reconciliation task identifies deployments stuck in transitional
    states.
-   Worker shutdown is graceful.
-   Duplicate webhook events are deduplicated.
-   Resource cleanup is safe to repeat.
-   Job execution and deployment state changes are auditable.

### 15.5 Reconciliation

A periodic reconciliation process should compare database desired state
with provider-observed state.

Examples: - Database says `RUNNING`, but the runtime resource is
missing. - Database says `DEPLOYING`, but the worker crashed. - A
container exists without a matching deployment record. - A route points
to a deleted runtime resource.

The reconciler should apply documented recovery rules and record every
corrective action.

------------------------------------------------------------------------

## 16. API architecture

Use versioned REST endpoints under `/api/v1`.

### 16.1 Authentication

``` http
POST /api/v1/auth/register
POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
GET  /api/v1/users/me
PATCH /api/v1/users/me
```

### 16.2 Projects

``` http
POST   /api/v1/projects
GET    /api/v1/projects
GET    /api/v1/projects/{project_id}
PATCH  /api/v1/projects/{project_id}
DELETE /api/v1/projects/{project_id}
```

### 16.3 Environments and configuration

``` http
POST   /api/v1/projects/{project_id}/environments
GET    /api/v1/projects/{project_id}/environments
PATCH  /api/v1/environments/{environment_id}
GET    /api/v1/environments/{environment_id}/variables
POST   /api/v1/environments/{environment_id}/variables
DELETE /api/v1/environment-variables/{variable_id}
```

Secret values should not be returned in ordinary list or detail
responses after creation.

### 16.4 Builds

``` http
POST /api/v1/projects/{project_id}/builds
GET  /api/v1/projects/{project_id}/builds
GET  /api/v1/builds/{build_id}
POST /api/v1/builds/{build_id}/cancel
```

### 16.5 Deployments

``` http
POST /api/v1/projects/{project_id}/deployments
GET  /api/v1/projects/{project_id}/deployments
GET  /api/v1/deployments/{deployment_id}
POST /api/v1/deployments/{deployment_id}/cancel
POST /api/v1/deployments/{deployment_id}/restart
POST /api/v1/deployments/{deployment_id}/stop
POST /api/v1/deployments/{deployment_id}/rollback
DELETE /api/v1/deployments/{deployment_id}
```

### 16.6 Logs and monitoring

``` http
GET /api/v1/deployments/{deployment_id}/logs
GET /api/v1/deployments/{deployment_id}/events
GET /api/v1/deployments/{deployment_id}/health
GET /api/v1/deployments/{deployment_id}/metrics
```

### 16.7 Real-time updates

Use WebSockets or Server-Sent Events for deployment progress and log
streaming.

Example:

``` text
/ws/deployments/{deployment_id}
```

The real-time channel is an enhancement to, not a replacement for,
persisted status and event APIs. Clients must be able to reconnect and
retrieve missed events.

### 16.8 API standards

-   Validate all request bodies and path parameters.
-   Use consistent error response formats.
-   Enforce authorization at the resource level.
-   Apply pagination to list endpoints.
-   Use request IDs and correlation IDs.
-   Apply rate limits to sensitive and expensive endpoints.
-   Document request and response schemas in OpenAPI.
-   Use idempotency keys for operations where duplicate submission is
    risky.

------------------------------------------------------------------------

## 17. Authentication, authorization, and secrets

### 17.1 Authentication

-   Hash passwords with a modern password hashing algorithm such as
    Argon2id.
-   Use short-lived access tokens.
-   Store refresh token hashes and rotate refresh tokens.
-   Revoke refresh token sessions on logout or suspected compromise.
-   Protect browser sessions using appropriate secure cookie settings if
    cookies are used.
-   Apply login throttling and password reset protections.

### 17.2 Authorization

Begin with user ownership checks. Add project-level roles when
collaboration is implemented.

Suggested roles:

-   Owner.
-   Admin.
-   Developer.
-   Viewer.

Authorization must be enforced on the backend for every project,
environment, build, deployment, log, domain, and secret operation.
Hiding a button in the frontend is not authorization.

### 17.3 Secrets

-   Never store plaintext secrets in source code or logs.
-   Encrypt environment variables at rest.
-   Restrict secret decryption to the component that needs the value.
-   Never return stored secret values through normal APIs.
-   Redact secrets from build and runtime logs where possible.
-   Use IAM roles and temporary credentials for AWS workloads.
-   Do not store long-lived AWS access keys in project environment
    variables.
-   Support key rotation and documented recovery procedures.

------------------------------------------------------------------------

## 18. Observability architecture

Observability has three primary parts: logs, metrics, and traces/events.

### 18.1 Logging

Platform logs: - API logs. - Worker logs. - Provider operation logs. -
Authentication and authorization events.

Application logs: - Container stdout and stderr. - Build output. -
Deployment events.

Use structured logs with fields such as timestamp, severity, service,
request ID, project ID, deployment ID, and provider. Sensitive data must
be redacted.

### 18.2 Metrics

Platform metrics: - API latency and error rate. - Queue depth. - Job
duration. - Worker availability. - Database connection health.

Application metrics: - CPU usage. - Memory usage. - Network activity. -
Restart count. - Health-check success rate. - Uptime.

Prometheus and Grafana can be introduced for self-hosted monitoring.
CloudWatch can be used for AWS-native logs and metrics.

### 18.3 Health checks

Distinguish:

-   **Liveness:** Is the process alive?
-   **Readiness:** Can the process accept work?
-   **Application health:** Does the deployed application respond
    correctly?
-   **Provider health:** Can CloudDeploy communicate with the selected
    infrastructure?

A running container does not automatically mean the application is
healthy.

------------------------------------------------------------------------

## 19. Frontend architecture

Use React, TypeScript, and Tailwind CSS.

Suggested structure:

``` text
frontend/
├── src/
│   ├── app/
│   │   ├── router/
│   │   ├── providers/
│   │   └── layouts/
│   ├── components/
│   │   ├── common/
│   │   ├── forms/
│   │   ├── dashboard/
│   │   └── deployment/
│   ├── features/
│   │   ├── auth/
│   │   ├── projects/
│   │   ├── environments/
│   │   ├── builds/
│   │   ├── deployments/
│   │   ├── logs/
│   │   ├── monitoring/
│   │   ├── domains/
│   │   └── settings/
│   ├── services/
│   ├── hooks/
│   ├── types/
│   └── main.tsx
├── public/
└── package.json
```

### 19.1 Main screens

-   Registration and login.
-   Main dashboard.
-   Project list and project creation.
-   Project overview.
-   Source upload and Git connection.
-   Build configuration.
-   Deployment progress.
-   Deployment history.
-   Live logs.
-   Monitoring dashboard.
-   Environment variable management.
-   Domain settings.
-   Infrastructure settings.
-   Account settings.

### 19.2 Frontend requirements

-   Keep provider-specific UI details separate from common deployment
    views.
-   Show only operations supported by the selected provider.
-   Display asynchronous job progress and recover after refresh.
-   Provide useful empty, loading, success, and failure states.
-   Never expose secrets after they have been stored.
-   Treat backend status as authoritative.

------------------------------------------------------------------------

## 20. Technology choices and responsibilities

  Technology         Responsibility                         Introduction phase
  ------------------ -------------------------------------- ---------------------
  Python             Backend language                       Foundation
  FastAPI            REST API and WebSocket/SSE endpoints   Foundation
  React              Frontend                               Foundation
  TypeScript         Frontend type safety                   Foundation
  Tailwind CSS       Styling                                Foundation
  PostgreSQL         Persistent application state           Foundation
  SQLAlchemy         Database access                        Foundation
  Alembic            Database migrations                    Foundation
  Docker             Build and run containers               Docker phase
  Docker SDK         Programmatic Docker access             Docker phase
  Redis              Background job coordination            Orchestration phase
  Celery or RQ       Background workers                     Orchestration phase
  Traefik or Nginx   Reverse proxy                          Networking phase
  boto3              AWS SDK for Python                     AWS phase
  Amazon S3          Object storage                         AWS phase
  Amazon ECR         Image registry                         AWS phase
  EC2                Virtual machine runtime/hosting        AWS phase
  ECS                Managed container orchestration        Advanced AWS phase
  CloudWatch         AWS logs and metrics                   AWS phase
  Prometheus         Metrics collection                     Monitoring phase
  Grafana            Metrics dashboards                     Monitoring phase
  GitHub Actions     CI/CD                                  Release phase
  Pytest             Backend testing                        From foundation
  Vitest             Frontend unit testing                  Frontend phase
  Playwright         Browser end-to-end testing             Integration phase

Technology choices may be adjusted if implementation evidence
demonstrates a better fit. Do not introduce all technologies in the
initial setup.

------------------------------------------------------------------------

## 21. Deployment and environment configuration

### 21.1 Application environments

Support at least:

-   Development.
-   Test.
-   Production.

Keep environment-specific configuration outside source code.

### 21.2 Configuration categories

-   Database connection.
-   Redis connection.
-   JWT and token settings.
-   Storage provider.
-   Registry provider.
-   Runtime provider.
-   Routing provider.
-   AWS region and resource identifiers.
-   Log retention.
-   Upload limits.
-   Build timeouts.
-   Worker concurrency.
-   Allowed application domains.

### 21.3 Configuration rules

-   Validate configuration at startup.
-   Fail fast when required configuration is missing.
-   Do not commit `.env` files containing secrets.
-   Provide a safe `.env.example`.
-   Use separate credentials for development and production.
-   Prefer IAM roles over static AWS credentials.
-   Keep infrastructure resource identifiers separate from application
    business logic.

------------------------------------------------------------------------

## 22. Security threat model

The platform executes code and manages infrastructure, so the main
security risks include:

  -----------------------------------------------------------------------
  Threat                              Mitigation
  ----------------------------------- -----------------------------------
  Malicious uploaded archive          Validate archive paths, size, file
                                      count, and extraction behavior

  Malicious Dockerfile                Isolated build workers, limits,
                                      restricted credentials and network

  Container escape                    Avoid privileged mode, restrict
                                      capabilities, use stronger
                                      sandboxing for untrusted workloads

  Docker socket compromise            Never expose socket to user
                                      containers or users

  Cross-user data access              Backend ownership checks and
                                      database constraints

  Secret leakage                      Encryption, redaction, restricted
                                      access

  SSRF                                Restrict outbound requests and
                                      validate URL destinations

  Internal network access             Network segmentation and egress
                                      restrictions

  Resource exhaustion                 CPU, memory, disk, time, upload and
                                      concurrency limits

  Credential compromise               IAM roles, temporary credentials,
                                      rotation

  Webhook spoofing                    Signature verification and event
                                      deduplication

  Replay or duplicate deployment      Idempotency keys and job
                                      deduplication

  Unauthorized domain routing         Domain ownership verification and
                                      safe routing configuration
  -----------------------------------------------------------------------

Security must be designed into the relevant phases. Phase 13 is a
hardening and validation milestone, not the first time security is
considered.

------------------------------------------------------------------------

## 23. Testing strategy

### 23.1 Unit tests

Test: - Domain state transitions. - Authorization rules. - Project and
deployment services. - Configuration validation. - Provider selection. -
Retry and idempotency logic.

### 23.2 Provider contract tests

Every provider implementation must satisfy the behavior defined by its
interface.

For example: - Deploy returns a valid provider resource reference. -
Status retrieval maps to common deployment states. - Stop and delete
operations are safe to retry. - Provider errors map to documented
platform exceptions. - Unsupported capabilities are reported explicitly.

### 23.3 Integration tests

Test real interactions with: - PostgreSQL. - Redis. - Docker Engine. -
Local storage. - Reverse proxy. - AWS test resources when available.

### 23.4 End-to-end tests

Validate the complete user journey:

1.  Register and authenticate.
2.  Create a project.
3.  Upload a sample application.
4.  Build an image.
5.  Deploy it.
6.  Access the generated URL.
7.  View deployment logs.
8.  Check application health.
9.  Deploy a new version.
10. Roll back.
11. Stop and delete the application.

Repeat the applicable journey against local and AWS providers.

### 23.5 Failure tests

-   Worker process exits during a build.
-   Worker exits during deployment.
-   Docker daemon becomes unavailable.
-   Registry push fails.
-   Health check times out.
-   Application crashes after startup.
-   Duplicate job is delivered.
-   User cancels an in-progress deployment.
-   Database connection is temporarily lost.
-   Provider API returns throttling or transient errors.

------------------------------------------------------------------------

## 24. CI/CD architecture

GitHub Actions should validate the CloudDeploy codebase.

Suggested pipeline:

``` mermaid
flowchart TD
    Push[Push / Pull Request]
    Lint[Lint and Type Checks]
    Unit[Unit Tests]
    Build[Build Frontend and Backend Images]
    Integration[Integration Tests]
    Scan[Dependency and Image Scanning]
    Approve[Release Approval]
    Deploy[Deploy CloudDeploy]

    Push --> Lint
    Lint --> Unit
    Unit --> Build
    Build --> Integration
    Integration --> Scan
    Scan --> Approve
    Approve --> Deploy
```

Application deployments triggered by GitHub webhooks are a separate
workflow from the CI/CD pipeline that releases CloudDeploy itself.

------------------------------------------------------------------------

## 25. Phased implementation mapping

The architecture is intentionally implemented incrementally.

  -----------------------------------------------------------------------
  Phase                   Scope                   Architecture delivered
  ----------------------- ----------------------- -----------------------
  0                       Foundation              Repository,
                                                  configuration, initial
                                                  schema, architecture
                                                  decisions

  1                       Authentication          Auth module, users,
                                                  tokens, authorization

  2                       Projects                Project and environment
                                                  modules

  3                       Docker                  Local runtime adapter

  4                       Build engine            Source handling and
                                                  image build workflow

  5                       Orchestration           Redis queue, workers,
                                                  deployment state
                                                  machine

  6                       Networking              Reverse proxy and
                                                  routing adapter

  7                       Versioning              Deployment versions and
                                                  rollback workflow

  8                       Logs                    Event persistence and
                                                  live log streaming

  9                       Monitoring              Health checks and
                                                  metrics

  10                      AWS                     S3, ECR, EC2 and ECS
                                                  adapters

  11                      GitHub                  Repository integration
                                                  and webhooks

  12                      Advanced deployments    Scaling and release
                                                  strategies

  13                      Security                Isolation, secrets,
                                                  quotas, recovery,
                                                  auditing

  14                      Frontend                Complete product
                                                  dashboard

  15                      Release                 E2E validation, CI/CD,
                                                  documentation,
                                                  production deployment
  -----------------------------------------------------------------------

The frontend should be built incrementally alongside backend phases.
Phase 14 completes and polishes it; it does not mean postponing all
frontend work until the end.

------------------------------------------------------------------------

## 26. Key architecture decisions

These decisions should be recorded in Architecture Decision Records
(ADRs) as implementation progresses.

  -----------------------------------------------------------------------
  Decision                Initial choice          Reason
  ----------------------- ----------------------- -----------------------
  Overall architecture    Modular monolith        Clear boundaries
                                                  without premature
                                                  service complexity

  Backend framework       FastAPI                 Typed Python APIs and
                                                  OpenAPI support

  Database                PostgreSQL              Reliable relational
                                                  state and transactions

  Job coordination        Redis plus one worker   Asynchronous execution
                          framework               without custom queue
                                                  implementation

  Container runtime       Docker                  Direct fit for initial
                                                  deployment use case

  AWS runtime             EC2 Docker first, ECS   Incremental AWS
                          later                   complexity

  Routing                 Traefik or Nginx        Dynamic application
                                                  routing

  Storage                 Local filesystem then   Provider-specific
                          S3                      storage adapters

  Image registry          Local image store then  Reproducible image
                          ECR                     references

  Frontend                React and TypeScript    Maintainable
                                                  interactive dashboard

  Observability           Structured logs, then   Introduce based on
                          Prometheus/Grafana and  operational needs
                          CloudWatch              

  Deployment model        Control plane plus data Separates management
                          plane                   from workload execution
  -----------------------------------------------------------------------

### ADRs to create

-   ADR-001: Modular monolith versus microservices.
-   ADR-002: Control-plane and data-plane separation.
-   ADR-003: Provider interface boundaries.
-   ADR-004: PostgreSQL as the source of truth.
-   ADR-005: Background job framework selection.
-   ADR-006: Local Docker runtime design.
-   ADR-007: Image identity and immutable deployment versions.
-   ADR-008: Reverse proxy and domain routing.
-   ADR-009: AWS EC2 versus ECS runtime responsibilities.
-   ADR-010: Build isolation and untrusted workload security.

------------------------------------------------------------------------

## 27. Operational limits and cost controls

CloudDeploy must not assume AWS resources are free.

For development and demonstrations:

-   Prefer local Docker for most development.
-   Create AWS resources only for the phase being tested.
-   Use explicit AWS region and account configuration.
-   Apply resource tags to CloudDeploy-managed resources.
-   Set S3 lifecycle and ECR image retention policies.
-   Set CloudWatch log retention.
-   Configure build, storage, and runtime quotas.
-   Avoid always-on resources that are not required.
-   Avoid introducing NAT gateways and load balancers until the
    architecture requires them.
-   Provide a documented teardown procedure.
-   Never automatically provision expensive resources without an
    explicit user action and cost warning.

Free Tier and promotional eligibility depend on the AWS account,
service, region, and current AWS terms. No architecture can guarantee
that the complete advanced system will operate at zero cost.

------------------------------------------------------------------------

## 28. Definition of a complete system

CloudDeploy can be considered functionally complete when all of the
following are demonstrated:

### User and project management

-   Users can register, authenticate, and manage their accounts.
-   Users can create and manage multiple projects.
-   Project and deployment access is isolated by authorization.

### Build and deployment

-   Users can upload a Docker-compatible application.
-   CloudDeploy validates and builds the source.
-   Images are tagged and stored.
-   Deployments execute asynchronously.
-   Users can access deployed applications through generated URLs.

### Operations

-   Users can view deployment progress and logs.
-   Users can monitor application health.
-   Users can restart and stop deployments.
-   Users can view deployment history.
-   Users can roll back to a previous immutable image.

### Infrastructure

-   Local Docker deployment works.
-   AWS-backed deployment works.
-   Provider-specific behavior is isolated behind tested interfaces.
-   The control plane can manage a runtime independently of where the
    control plane itself runs.

### Reliability and security

-   Failed jobs are handled and reconciled.
-   Duplicate operations are controlled.
-   User workloads have resource and security restrictions.
-   Secrets are protected.
-   Audit records exist for important operations.

### Product and release

-   The dashboard supports the complete workflow.
-   Automated tests cover critical paths.
-   CI/CD validates changes.
-   Local and AWS installation guides exist.
-   Infrastructure teardown and operational procedures are documented.

------------------------------------------------------------------------

## 29. Final architecture summary

CloudDeploy is a provider-extensible container deployment platform built
around a modular monolith control plane, asynchronous workers,
PostgreSQL-backed state, and independent infrastructure adapters.

Its core workflow is:

``` text
Developer
    |
    v
React Dashboard
    |
    v
FastAPI Control Plane
    |
    +------ Authentication and Authorization
    |
    +------ Project and Environment Management
    |
    +------ Build and Deployment Requests
    |
    v
PostgreSQL + Background Job Queue
    |
    v
Deployment Workers
    |
    v
Provider Abstraction Layer
    |
    +--------------------------+
    |                          |
    v                          v
Local Infrastructure       AWS Infrastructure
    |                          |
    +-- Docker                 +-- S3
    +-- Local Storage          +-- ECR
    +-- Local Routing          +-- EC2 / ECS
    +-- Local Logs             +-- CloudWatch
    |                          |
    +-------------+------------+
                  |
                  v
        Deployed Applications
                  |
                  v
       Logs, Health and Metrics
                  |
                  v
           React Dashboard
```

**Architectural objective:** One deployment management platform, one
consistent product experience, and multiple interchangeable
infrastructure implementations.

The system should be built in phases, with each phase leaving behind a
tested and usable capability. Local Docker deployment is the first
complete runtime; AWS is added through the same provider contracts;
advanced orchestration, scaling, GitHub automation, and stronger
isolation follow only after the core deployment lifecycle is reliable.
