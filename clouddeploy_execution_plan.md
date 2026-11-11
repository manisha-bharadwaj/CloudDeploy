# CloudDeploy --- Execution Plan

**Document type:** Phase-wise implementation and execution plan\
**Project:** CloudDeploy\
**Version:** 1.0\
**Status:** Execution baseline\
**Major steps:** 14 (maximum permitted)\
**Execution strategy:** Local-first, AWS Free Plan / applicable Free
Tier only\
**Primary stack:** React, TypeScript, FastAPI, Python, PostgreSQL,
Docker\
**AWS scope:** EC2, S3, ECR, IAM; no paid infrastructure

------------------------------------------------------------------------

## 1. Purpose

This document is the implementation checklist for CloudDeploy. It
converts the approved Architecture and Product Specification into small,
ordered engineering tasks.

Follow the steps in order. Each step has: - A concrete objective. -
Small implementation tasks. - Required tests. - Deliverables. - A strict
exit gate. - Explicit exclusions.

Do not start the next step until the current exit gate passes. Keep the
project within the limits in this document and the Product
Specification.

## 2. Non-negotiable project rules

1.  Build and validate the complete core platform locally before using
    AWS.
2.  The platform must work without an AWS account.
3.  AWS is an optional infrastructure provider, not a dependency of the
    core application.
4.  Use only AWS services and usage that are explicitly available under
    the account's Free account plan or applicable Free Tier allowance.
5.  **Do not upgrade the AWS account to a Paid plan for this project.**
6.  Do not assume that a service is free because it is commonly
    described as Free Tier eligible. Check the current account's Free
    Tier / Free Plan console and service-specific offer before
    provisioning.
7.  If a required AWS service or usage is not available at zero charge
    under the account's current plan, skip that AWS capability and keep
    the local implementation. Do not substitute a paid service.
8.  Do not create resources automatically without an explicit deployment
    action.
9.  Do not create resources that are not needed for the current task.
10. Every AWS resource must have a documented purpose, tags where
    supported, and a teardown procedure.
11. Do not use Kubernetes, microservices, Kafka, Terraform, paid SaaS,
    or any technology excluded by the Product Specification.
12. Keep the system a modular monolith with separate API and worker
    processes.

### 2.1 AWS Free Tier eligibility warning

AWS changed its Free Tier signup experience beginning July 15, 2025. New
customers can select a Free account plan with up to USD 200 in credits
(USD 100 at signup and up to USD 100 more through eligible activities).
The Free account plan is limited to selected services, ends after six
months or when credits are exhausted (whichever occurs first), and the
account closes unless upgraded. Legacy accounts created before July 15,
2025 may have different 12-month Free Tier allowances. Eligibility also
depends on the account's history and current terms.

This execution plan therefore does **not** assume one universal
EC2/S3/ECR allowance. Before AWS work: - Check whether the account is on
the Free account plan or a legacy Free Tier offer. - Check the account's
remaining credits and expiration. - Check whether EC2, S3, and ECR are
available for that plan and whether their proposed usage is covered. -
Check the selected EC2 instance type and storage type in the AWS
console. - Check public IPv4 allowance and usage. - Do not upgrade to a
Paid plan. - If any check fails, do not provision that resource.

Official references (re-check immediately before provisioning): - AWS
Free Tier: https://aws.amazon.com/free/ - AWS Free Tier FAQ:
https://aws.amazon.com/free/free-tier-faqs/ - Free account plan details:
https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html -
EC2 Free Tier guidance:
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/LaunchingAndUsingInstances.html -
S3 pricing and offers: https://aws.amazon.com/s3/pricing/ -
ECR/container offers: https://aws.amazon.com/free/containers/ - Public
IPv4 pricing/allowance:
https://docs.aws.amazon.com/vpc/latest/userguide/

**Important distinction:** AWS credits are not the same thing as a
permanent monthly free allowance. This plan uses the Free account plan
without upgrading where available. If the user has a legacy account,
only use the exact allowance visible in that account. Never treat
promotional credits as permission to create unlimited resources.

------------------------------------------------------------------------

## 3. Exact final scope

The final product must support:

### Local / standalone mode --- required

-   One Linux Docker host.
-   One CloudDeploy installation.
-   React dashboard.
-   FastAPI modular monolith.
-   PostgreSQL.
-   Redis plus one worker framework for asynchronous jobs.
-   Local filesystem source storage.
-   Dockerfile-based image builds.
-   Docker container lifecycle management.
-   One reverse proxy (choose Traefik or Nginx; use Traefik for this
    plan).
-   Generated application route on a domain controlled by the developer,
    or a documented local/test hostname.
-   Build/runtime logs.
-   HTTP health checks.
-   Deployment history and image-based rollback.
-   ZIP source upload.
-   GitHub push-triggered deployment as a later feature.

### AWS mode --- required only within zero-charge eligibility

-   One AWS account and one region.
-   One eligible EC2 instance at a time, only if the current account's
    Free Tier/Free Plan covers the instance hours and storage.
-   EC2 Docker host as the AWS runtime.
-   S3 for source archive storage, only within the account's eligible
    allowance/credits.
-   ECR for image storage, only if available under the current plan and
    within covered usage.
-   IAM roles/policies for least-privilege access.
-   Basic AWS deployment status and logs using the minimum available
    mechanisms.
-   Public application access only if the selected EC2 public IPv4 usage
    is covered by the account's applicable free allowance.
