# CloudDeploy --- Product Specification

**Document:** Product Requirements & Specification (PRD)\
**Version:** 1.0\
**Status:** Baseline scope\
**Product:** Self-service container application deployment platform\
**Operating modes:** Standalone / self-hosted and AWS-backed

------------------------------------------------------------------------

## 1. Product overview

CloudDeploy lets developers upload source code or connect a GitHub
repository, build a Docker image, deploy an HTTP application, receive a
public URL, inspect logs and health, manage versions, and roll back
through a web dashboard.

The product supports two workload runtime modes:

1.  **Standalone:** Docker Engine on one supported Linux host, with
    local PostgreSQL, local storage, and a reverse proxy.
2.  **AWS-backed:** S3 for source/artifacts, ECR for images, and an EC2
    Docker host as the required initial AWS runtime. ECS is an optional
    advanced runtime.

The control plane and workload runtime are separate choices. The control
plane may run locally or on AWS and may manage a suitably configured
remote runtime.

**Product positioning:** CloudDeploy is a bounded, small-scale
deployment platform and engineering portfolio project. It is not
intended to become a commercial-scale competitor to Render, Heroku, or a
full enterprise PaaS.

## 2. Product vision and goals

Build one coherent platform that automates the common path from
application source to a running, reachable container.

The completed product must allow a user to:

-   Register and authenticate.
-   Create and manage projects.
-   Upload a ZIP containing a Dockerfile and source.
-   Configure an application port, health endpoint, and environment
    variables.
-   Select local Docker or configured AWS infrastructure.
-   Build and deploy asynchronously.
-   Access the application through a generated URL.
-   View deployment progress, build logs, runtime logs, and basic
    health.
-   Deploy new versions, restart, stop, delete, and roll back.
-   Connect a GitHub repository and trigger deployments on pushes to a
    configured branch.

## 3. Target users and supported applications

### Primary user

An individual developer who wants to publish a Docker-compatible web
application without manually operating Docker commands.

### Secondary user

A small development team requiring basic project access sharing. Basic
project membership is optional and must not delay core completion.

### Supported application type

HTTP-based web applications packaged as Docker images and listening on
one configured container port. Examples include Node.js/Express,
Python/FastAPI/Flask, Go HTTP services, and frontend applications served
through a web server.

The application must provide, or be configured with, an HTTP health
endpoint for meaningful health monitoring.

## 4. Explicit maximum scope

The following limits are binding. Do not expand them automatically.

  -----------------------------------------------------------------------
  Area                                Maximum intended scope
  ----------------------------------- -----------------------------------
  Control plane                       One CloudDeploy installation per
                                      environment

  Tenancy                             Multiple users with strict
                                      user/project ownership

  Teams                               Basic project membership only;
                                      optional

  Local runtime                       One Docker host per standalone
                                      installation

  AWS                                 One AWS account and one configured
                                      region per installation

  Required AWS runtime                EC2 host running Docker

  Advanced AWS runtime                One documented ECS cluster/service
                                      pattern; optional

  Application type                    HTTP web applications in containers

  Source                              ZIP upload and GitHub repositories
                                      only

  Build                               One Docker image per deployment,
                                      Dockerfile-based

  Application port                    One configured exposed port

  Health                              One configurable HTTP health-check
                                      path

  Environments                        Development, staging, production
                                      labels

  Active release                      One active deployment per
                                      project/environment in baseline

  Replicas                            Manual count only where supported;
                                      optional enhancement

  Domains                             Generated subdomains under a
                                      configured domain; custom domains
                                      optional

  Monitoring                          Basic health and supported
                                      CPU/memory/restart metrics

  Log retention                       Default 7 days; configurable

  Image retention                     Active image plus up to 5 recent
                                      images per project by default

  Upload size                         Default 100 MB, configurable

  Build timeout                       Default 10 minutes, configurable

  API                                 REST API under `/api/v1`; WebSocket
                                      or SSE for live updates

  Frontend                            One responsive web dashboard

  Release                             GitHub Actions CI; manual
                                      CloudDeploy release
  -----------------------------------------------------------------------

These are project defaults and demonstration limits, not production
capacity guarantees.

### 4.1 Standalone deployment boundary

Required: - Linux host with Docker Engine. - One Docker host. -
PostgreSQL. - Local filesystem storage. - One reverse proxy (choose
Traefik or Nginx). - Redis and one worker framework for asynchronous
jobs. - CloudDeploy API, worker, and React frontend.

No multi-host scheduling or cluster management is required.

### 4.2 AWS deployment boundary

Required baseline: - One AWS account and region. - S3 for uploaded
source archives and selected artifacts. - ECR for application images. -
EC2 Docker host for application runtime. - IAM roles and least-privilege
permissions. - CloudWatch logs/status integration where practical.

The CloudDeploy control plane may be hosted locally for testing or on
EC2 for the AWS demonstration. PostgreSQL may remain self-hosted. RDS is
not mandatory.

ECS is a separate optional runtime adapter. If implemented, support one
documented cluster/service/task-definition pattern,
deploy/status/update/rollback, and one configured region/network
arrangement. Do not implement every ECS feature.

### 4.3 Build boundary

Mandatory: - Dockerfile-based builds. - ZIP or selected Git commit as
build context. - One application image per deployment. - Unique image
tags and immutable digest/reference where available. - Build logs and
result metadata. - Bounded build duration and resource use. - Cleanup of
temporary workspaces.

Not required: - Automatic framework detection. - Buildpacks, Nixpacks. -
Multi-service Docker Compose builds. - Monorepo build graph detection. -
Multiple images per project. - Multi-architecture or GPU builds. -
Windows containers. - Build farm or distributed build cluster. - Private
base-image credential management in the initial release.

### 4.4 Deployment boundary

-   One containerized HTTP application per deployment.
-   One configured application port.
-   Environment variables and CPU/memory limits.
-   Start, stop, restart, delete, and rollback.
-   Asynchronous execution.
-   Health validation before routing activation where supported.
-   No automatic horizontal autoscaling.
-   No scheduled scaling.
-   No multi-region deployment.
-   No arbitrary infrastructure-as-code execution.

## 5. Functional scope

Priority labels: **MUST** = mandatory for final acceptance; **OPTIONAL**
= only after all MUST requirements pass.

### 5.1 Authentication --- MUST

-   Registration, login, logout.
-   Secure password hashing.
-   Short-lived access tokens and refresh-token rotation/revocation.
-   Current-user profile and password change.
-   Protected API routes.
-   Resource-level authorization.
-   Basic login throttling.

Not included: social login, SAML/enterprise SSO, passkeys, mandatory
MFA, complex organization hierarchy, billing accounts.

### 5.2 Project management --- MUST

-   Create, list, view, update, rename, and delete projects.
-   Project name, description, slug, runtime settings.
-   Project ownership checks on every operation.
-   Associate builds, environments, and deployments with projects.
-   Select infrastructure runtime for each deployment.

### 5.3 Environments and variables --- MUST, bounded

-   Development, staging, production environment labels.
-   Create/update/delete environment variables.
-   Encrypt values at rest.
-   Mask values in API responses and logs.
-   Apply variables to the runtime during deployment.

Not included: a full secret vault, dynamic secret-provider integrations,
complex approvals, secret history UI, automatic rotation across
workloads.

### 5.4 Source upload --- MUST

-   ZIP upload.
-   Enforce file-size and request limits.
-   Validate archive contents and paths before extraction.
-   Reject path traversal and unsafe extraction behavior.
-   Store through local or S3 storage adapter.
-   Associate source reference with a build.

Not included: desktop sync client, arbitrary folder sync, VM image
upload, GitLab/Bitbucket support.

### 5.5 Build engine --- MUST

-   Locate and validate Dockerfile.
-   Build image from source.
-   Capture bounded build logs.
-   Record build duration, result, image ID/digest, and registry
    reference.
-   Handle errors and timeouts.
-   Clean temporary files.
-   Keep build metadata.

Optional: build cache, cancellation, non-secret build arguments.

### 5.6 Deployment orchestration --- MUST

-   Create deployment request and version.
-   Queue long-running jobs.
-   Execute through background workers.
-   Persist state transitions.
-   Display progress.
-   Handle failures and bounded retries.
-   Support cancellation where safe.
-   Prevent duplicate operations through idempotency.
-   Reconcile stale jobs after worker failure.
-   Store provider-specific resource references.