-   No second always-on instance.

### Strict scale and usage defaults

-   ZIP upload: maximum 100 MB.
-   Build timeout: 10 minutes.
-   One exposed application port per project deployment.
-   One HTTP health endpoint.
-   One active deployment per project/environment in the baseline.
-   One local Docker host.
-   One EC2 Docker host at a time.
-   One AWS region.
-   Default log retention: 7 days.
-   Default image retention: active image plus up to 5 recent images per
    project.
-   Keep only a small number of test projects and sample applications
    during AWS validation.
-   Do not run multiple simultaneous AWS builds.
-   Do not leave AWS test resources running when not actively testing.

### Explicitly not part of this execution

-   ECS implementation (optional future work; not required to finish
    this plan).
-   RDS.
-   Application Load Balancer / Network Load Balancer.
-   NAT Gateway.
-   Route 53 hosted zones or paid domain purchases.
-   Elastic IP.
-   CloudFront.
-   EFS.
-   ElastiCache.
-   AWS Secrets Manager (use encrypted app configuration locally; do not
    add paid dependencies).
-   Kubernetes, Helm, service mesh, Terraform, multi-cloud,
    multi-region.
-   Autoscaling, billing, AI, enterprise SSO, mobile app, multiple Git
    providers.
-   Any service not confirmed as covered by the account's zero-charge
    Free plan/allowance.

------------------------------------------------------------------------

## 4. Technology choices

Choose one implementation for each responsibility; do not keep switching
tools mid-project.

  -----------------------------------------------------------------------
  Responsibility          Technology              Reason
  ----------------------- ----------------------- -----------------------
  Frontend                React + TypeScript      Dashboard

  Styling                 Tailwind CSS            UI styling

  Backend                 FastAPI + Python        REST API and business
                                                  logic

  ORM                     SQLAlchemy              Database access

  Migrations              Alembic                 Schema changes

  Database                PostgreSQL              Persistent state

  Queue                   Redis                   Background job
                                                  coordination

  Worker                  Celery                  Asynchronous
                                                  build/deploy tasks

  Container runtime       Docker Engine           Build and run
                                                  applications

  Docker integration      Docker SDK for Python   Programmatic Docker
                                                  control

  Reverse proxy           Traefik                 Local host-based
                                                  application routing

  Local storage           Filesystem              ZIP archives and local
                                                  artifacts

  AWS object storage      S3                      Source archive storage,
                                                  only if free-covered

  AWS image registry      ECR                     Image storage, only if
                                                  free-covered

  AWS compute             Eligible EC2 Docker     Remote runtime, only if
                          host                    free-covered

  AWS SDK                 boto3                   AWS API integration

  Backend tests           Pytest                  Unit and integration
                                                  tests

  Frontend tests          Vitest                  UI logic tests

  Browser E2E             Playwright              User workflow tests

  CI                      GitHub Actions          Test and build
                                                  automation
  -----------------------------------------------------------------------

Do not add Prometheus, Grafana, ECS, RDS, Kafka, Kubernetes, or
additional infrastructure unless all mandatory scope is complete and a
documented requirement justifies it.

------------------------------------------------------------------------

# 5. The 14 execution steps

## Step 1 --- Freeze requirements and initialize the repository

**Objective:** Prepare a clean repository and make the architecture
implementable.

### Tasks

1.  Create a new Git repository named `clouddeploy`.
2.  Add `README.md`, `.gitignore`, and license file if desired.
3.  Add the approved architecture document.
4.  Add the approved product specification.
5.  Add this execution plan.
6.  Create folders:
    -   `frontend/`
    -   `backend/`
    -   `infrastructure/local/`
    -   `infrastructure/aws/`
    -   `docs/`
    -   `scripts/`
7.  Add a `docs/decisions/` folder for Architecture Decision Records.
8.  Write ADR-001: modular monolith, not microservices.
9.  Write ADR-002: control plane and workload runtime are separate.
10. Write ADR-003: provider adapters isolate local and AWS operations.
11. Define development branch and pull-request conventions.
12. Add a `.env.example` containing placeholders only.
13. Add a basic README with project purpose and local prerequisites.

### Tests / verification

-   Repository clones cleanly.
-   No credentials or real `.env` files are committed.
-   Folder structure matches the architecture.
-   Documentation is present and internally consistent.

### Deliverables

-   Initialized repository.
-   Documentation baseline.
-   ADR folder and initial decisions.
-   Development instructions.

### Exit gate

Do not proceed until the repository is clean, the approved documents are
committed, and no unresolved scope conflict remains.

### Do not do

-   Do not implement features yet.
-   Do not create AWS resources.
-   Do not add microservices or Kubernetes.
-   Do not install technologies that have no immediate task.

------------------------------------------------------------------------

## Step 2 --- Set up the local development environment and application skeleton

**Objective:** Run frontend, backend, PostgreSQL, and Redis locally.

### Tasks

1.  Initialize the frontend using React and TypeScript.
2.  Add Tailwind CSS.
3.  Initialize the backend Python project.
4.  Add FastAPI and a development server.
5.  Add SQLAlchemy and Alembic.
6.  Add PostgreSQL configuration.
7.  Add Redis configuration.
8.  Add Celery worker configuration, but do not implement deployment
    jobs yet.