Required common states:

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
ROLLING_BACK
DELETING
DELETED
```

A provider may skip states it does not use. State transitions must be
validated centrally.

### 5.7 Runtime management --- MUST

Local Docker: - Create/start, inspect, stop/restart, retrieve logs, read
supported resource usage, remove containers. - Apply environment
variables, port mapping, networks, and resource limits.

AWS EC2 Docker: - Pull images from ECR. - Start, inspect, stop/restart,
and remove application containers through a controlled runtime
adapter. - Return AWS/provider resource metadata.

ECS: - OPTIONAL advanced runtime. - One documented ECS
service/task-definition pattern. - Deploy/update, read status, and roll
back to a previous task definition. - No general-purpose ECS management
console.

### 5.8 Networking and URLs --- MUST

-   Local reverse proxy.
-   Generated hostname under a configured domain.
-   Route to the active application target.
-   Remove stale routes on deletion.
-   Health validation before route activation where possible.
-   HTTPS when public DNS and certificate prerequisites are configured.
-   Do not expose arbitrary container ports publicly.

Optional: custom domain verification; AWS load-balancer routing for ECS.

Not included: domain registrar, DNS hosting product, global CDN, WAF
product, advanced multi-region traffic management.

### 5.9 Version history and rollback --- MUST

-   Sequential deployment version per project/environment.
-   Deployment history with status, image reference, provider, and
    timestamps.
-   Preserve immutable image digest/reference.
-   Roll back to a previous successful image.
-   Verify health before marking rollback successful.
-   Protect active and retained rollback images from cleanup.

Rollback redeploys a previously built image. It does not reverse
database migrations, external data changes, or application-side side
effects. This limitation must be documented.

### 5.10 Logs and events --- MUST

-   Build logs, lifecycle events, runtime stdout/stderr.
-   Timestamps and deployment association.
-   Filtering and pagination/bounded streaming.
-   Bounded log export.
-   Live updates through WebSocket or SSE.
-   Persisted events so users can reconnect and retrieve missed updates.

Not included: enterprise log analytics, query language, SIEM
integrations, long-term immutable archive, distributed tracing product.

### 5.11 Health and monitoring --- MUST, basic

-   Runtime/container state.
-   HTTP health endpoint checks.
-   Last health-check time/result.
-   Uptime approximation and restart count where available.
-   CPU and memory samples where supported.
-   Basic dashboard status and unhealthy/failed indicators.

Optional: Prometheus/Grafana, CloudWatch metrics dashboards, email
notifications.

Not included: full APM, anomaly detection, predictive autoscaling, SLA
reporting, custom metrics platform.

### 5.12 GitHub integration --- MUST, bounded

-   Connect GitHub account.
-   Select an authorized repository and branch.
-   Securely store authorization metadata/tokens.
-   Configure webhook.
-   Verify webhook signature.
-   Deduplicate webhook delivery.
-   Trigger deployment on push to configured branch.
-   Record commit SHA and metadata.
-   Allow manual deployment from a selected commit/branch.

Not included: GitLab, Bitbucket, pull-request preview environments,
merge automation, GitHub Actions replacement, organization-wide GitHub
administration.

### 5.13 Security and reliability --- MUST

-   Server-side authorization.
-   Encrypted environment variables and secret redaction.
-   Upload/request limits.
-   Build timeouts and resource limits.
-   No privileged user containers by default.
-   No host Docker socket mounted into user containers.
-   No default host filesystem mounts for user applications.
-   Restrict public ports and internal service access.
-   Bounded retries and idempotency.
-   Worker crash recovery/reconciliation.
-   Audit important security-sensitive actions.
-   Resource cleanup and teardown procedures.

**Critical security limitation:** A normal Docker container is not a
complete security boundary for hostile code. Before accepting arbitrary
public workloads, builds and applications require stronger isolation
(for example, dedicated worker hosts, rootless execution, gVisor, or
microVM-backed sandboxing) and network egress controls. Do not claim
production-grade hostile-code isolation unless it is implemented and
tested.

### 5.14 Dashboard --- MUST

Screens: - Registration/login. - Dashboard overview. - Project list and
project settings. - Source upload/GitHub connection. - Build/deployment
progress. - Deployment history. - Logs. - Health/resource summary. -
Environment variables. - Domains. - Runtime/provider selection. -
Account settings.

Provide loading, empty, success, and failure states. Hide or disable
operations unsupported by the selected provider.

## 6. Explicit exclusions --- DO NOT IMPLEMENT

These are outside the approved scope. Do not add them merely to increase
technology count.

### Infrastructure and orchestration

-   Kubernetes, Helm, operators.
-   Service mesh (Istio/Linkerd).
-   Nomad or Swarm cluster management.
-   Multi-host Docker scheduling.
-   Custom container runtime or hypervisor.
-   Azure, GCP, Oracle Cloud, or multi-cloud support.
-   Multi-region deployment/failover.
-   Full automatic VPC/network provisioning.
-   Terraform/Pulumi platform or arbitrary user IaC execution.
-   Automatic provisioning of every AWS dependency.
-   Managed database provisioning as a core requirement.

### Commercial and enterprise product features

-   Billing, subscriptions, payments, usage invoicing.
-   Marketplace or add-on ecosystem.
-   Enterprise SSO/SAML.
-   Complex organization hierarchy.
-   White-labeling.
-   Mobile or desktop application.
-   Customer support ticketing.
-   Public status-page product.
-   AI deployment assistant, code generation, or AI infrastructure
    recommendations.

### Build and runtime features

-   Buildpacks/Nixpacks and automatic framework detection.
-   Multi-service Docker Compose orchestration.
-   User-managed databases or managed Redis/PostgreSQL.
-   Cron/scheduled application jobs.
-   GPU workloads, Windows containers, serverless functions.
-   Arbitrary VM deployment.
-   Multi-architecture builds.
-   Advanced Git submodule/LFS support.
-   Automatic database migration rollback.

### Advanced operations

-   Automatic horizontal/predictive autoscaling.
-   Global traffic management.
-   Advanced canary analysis.
-   Required full blue-green orchestration across all providers.
-   Automatic rollback based on complex metric thresholds.
-   Enterprise disaster recovery.
-   Full APM, distributed tracing, SIEM, compliance certification.

### Integrations

-   GitLab, Bitbucket, Azure Repos.
-   Slack, Teams, Discord, PagerDuty.
-   Datadog, New Relic, and other commercial observability services.
-   Arbitrary registries, storage systems, or cloud-provider plugins.

Any exclusion can be reconsidered only after mandatory acceptance
criteria pass and the project owner explicitly approves a scope change.

## 7. User journeys

### 7.1 First deployment

1.  Register and log in.
2.  Create a project.
3.  Upload ZIP with Dockerfile and source.
4.  Configure port, health path, and environment variables.
5.  Select Local Docker or configured AWS runtime.
6.  Request deployment.
7.  API creates records and queues job.
8.  Worker validates source and builds image.
9.  Worker pushes to ECR if required.
10. Worker starts application.
11. Health check passes.
12. Routing is activated.
13. Dashboard displays URL and status.
14. User opens application URL.

### 7.2 New version

1.  Upload new source or push to configured GitHub branch.
2.  Create build and deployment.
3.  Build and store new image.
4.  Start new runtime target.
5.  Run health check.
6.  Switch traffic where supported.
7.  Retain previous image within retention limit.
8.  Show new active version.

### 7.3 Rollback

1.  Select a previous successful deployment.
2.  Verify its image remains available.
3.  Queue rollback job.
4.  Deploy the retained image.
5.  Run health check.
6.  Switch routing when healthy.
7.  Mark version active and record rollback event.

### 7.4 GitHub deployment

1.  Connect GitHub and select repository/branch.
2.  Configure webhook.
3.  Receive push event.
4.  Verify signature and deduplicate delivery.
5.  Record commit and queue deployment.
6.  Reuse the standard build/deploy pipeline.
7.  Display result and commit reference.

## 8. Non-functional requirements

### Security

-   HTTPS in deployed environments.
-   Secure password hashing.
-   Encrypted secrets and redacted logs.
-   Authorization on every resource operation.
-   No privileged user containers by default.
-   Least-privilege AWS IAM.
-   Verified webhooks.
-   Bounded workload resources.

### Reliability

-   Persist job and deployment transitions.
-   Bounded retries with backoff.
-   Idempotent operations.
-   Reconcile stale jobs.
-   Do not remove a healthy deployment before replacement health
    validation where supported.
-   API requests must not wait for builds/deployments to finish.

### Performance targets

These are demonstration targets under light test load, not service-level
guarantees.

  -----------------------------------------------------------------------
  Operation                           Target
  ----------------------------------- -----------------------------------
  Ordinary API read                   p95 under 500 ms

  Project list (up to 100 projects)   p95 under 750 ms

  Deployment request acceptance       Under 2 seconds

  Dashboard status refresh            Within 5 seconds by polling or
                                      near-real-time by events

  Health-check interval               Default 30 seconds

  Build timeout                       Default 10 minutes

  Upload limit                        Default 100 MB
  -----------------------------------------------------------------------

Record test hardware, workload, and measurements. Do not claim these
targets under arbitrary conditions.

### Maintainability

-   Typed request/response schemas.
-   Provider SDKs isolated from domain logic.
-   Database migrations.
-   Unit, integration, provider contract, and E2E tests.
-   Structured logs and documented configuration.

No formal uptime SLA is required.

## 9. Data retention defaults

  -----------------------------------------------------------------------
  Data                                Default policy
  ----------------------------------- -----------------------------------
  User/project metadata               Until user/project deletion,
                                      subject to cleanup

  Deployment metadata/events          Retain with project

  Build logs                          7 days

  Runtime logs                        7 days

  Temporary build workspace           Delete after completion/failure

  Source archives                     Retain only while required by
                                      rebuild policy; allow deletion

  Container images                    Active image plus up to 5 recent
                                      versions per project

  Metrics samples                     7 days

  Audit logs                          90 days
  -----------------------------------------------------------------------

Retention must be configurable within reasonable bounds. Cleanup must be
idempotent and must not delete active resources or images needed for
retained rollback.

## 10. API scope

All APIs are versioned under `/api/v1`.

``` http
POST   /api/v1/auth/register
POST   /api/v1/auth/login
POST   /api/v1/auth/refresh
POST   /api/v1/auth/logout
GET    /api/v1/users/me