9.  Create local Docker Compose services for PostgreSQL and Redis.
10. Create backend health endpoint `GET /health`.
11. Create frontend application shell and basic route.
12. Add configuration validation at backend startup.
13. Add structured application logging.
14. Add initial Pytest and Vitest configuration.
15. Document commands to start and stop local services.

### Tests / verification

-   Frontend starts locally.
-   Backend starts locally.
-   Backend connects to PostgreSQL.
-   Backend can ping Redis.
-   Health endpoint returns success.
-   Migrations can be applied.
-   No AWS credentials are needed.

### Deliverables

A working local development stack.

### Exit gate

A developer can clone the repository, follow the README, start the local
dependencies, and open the frontend and backend health endpoint.

### Do not do

-   Do not use RDS or ElastiCache.
-   Do not deploy anything to AWS.
-   Do not add Kubernetes or Docker Swarm.
-   Do not create production infrastructure.

------------------------------------------------------------------------

## Step 3 --- Implement authentication and authorization

**Objective:** Secure the application and establish user ownership.

### Tasks

1.  Create the `users` table.
2.  Create the refresh-token table.
3.  Add Alembic migrations.
4.  Implement registration endpoint.
5.  Implement password hashing using Argon2id or another suitable modern
    password hash.
6.  Implement login endpoint.
7.  Implement short-lived access tokens.
8.  Implement refresh tokens with rotation.
9.  Store refresh-token hashes, not plaintext tokens.
10. Implement logout and token revocation.
11. Implement `GET /users/me`.
12. Add authentication dependency for protected routes.
13. Add a reusable current-user authorization check.
14. Add basic login throttling.
15. Build registration and login pages.
16. Add frontend session handling.
17. Add tests for expired, invalid, revoked, and valid tokens.

### Tests / verification

-   User can register and log in.
-   Wrong passwords are rejected.
-   Refresh rotates tokens.
-   Logout invalidates refresh session.
-   Protected endpoints reject anonymous requests.
-   One user cannot access another user's profile or resources.

### Deliverables

Working authentication and protected API foundation.

### Exit gate

All authentication and authorization tests pass.

### Do not do

-   Do not add Google/GitHub social login.
-   Do not add SAML, enterprise SSO, or mandatory MFA.
-   Do not add billing or organization management.

------------------------------------------------------------------------

## Step 4 --- Implement project and environment management

**Objective:** Allow users to create projects and configure application
settings.

### Tasks

1.  Create `projects` table.
2.  Add project owner relationship.
3.  Create project settings model.
4.  Create environments table with development, staging, and production
    labels.
5.  Implement create-project API.
6.  Implement list-projects API.
7.  Implement get-project API.
8.  Implement update/rename-project API.
9.  Implement delete-project API with safe deletion rules.
10. Add project ownership checks to every route.
11. Add project slug uniqueness validation.
12. Add application port configuration.
13. Add health-check path configuration.
14. Add deployment runtime selection field.
15. Build project list page.
16. Build create/edit project form.
17. Add tests for ownership, validation, and deletion.

### Tests / verification

-   Users can manage multiple projects.
-   A user cannot view, edit, or delete another user's project.
-   Invalid ports and invalid project settings are rejected.
-   Project list pagination or bounded listing works.

### Deliverables

Project management backend and frontend.

### Exit gate

A logged-in user can create, view, edit, and delete their own projects.

### Do not do

-   Do not implement team invitations yet.
-   Do not add complex RBAC.
-   Do not add custom domains yet.
-   Do not create deployment records without the deployment phase.

------------------------------------------------------------------------

## Step 5 --- Implement local Docker runtime integration

**Objective:** Control Docker containers programmatically from the
backend.

### Tasks

1.  Confirm Docker Engine is installed on the development host.
2.  Add Docker SDK for Python.
3.  Create a `RuntimeProvider` contract.
4.  Define typed runtime deployment request/response models.
5.  Implement `LocalDockerProvider`.
6.  Add Docker connectivity check.
7.  Add Docker version inspection.
8.  Implement image inspection.
9.  Implement container creation.
10. Implement container start.
11. Implement container status inspection.
12. Implement container stop and restart.
13. Implement container logs retrieval.
14. Implement container removal.
15. Add CPU and memory limits to container configuration.
16. Add application network configuration.
17. Add provider-specific error mapping.
18. Add unit tests using mocks.
19. Add integration tests using a small known test image.
20. Ensure user containers never receive the platform Docker socket.

### Tests / verification

-   Backend can inspect Docker Engine.
-   A test container can be created, started, inspected, stopped,
    restarted, and removed.
-   Errors are handled if Docker is unavailable.
-   Resource limits are applied.
-   Docker management is not exposed to user applications.

### Deliverables

Tested local Docker runtime adapter.

### Exit gate

The complete container lifecycle works from Python code without
requiring users to run Docker CLI commands.

### Do not do

-   Do not implement multi-host Docker.
-   Do not add Kubernetes.
-   Do not run privileged user containers.
-   Do not mount host Docker socket into deployed application
    containers.
-   Do not implement ECS yet.

------------------------------------------------------------------------

## Step 6 --- Implement ZIP upload, source validation, and Docker build engine

**Objective:** Convert a user's source archive into a Docker image.

### Tasks

1.  Create source upload API.
2.  Enforce the 100 MB default upload limit.
3.  Store uploaded archives in local filesystem storage.
4.  Generate unique source identifiers.
5.  Validate ZIP structure.
6.  Reject path traversal entries.
7.  Reject unsafe extraction behavior and suspicious symlink entries.
8.  Extract into a unique temporary workspace.
9.  Locate Dockerfile.
10. Validate that the build context exists and is within the workspace.
11. Create a `StorageProvider` contract.
12. Implement `LocalStorageProvider`.
13. Create a `BuildProvider` or build service contract.
14. Implement Docker image build using Docker SDK.
15. Capture build output.
16. Enforce the 10-minute default build timeout.
17. Add bounded log output and cleanup.
18. Generate immutable build/image identifiers.
19. Create `builds` database table.
20. Persist build status, duration, image ID/digest, and error summary.
21. Build source upload page and build result view.
22. Test valid, invalid, oversized, and malicious archive cases.

### Tests / verification

-   A sample FastAPI or Node.js application builds successfully.
-   Missing Dockerfile is reported clearly.
-   Malicious ZIP paths are rejected.
-   Build timeout is enforced.
-   Temporary files are cleaned after success and failure.
-   Build logs do not expose configured secrets.

### Deliverables

A working local source-to-image pipeline.

### Exit gate

A user can upload a Docker-compatible ZIP and CloudDeploy builds a
tagged image while recording the result.

### Do not do

-   Do not add Buildpacks/Nixpacks.
-   Do not add automatic framework detection.
-   Do not build multiple images per project.
-   Do not implement a distributed build farm.
-   Do not execute untrusted builds with unrestricted access to host
    credentials, Docker socket, or internal networks. Use an isolated
    build boundary and document its limitations.

------------------------------------------------------------------------

## Step 7 --- Implement asynchronous deployment orchestration

**Objective:** Connect build and runtime operations into one deployment
workflow.

### Tasks

1.  Create deployment database table.
2.  Create deployment version field.
3.  Create deployment event table.
4.  Define the central deployment state enum.
5.  Implement allowed state transition validation.
6.  Configure Celery with Redis as the broker.
7.  Create worker process entry point.
8.  Create deployment job task.
9.  Make API create a deployment record and enqueue a job.
10. Return deployment ID immediately.
11. Worker retrieves source and requests image build.
12. Worker persists build result.
13. Worker starts container using runtime provider.
14. Worker performs initial container state inspection.
15. Worker records provider resource references.
16. Worker persists every state transition.
17. Add bounded retries with backoff for transient errors.
18. Add idempotency protection for duplicate requests.
19. Add cancellation where safe.
20. Add stale-job reconciliation.
21. Add deployment status API.
22. Add deployment history API.
23. Add dashboard deployment status view.
24. Test worker crash and retry scenarios.

### Tests / verification

-   Deployment API responds quickly with a deployment ID.
-   Worker builds and starts the application asynchronously.
-   Status transitions are persisted.
-   Duplicate requests do not create uncontrolled duplicate containers.
-   Worker restart does not silently lose deployment state.
-   Failed build does not remove a previously healthy deployment.

### Deliverables

End-to-end local asynchronous deployment pipeline.

### Exit gate

A user can upload source and request deployment; CloudDeploy builds and
runs the application without holding the HTTP request open.

### Do not do

-   Do not add Kafka.
-   Do not implement a custom queue.
-   Do not split the backend into microservices.
-   Do not add autoscaling.

------------------------------------------------------------------------

## Step 8 --- Implement application routing and generated URLs

**Objective:** Make deployed applications reachable through a URL.

### Tasks

1.  Add Traefik to the local infrastructure configuration.
2.  Create a `RoutingProvider` contract.
3.  Implement local Traefik routing adapter.
4.  Define the configured base domain or local test hostname.
5.  Generate a unique hostname for each project/environment.
6.  Associate hostname with the active deployment.
7.  Configure container network connectivity with Traefik.
8.  Add route only after the health check passes.
9.  Update route when a new healthy deployment becomes active.
10. Remove route on application deletion.
11. Prevent arbitrary user port exposure.
12. Add routing status to deployment details.
13. Test two applications with different hostnames.
14. Document local DNS/hosts-file setup for development.
15. Document HTTPS prerequisites for a developer-owned domain.

### Tests / verification

-   Two sample apps are reachable using different hostnames.
-   Requests route to the correct container.
-   Failed deployments do not become active routes.
-   Deleted applications no longer have active routes.
-   Only intended application ports are exposed.

### Deliverables

Working local application URL routing.

### Exit gate

A user can open the generated hostname and reach the deployed
application through Traefik.

### Do not do

-   Do not buy a domain for this project.
-   Do not create Route 53 hosted zones.
-   Do not create a load balancer.
-   Do not build a DNS hosting product.
-   Do not expose Docker container ports directly as the normal access
    path.

------------------------------------------------------------------------

## Step 9 --- Implement deployment history, rollback, logs, and basic monitoring

**Objective:** Make deployments manageable after they have been created.

### Tasks --- versioning and rollback

1.  Assign a sequential version per project/environment.
2.  Persist immutable image reference/digest.
3.  List deployment history.
4.  Mark the active deployment.
5.  Implement rollback request.
6.  Verify the selected image still exists.
7.  Start the previous image as a new runtime target.
8.  Run health check.
9.  Switch routing only after health passes.
10. Record rollback event.
11. Protect active and retained images from cleanup.

### Tasks --- logs and events

12. Persist build logs or bounded log references.
13. Retrieve runtime stdout/stderr from Docker.
14. Add timestamped deployment events.
15. Add paginated logs API.
16. Add WebSocket or SSE deployment updates.
17. Support reconnect and event retrieval.
18. Add log redaction.
19. Add bounded log download/export.