POST   /api/v1/projects
GET    /api/v1/projects
GET    /api/v1/projects/{project_id}
PATCH  /api/v1/projects/{project_id}
DELETE /api/v1/projects/{project_id}

POST   /api/v1/projects/{project_id}/builds
GET    /api/v1/projects/{project_id}/builds
GET    /api/v1/builds/{build_id}

POST   /api/v1/projects/{project_id}/deployments
GET    /api/v1/projects/{project_id}/deployments
GET    /api/v1/deployments/{deployment_id}
POST   /api/v1/deployments/{deployment_id}/cancel
POST   /api/v1/deployments/{deployment_id}/restart
POST   /api/v1/deployments/{deployment_id}/stop
POST   /api/v1/deployments/{deployment_id}/rollback
DELETE /api/v1/deployments/{deployment_id}

GET    /api/v1/deployments/{deployment_id}/logs
GET    /api/v1/deployments/{deployment_id}/events
GET    /api/v1/deployments/{deployment_id}/health
GET    /api/v1/deployments/{deployment_id}/metrics
```

Additional bounded endpoints may be added for environments, variables,
domains, and GitHub connection. Use pagination, consistent errors,
authorization, request IDs, and idempotency keys where appropriate.
Real-time channel example: `/ws/deployments/{deployment_id}`.

Secret values must not be returned in normal list/detail APIs after
creation.

## 11. Testing and acceptance

### Unit tests

-   Authentication and authorization rules.
-   Project services.
-   Deployment state transitions.
-   Provider selection/capability validation.
-   Retry and idempotency behavior.

### Integration tests

-   PostgreSQL.
-   Redis/worker framework.
-   Docker Engine.
-   Local storage and reverse proxy.
-   AWS test resources when available.

### Provider contract tests

Every runtime/storage/registry adapter must satisfy its documented
interface. Test status mapping, safe retries, error mapping, resource
references, and unsupported capabilities.

### End-to-end test

1.  Register/login.
2.  Create project.
3.  Upload sample HTTP application.
4.  Build image.
5.  Deploy.
6.  Open generated URL.
7.  View logs.
8.  Check health.
9.  Deploy second version.
10. Roll back.
11. Stop and delete.

Run the applicable journey against local and AWS runtimes.

### Failure tests

-   Worker exits during build/deploy.
-   Docker daemon unavailable.
-   Registry push fails.
-   Health check times out.
-   Application crashes after start.
-   Duplicate job/webhook delivery.
-   User cancels deployment.
-   Provider throttles or returns transient errors.
-   Cleanup runs more than once.

## 12. Final acceptance criteria and stopping point

The project is finished at the boundary in this section. Further
features are not required.

### Mandatory local demonstration

-   Start CloudDeploy in standalone mode.
-   Register/login and create a project.
-   Upload and configure a Docker-compatible application.
-   Deploy it to local Docker.
-   Open its generated URL.
-   View build/runtime logs and health.
-   Deploy a second version.
-   Roll back to the first successful version.
-   Stop and delete the application.
-   Pass core unit, integration, and E2E tests.
-   Demonstrate worker failure recovery and cleanup.

### Mandatory AWS demonstration

-   Store source archive in S3.
-   Build and push image to ECR.
-   Deploy the same sample application to the configured EC2 Docker
    runtime.
-   Open its application URL.
-   Record AWS resource references.
-   Display status and available logs.
-   Roll back to a retained image.
-   Document IAM permissions, resource costs, and teardown.

ECS is optional, not a blocker for the required AWS demonstration.

### Mandatory GitHub demonstration

-   Connect a repository.
-   Configure a branch webhook.
-   Push a change.
-   Verify a new deployment is triggered and associated with the commit.

### Stop rule

Stop feature development when: - All MUST requirements pass. - Local and
AWS demonstrations pass. - Critical security/reliability tests pass. -
Installation, configuration, troubleshooting, and teardown documentation
is complete. - No critical defect remains in the main deployment
journey.

Do not delay completion to add Kubernetes, more cloud providers,
billing, autoscaling, AI, enterprise functionality, or other excluded
features.

## 13. Phase mapping

  -----------------------------------------------------------------------
  Phase                   Scope                   Exit condition
  ----------------------- ----------------------- -----------------------
  0 --- Foundation        Requirements,           Local development stack
                          repository,             starts
                          configuration, initial  
                          schema                  

  1 --- Authentication    Registration, login,    Protected user flows
                          refresh, authorization  pass

  2 --- Projects          Project CRUD and        User manages projects
                          ownership               

  3 --- Docker            Local runtime adapter   Container lifecycle
                                                  works

  4 --- Build engine      ZIP validation and      Image built from
                          Dockerfile builds       uploaded source

  5 --- Orchestration     Queue, workers,         Async deployment works
                          lifecycle, retries      

  6 --- Networking        Reverse proxy and       Application accessible
                          generated URL           by URL

  7 --- Versioning        History and rollback    Previous image restored

  8 --- Logs              Build/runtime logs and  User inspects activity
                          live updates            

  9 --- Monitoring        HTTP health and basic   Health visible in
                          metrics                 dashboard

  10 --- AWS              S3, ECR, EC2 Docker;    Same app deploys to AWS
                          ECS optional            

  11 --- GitHub           Repository and verified Push triggers
                          webhooks                deployment

  12 --- Advanced         Bounded                 Supported behavior
  deployment              replicas/optional       tested
                          strategy                

  13 --- Security         Isolation, secrets,     Security checklist
                          quotas, recovery, audit passes

  14 --- Frontend         Full dashboard and UX   Workflows accessible in
  completion                                      UI

  15 --- Release          CI, tests, docs,        Final acceptance passes
                          teardown                
  -----------------------------------------------------------------------

The frontend must be developed incrementally; Phase 14 completes and
integrates it rather than starting it.

## 14. Optional enhancements --- only after mandatory completion

Choose only enhancements that can be completed and tested without
destabilizing the required product:

1.  Basic project member invitations and Owner/Developer/Viewer roles.
2.  Custom domain verification.
3.  ECS runtime provider.
4.  Prometheus/Grafana dashboards.
5.  CloudWatch metric integration.
6.  Email deployment-failure notifications.
7.  Manual replica configuration where supported.
8.  Basic blue-green deployment for one runtime.
9.  Build cache.
10. Manual production deployment approval.

Optional work must never block or weaken the mandatory local and AWS
workflows.

## 15. Definition of done for an individual feature

A feature is complete only when: - Its behavior is documented. - Inputs
are validated. - Authorization is enforced. - Success and failure cases
are handled. - Persistent state is correct. - Logs do not leak
secrets. - Unit tests and relevant integration tests pass. - Frontend
loading/success/failure states exist where applicable. - Provider
behavior is tested where relevant. - Local usage documentation is
updated.

## 16. Final product definition

CloudDeploy is complete when it is a documented and tested self-service
platform for Docker-compatible HTTP applications with:

-   Secure user accounts and project ownership.
-   ZIP upload and GitHub source integration.
-   Dockerfile-based image builds.
-   Asynchronous deployment orchestration.
-   Local Docker and AWS EC2 runtime support.
-   S3 and ECR integration in the AWS path.
-   Generated application URLs.
-   Deployment history and image-based rollback.
-   Build/runtime logs and live progress.
-   Basic health and resource monitoring.
-   Bounded security, reliability, retention, and cleanup controls.
-   Automated tests, installation guide, AWS guide, and teardown
    procedure.

**Hard scope boundary:** CloudDeploy is a small-scale, single-region
containerized web application deployment platform with local Docker and
AWS support. It is not a Kubernetes platform, multi-cloud orchestrator,
enterprise PaaS, billing product, or general-purpose infrastructure
automation system.

The project must stop when the acceptance criteria in Section 12 pass.
Any expansion beyond this specification requires an explicit scope
revision.