### Tasks --- basic monitoring

20. Implement configurable HTTP health checks.
21. Record health-check timestamp and result.
22. Display container state and restart count.
23. Collect CPU/memory samples where available.
24. Build project health summary.
25. Add default 7-day log/metric retention.
26. Implement cleanup job that protects active resources.

### Tests / verification

-   Deploy v1 and v2, then roll back to v1.
-   Rollback uses the previous image and does not rebuild source.
-   Unhealthy replacement does not receive traffic.
-   Logs can be retrieved after browser refresh.
-   Health state distinguishes running container from healthy
    application.
-   Cleanup does not delete active image or deployment resources.

### Deliverables

Deployment management, rollback, logs, and basic monitoring.

### Exit gate

A user can deploy two versions, inspect logs and health, and restore the
earlier successful version.

### Do not do

-   Do not add Prometheus/Grafana unless the mandatory feature set is
    already complete.
-   Do not add Datadog/New Relic.
-   Do not add distributed tracing.
-   Do not implement advanced canary analysis or automatic metric-based
    rollback.

------------------------------------------------------------------------

## Step 10 --- Complete the standalone product and harden the local workflow

**Objective:** Prove CloudDeploy is useful without AWS.

### Tasks

1.  Complete dashboard navigation and project pages.
2.  Complete build/deployment progress UI.
3.  Complete deployment history and rollback UI.
4.  Complete logs and monitoring UI.
5.  Add environment variable creation/update/delete.
6.  Encrypt environment variables at rest.
7.  Ensure secret values are never returned after creation.
8.  Add account settings.
9.  Add project deletion cleanup.
10. Add request size and API rate limits.
11. Add audit records for sensitive operations.
12. Add CPU/memory limits to user containers.
13. Review container capabilities and filesystem mounts.
14. Add tests for cross-user access to logs, builds, deployments, and
    variables.
15. Add end-to-end Playwright test for the full local journey.
16. Test Docker daemon unavailable behavior.
17. Test worker crash during build/deploy.
18. Write local installation guide.
19. Write local troubleshooting guide.
20. Write local teardown guide.
21. Run all tests in a clean environment.

### Tests / verification

The full local acceptance journey must pass: - Register/login. - Create
project. - Upload source. - Configure environment variable. - Deploy. -
Open generated URL. - View logs and health. - Deploy second version. -
Roll back. - Stop and delete.

### Deliverables

A complete standalone CloudDeploy product.

### Exit gate --- mandatory before AWS

Do not begin AWS integration until every local acceptance test passes
and a clean machine can install and run the product using the
documentation.

### Do not do

-   Do not add AWS dependencies to the local workflow.
-   Do not start optional ECS work.
-   Do not add billing, team enterprise features, or autoscaling.
-   Do not claim arbitrary hostile workload isolation unless it has
    actually been implemented and validated.

------------------------------------------------------------------------

## Step 11 --- Verify AWS Free Tier eligibility and prepare a zero-charge deployment plan

**Objective:** Confirm that AWS work can be done without upgrading to a
Paid plan or exceeding applicable free allowances.

**This step is a hard financial gate. No AWS resources are created until
all checks pass.**

### Tasks

1.  Sign in to the AWS account.
2.  Open Billing and Cost Management.
3.  Identify the account plan: Free account plan or legacy Free Tier.
4.  Confirm the account is eligible for the relevant offers.
5.  Record Free Plan end date or legacy Free Tier expiration.
6.  Record remaining credits if the account uses the new Free account
    plan.
7.  Open AWS Free Tier offers.
8.  Verify EC2 availability and eligible instance types.
9.  Verify EBS volume type and allowed storage size.
10. Verify S3 access and the applicable covered usage.
11. Verify ECR access and whether usage is covered by the account's
    plan/credits.
12. Verify public IPv4 allowance if public IPv4 is required.
13. Check data transfer allowances and relevant restrictions.
14. Choose one region and record it.
15. Confirm that the account is not being upgraded to a Paid plan.
16. Create a cost/usage monitoring checklist using the AWS console's
    included tools.
17. Set the available free usage/credit alerts.
18. Define a resource tag convention such as `Project=CloudDeploy` and
    `Environment=Demo`.
19. Create a written resource inventory before provisioning.
20. If any mandatory service is not available within zero-charge terms,
    mark that AWS integration as blocked and retain local-only support.

### AWS resource budget for this project

  -----------------------------------------------------------------------
  Resource                Maximum project usage   Condition
  ----------------------- ----------------------- -----------------------
  EC2                     One eligible instance   Only an instance type
                          at a time               shown as eligible for
                                                  this account/offer

  EC2 runtime hours       Stay within the exact   Stop instance when not
                          current account         testing
                          allowance               

  EBS                     One small root volume,  Must be within
                          target 8 GiB            account's covered
                                                  storage allowance

  Public IPv4             At most one address     Only while covered by
                                                  EC2 Free Tier public
                                                  IPv4 allowance

  S3                      One bucket, target      Only if account
                          maximum 1 GiB stored    offer/credits cover the
                                                  use; delete test
                                                  archives

  ECR                     One repository, target  Only if account
                          maximum 1 GiB stored    offer/credits cover the
                                                  use; delete old images

  Regions                 One                     No cross-region copies

  Running AWS test        One at a time           Stop/remove after test
  deployments                                     

  Data transfer           Minimum necessary       Must remain within the
                                                  account's applicable
                                                  free allowance

  RDS                     Zero                    Use local PostgreSQL

  Load balancers          Zero                    Use direct EC2 access
                                                  for the demo if covered

  NAT Gateways            Zero                    Do not provision

  Elastic IPs             Zero                    Use eligible
                                                  EC2-assigned public
                                                  IPv4 only if covered

  Route 53                Zero                    Use EC2 public DNS/IP
                                                  for AWS demo

  ECS                     Zero in mandatory plan  Optional only after
                                                  separate zero-charge
                                                  verification
  -----------------------------------------------------------------------

The 8 GiB, 1 GiB, and one-resource figures are conservative **project
caps**, not claims that AWS grants those exact free amounts. The actual
allowance must be checked against the account's current offer before
creation.

### Tests / verification

-   Written account eligibility record exists.
-   Current account plan and expiration are known.
-   EC2, S3, ECR, storage, IP, and data transfer eligibility are
    checked.
-   No paid plan upgrade is required.
-   Resource budget and teardown plan are approved.

### Deliverables

`docs/aws-free-tier-budget.md` containing: - Account offer type (do not
store account number). - Region. - Eligible service/instance
information. - Applicable limits and expiration. - Resource budget. -
Alert settings. - Teardown checklist. - Date of verification.

### Exit gate

If the account cannot provide the required services within a no-charge
Free plan/allowance, **do not provision AWS resources**. AWS provider
code may still be developed using mocks and local tests.

### Do not do

-   Do not upgrade to a Paid plan.
-   Do not rely on promotional credits after they expire.
-   Do not create RDS, ALB, NAT Gateway, Route 53, Elastic IP, EFS,
    ElastiCache, or paid support plans.
-   Do not create multiple EC2 instances.
-   Do not create a second region.
-   Do not proceed on the assumption that a service is free because a
    tutorial used it.

------------------------------------------------------------------------

## Step 12 --- Implement AWS storage and image registry adapters

**Objective:** Add S3 and ECR support without changing the local
workflow.

Only perform AWS integration if Step 11 passed.

### Tasks --- AWS configuration

1.  Add boto3.
2.  Add AWS configuration schema.
3.  Configure one AWS region.
4.  Use an EC2 instance role for code running on EC2, or short-lived
    credentials for local testing where available.
5.  Do not hardcode AWS access keys.
6.  Add an explicit provider configuration switch.
7.  Validate required permissions at startup or provider initialization.

### Tasks --- S3

8.  Create `S3StorageProvider`.
9.  Implement upload source archive.
10. Implement download source archive.
11. Implement object deletion.
12. Use unique object keys.
13. Block public bucket access.
14. Configure lifecycle cleanup only if supported without additional
    cost.
15. Test upload/download/delete with a small sample archive.
16. Enforce the project storage cap.

### Tasks --- ECR

17. Create `ECRRegistryProvider`.
18. Authenticate to ECR using the supported AWS credential mechanism.
19. Tag image with immutable deployment identifier.
20. Push a small test image.
21. Save image repository URI and digest.
22. Pull image from the EC2 runtime.
23. Delete old test images after confirming they are not active or
    needed for rollback.
24. Enforce the project image storage cap.

### Tests / verification

-   S3 upload/download/delete works.
-   Bucket is not public.
-   ECR push/pull works.
-   IAM permissions are least-privilege for the implemented operations.
-   Image digest is persisted.
-   Local storage and local image flow still work without AWS
    credentials.

### Deliverables

Tested S3 and ECR provider adapters.

### Exit gate

The same build/source workflow can use local storage and registry by
default, or S3/ECR when explicitly configured and covered by the
account's zero-charge allowance.

### Do not do

-   Do not add RDS.
-   Do not add EFS.
-   Do not add arbitrary registries.
-   Do not enable public S3 access.
-   Do not retain unlimited images or archives.
-   Do not leave large test images in ECR.

------------------------------------------------------------------------

## Step 13 --- Implement the AWS EC2 Docker runtime and validate end-to-end AWS deployment

**Objective:** Deploy the same sample application to one eligible EC2
Docker host.

Only perform this step if Step 11 and Step 12 passed.

### Tasks --- EC2 preparation

1.  Confirm the selected instance type is eligible for the account's
    current offer.
2.  Confirm the instance is within the approved hour limit.
3.  Confirm the selected EBS volume is within the approved storage
    limit.
4.  Use one region.
5.  Use a supported Linux AMI.
6.  Create a restrictive security group.
7.  Open only required ports (SSH only from the developer's IP; HTTP
    application ingress as needed).
8.  Do not create an Elastic IP.
9.  Use the EC2-assigned public IPv4 only if its hours are covered by
    the applicable allowance.
10. Install Docker Engine.
11. Configure Docker to start on reboot.
12. Create a restricted deployment user/agent where practical.
13. Do not expose the Docker API to the public internet.
14. Attach the least-privilege IAM instance role needed for ECR pulls
    and selected S3 operations.

### Tasks --- runtime adapter

15. Create `EC2DockerRuntimeProvider`.
16. Define a secure control path from CloudDeploy to the host.
17. Prefer a small host-side agent or controlled SSH operation over
    exposing Docker TCP.
18. Validate remote host identity.
19. Implement image pull from ECR.
20. Implement container start.
21. Apply environment variables and resource limits.
22. Implement status inspection.
23. Implement logs retrieval.
24. Implement stop/restart/delete.
25. Persist EC2 and container resource metadata.
26. Handle host unavailable and Docker daemon unavailable errors.

### Tasks --- public application access

27. Configure a minimal reverse proxy on the same EC2 host if required.
28. Use the EC2 public DNS name or public IP for the demo.
29. Do not purchase a domain.
30. Do not use Route 53.
31. Do not create a load balancer.
32. Do not use an Elastic IP.
33. Use HTTPS only if a developer-owned domain and certificate setup are
    already available without adding AWS charges; otherwise clearly
    label the demonstration endpoint as HTTP and do not send sensitive
    data.

### End-to-end AWS test

34. Upload the sample app source.
35. Store source archive in S3.
36. Build image using the chosen build host.
37. Push image to ECR.
38. Deploy to EC2 Docker runtime.
39. Open the application endpoint.
40. View deployment status and logs.
41. Deploy a second version.
42. Roll back to the previous image.
43. Stop and remove the test application.
44. Stop the EC2 instance when not in use.
45. Verify unused test resources are deleted.

### Tests / verification

-   EC2 runtime can pull the ECR image.
-   Application responds on the expected port.
-   CloudDeploy records AWS resource references.
-   Logs/status are visible.
-   Rollback works using a retained image.
-   Security group exposes only required ports.
-   No paid resource has been created.
-   The instance is stopped after the test window.

### Deliverables

A working AWS EC2 deployment provider and documented demonstration.

### Exit gate

A sample app can be deployed to EC2 from CloudDeploy, accessed through
its endpoint, inspected, rolled back, and fully cleaned up within the
account's verified zero-charge allowance.

### Do not do

-   Do not add ECS in this mandatory execution.
-   Do not create ALB/NLB.
-   Do not create NAT Gateway.
-   Do not create RDS.
-   Do not create Elastic IP.
-   Do not create Route 53 hosted zone.
-   Do not leave EC2 running continuously.
-   Do not claim HTTPS if the endpoint is only HTTP.
-   Do not use paid services if the selected account's allowance is
    unavailable.

------------------------------------------------------------------------

## Step 14 --- Final integration, CI, documentation, security review, and release

**Objective:** Freeze feature development and prove the completed
project works locally and, when eligible, on AWS.

### Tasks --- automated quality checks

1.  Add GitHub Actions workflow for backend linting and tests.
2.  Add frontend linting and tests.
3.  Build frontend and backend images.
4.  Run unit tests.
5.  Run integration tests using local PostgreSQL, Redis, and Docker.
6.  Run provider contract tests for local and AWS adapters.
7.  Run Playwright end-to-end local deployment test.
8.  Run AWS E2E test only when free allowance is verified and resources
    are intentionally started.
9.  Add dependency vulnerability scanning using free tooling.
10. Check for secrets in Git history and repository files.

### Tasks --- security and reliability review

11. Test cross-user project/deployment/log access.
12. Test ZIP path traversal and oversized archive rejection.
13. Test secret masking.
14. Test container CPU/memory restrictions.
15. Verify no privileged user containers by default.
16. Verify user containers cannot access Docker socket.
17. Test worker crash and reconciliation.
18. Test duplicate deployment and webhook events.
19. Test cleanup idempotency.
20. Review AWS IAM permissions.
21. Confirm no unused AWS resources remain.

### Tasks --- GitHub integration

22. Connect a test GitHub repository.
23. Configure a push webhook.
24. Verify webhook signature validation.
25. Push a small change.
26. Confirm deployment is triggered.
27. Confirm commit SHA appears in deployment details.

### Tasks --- documentation

28. Update main README.
29. Write local installation guide.
30. Write local development guide.
31. Write AWS Free Tier setup guide.
32. Write AWS resource budget and eligibility guide.
33. Write AWS teardown guide.
34. Write troubleshooting guide.
35. Write architecture and provider documentation.
36. Write API usage documentation.
37. Document known limitations, including Docker isolation and rollback
    limitations.
38. Add screenshots of the final dashboard.
39. Record test results and the environment used.

### Tasks --- final cleanup

40. Stop the EC2 instance.
41. Delete test containers.
42. Delete unused ECR images.
43. Delete test S3 archives.
44. Remove temporary security groups or other resources created solely
    for testing.
45. Verify no NAT Gateway, load balancer, Elastic IP, RDS, or other
    unapproved resources exist.
46. Verify AWS Free Plan status/credits and remaining allowance.
47. Confirm all AWS resources are stopped or deleted as appropriate.

### Final acceptance test

A reviewer must be able to:

1.  Clone the repository.
2.  Start CloudDeploy locally without AWS credentials.
3.  Register and log in.
4.  Create a project.
5.  Upload a Docker-compatible HTTP application.
6.  Deploy it locally.
7.  Access its generated URL.
8.  View build/runtime logs and health.
9.  Deploy a second version.
10. Roll back.
11. Stop and delete the app.
12. Configure AWS provider if eligible.
13. Deploy the same sample application to the EC2 Docker runtime using
    S3/ECR where eligible.
14. Inspect the AWS deployment.
15. Verify teardown.
16. Run the automated tests.

### Final stopping rule

**Stop development after all mandatory acceptance tests pass.**

Do not add Kubernetes, ECS, autoscaling, more cloud providers, billing,
AI, enterprise SSO, mobile apps, or other excluded features to make the
project appear larger.

### Deliverables

-   Completed CloudDeploy source code.
-   Automated CI pipeline.
-   Test report.
-   Local installation guide.
-   AWS Free Tier deployment guide.
-   AWS teardown guide.
-   Architecture and API documentation.
-   Final dashboard screenshots.
-   Known limitations document.

------------------------------------------------------------------------

## 6. Required AWS resource safety checklist

Complete this checklist before every AWS test session.

-   [ ] AWS account is still on the Free account plan or within a
    verified legacy Free Tier offer.
-   [ ] Account has not been upgraded to a Paid plan.
-   [ ] Current offer and expiration have been checked.
-   [ ] EC2 instance type is eligible for this account.
-   [ ] EC2 hours are within the verified allowance.
-   [ ] EBS storage type and size are within the verified allowance.
-   [ ] Public IPv4 use is covered by the current offer.
-   [ ] S3 usage is within the verified allowance/credit coverage.
-   [ ] ECR usage is within the verified allowance/credit coverage.
-   [ ] Data transfer use is minimized and within the applicable offer.
-   [ ] Only one EC2 instance is running.
-   [ ] Only one AWS region is being used.
-   [ ] No RDS, ALB/NLB, NAT Gateway, Elastic IP, Route 53, EFS, or
    ElastiCache exists.
-   [ ] No unapproved resource was created automatically.
-   [ ] Resource tags and teardown steps are recorded.
-   [ ] Test resources will be stopped/deleted after the session.

If any checkbox cannot be confirmed, do not start the AWS test.

------------------------------------------------------------------------

## 7. Required sample applications

Keep the test matrix small. Do not create a large collection of demo
projects.

### Sample 1 --- Minimal FastAPI application

-   One `/` route.
-   One `/health` route.
-   Dockerfile.
-   One configurable port.
-   One environment variable displayed safely as a non-secret test
    value.

Purpose: validate Python application builds, HTTP routing, health
checks, logs, and deployment.

### Sample 2 --- Minimal Node.js/Express application

-   One `/` route.
-   One `/health` route.
-   Dockerfile.
-   One configurable port.

Purpose: prove CloudDeploy is not hardcoded to one application language.

### Sample 3 --- Versioned test application

-   Same application with a visible version string.
-   Version 1 and version 2 source revisions.

Purpose: prove deployment history and rollback.

Do not build a template marketplace or automatic framework detection for
these examples.

------------------------------------------------------------------------

## 8. Required repository structure at completion

``` text
clouddeploy/
├── frontend/
│   ├── src/
│   └── package.json
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── domain/
│   │   ├── modules/
│   │   ├── providers/
│   │   ├── workers/
│   │   └── main.py
│   ├── migrations/
│   └── tests/
│
├── infrastructure/
│   ├── local/
│   └── aws/
│
├── docs/
│   ├── architecture/
│   ├── decisions/
│   ├── api/
│   ├── aws-free-tier-budget.md
│   ├── local-setup.md
│   ├── aws-setup.md
│   └── aws-teardown.md
│
├── examples/
│   ├── fastapi-sample/
│   ├── node-sample/
│   └── versioned-sample/
│
├── scripts/
├── .github/
│   └── workflows/
├── docker-compose.yml
├── .env.example
└── README.md
```

The exact internal module names may evolve, but the control plane,
workers, provider adapters, local infrastructure, and AWS infrastructure
must remain clearly separated.

------------------------------------------------------------------------

## 9. Final phase exit summary

  Step   Name                          Required exit result
  ------ ----------------------------- ----------------------------------------------
  1      Requirements and repository   Clean repo and approved documents
  2      Local environment             Frontend, API, PostgreSQL, Redis run locally
  3      Authentication                Secure protected user flows
  4      Projects                      Project CRUD and ownership
  5      Docker runtime                Local container lifecycle
  6      Source and build engine       ZIP to Docker image
  7      Orchestration                 Asynchronous local deployment
  8      Networking                    Generated URL works
  9      Operations                    History, rollback, logs, health
  10     Standalone completion         Complete product works without AWS
  11     AWS eligibility gate          Verified zero-charge service budget
  12     AWS storage/registry          S3/ECR adapters pass
  13     AWS runtime                   EC2 Docker deployment passes
  14     Final release                 Tests, docs, security review, teardown

------------------------------------------------------------------------

## 10. Definition of project completion

CloudDeploy is complete when:

-   All 14 steps have passed their exit gates.
-   The entire mandatory workflow works locally without AWS.
-   The AWS workflow works only if the account's current Free Plan/Free
    Tier covers every provisioned service and usage.
-   No Paid plan upgrade or unapproved paid resource is required.
-   Source upload, Docker builds, deployment, URL routing, logs, health,
    versioning, and rollback work.
-   GitHub push deployment works.
-   Security and failure-recovery tests pass.
-   Installation and teardown instructions work on a clean environment.
-   All temporary AWS resources are stopped or deleted.

**Final scope boundary:** A single-installation, small-scale, HTTP
container deployment platform supporting one local Docker host and one
eligible EC2 Docker host, with S3 and ECR only when covered by the
current AWS Free Plan/Free Tier. ECS and all other advanced
infrastructure are outside the mandatory execution.

The execution plan is finished here. Do not extend the project unless
the Product Specification and this plan are deliberately revised.
