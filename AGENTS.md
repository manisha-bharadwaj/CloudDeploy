# AGENTS.md — Permanent Instructions for Coding Agents

This file applies to every coding agent working on CloudDeploy, regardless of tool,
IDE, or model. It is permanent: update it only when the project rules themselves
change.

## 1. Project objective and architectural principles

CloudDeploy is a bounded, self-service platform for deploying containerized HTTP
applications: upload source, build a Docker image, deploy it, expose a generated
URL, then manage logs, health, versions, and rollback.

Architecture principles that are not negotiable without approval:

- Modular monolith. Business domains live in one backend codebase with clear
  module boundaries; API and worker run as separate processes.
- Control plane versus data plane. The control plane owns state and desired
  configuration; the data plane builds and runs workloads.
- Provider abstraction. Local and AWS operations live behind separate provider
  contracts with explicit capabilities.
- PostgreSQL is the system of record. Redis is never the source of truth.
- Asynchronous execution. Builds and deployments run in workers, never inside an
  HTTP request.
- Idempotent operations, a documented deployment state machine, and a timestamped
  event for every meaningful transition.
- Secure by default. Treat uploads, workloads, secrets, and credentials as
  untrusted or sensitive.

## 2. Authoritative project documents

Read these before changing anything:

- `clouddeploy_product_specification.md` — controls product scope.
- `clouddeploy_architecture.md` — controls technical architecture.
- `clouddeploy_execution_plan.md` — controls implementation order.
- `docs/development-conventions.md` — coding, testing, and Git conventions.
- `docs/decisions/` — Architecture Decision Records (ADRs).
- `README.md` — setup, commands, and environment variables.
- `PROJECT_STATUS.md` — verified current state and next approved task.

If two documents conflict, do not silently resolve the conflict. Report it and ask
for approval before choosing a side.

## 3. Execution-plan sequencing rules

- Implement only the current execution-plan step. Never start a later step, even
  when it looks trivial or is a prerequisite-looking detail.
- Each step has an exit gate. The gate must be met and reported before moving on.
- Stop at the requested checkpoint and wait for approval.
- Do not implement explicitly excluded features (Kubernetes, multi-cloud,
  autoscaling, billing, microservices, Terraform, ECS in the mandatory plan,
  password reset, OAuth/SSO, and similar).

## 4. Coding and testing conventions

- Follow the structure and naming already in the repository.
- Keep API, application/domain logic, provider adapters, workers, and
  infrastructure separated as defined in the architecture.
- Domain code must not import FastAPI, SQLAlchemy, Docker SDK, boto3, or queue
  clients directly.
- Typed request and response schemas; validated inputs; explicit error handling.
- Every behavior change ships with tests appropriate to the current step.
- Integration tests that need PostgreSQL, Redis, or Docker must be skippable when
  those services are absent, and must never damage development data.
- Report actual commands and actual results. Never claim untested behavior works.
- Fix failures caused by your changes; do not hide, skip, or delete failing tests.

## 5. Security requirements

- Never commit `.env` files, credentials, tokens, private keys, or account
  identifiers. `.env.example` contains placeholders only.
- Passwords are hashed with Argon2id; plaintext passwords are never stored or
  logged.
- Refresh tokens are stored as hashes, rotated on use, and rejected on reuse.
- User identity is derived only from validated credentials, never from a
  client-supplied user ID.
- Secret values are never returned by normal APIs and are redacted from logs.
- Deployed user containers never receive the platform Docker socket, and are not
  privileged by default.
- Do not claim production-grade hostile-workload isolation unless it is actually
  implemented and tested.

## 6. Dependency management

- Add a dependency only when the current step needs it. No speculative frameworks.
- Pin Python dependencies exactly in `backend/requirements*.txt`; commit
  `frontend/package-lock.json`.
- Do not add services, containers, or infrastructure to `docker-compose.yml` beyond
  what the current step requires.
- Never remove or downgrade an existing dependency to work around a design
  problem; fix the design instead.

## 7. Git and file-preservation rules

- Never delete, reset, or rewrite existing user work, commits, or history.
- Never run destructive commands (`git reset --hard`, `git clean`, deleting
  volumes, dropping databases) without explicit approval.
- Never run `docker compose down -v` or remove the PostgreSQL volume.
- Commit logical changes with scoped messages: `<type>(<area>): <summary>`.
- Keep the working tree clean at the end of a step and list every changed file.

## 8. Token efficiency and focused inspection

- Inspect only the files relevant to the current task. Do not re-read the whole
  repository or re-summarize the project documents.
- Make focused edits instead of rewriting whole files.
- Report meaningful decisions, risks, and verification results only.
- Ask the user only when a decision genuinely requires their input.

## 9. AWS financial restrictions

- The core platform must work with no AWS account.
- Never provision AWS resources, enable paid services, or upgrade the AWS account
  plan without explicit approval.
- AWS work is gated behind the execution plan's zero-charge eligibility check.
  Verify the account's current offer, allowances, and expiration before any AWS
  resource exists.
- Allowed only after that gate and explicit approval: one EC2 instance, one
  region, one S3 bucket, one ECR repository, IAM roles.
- Never allowed in the mandatory plan: RDS, load balancers, NAT Gateway, Elastic
  IP, Route 53 hosted zones, EFS, ElastiCache, CloudFront, ECS.
- Every AWS resource needs a documented purpose, tags, and a teardown procedure.

## 10. Mandatory implementation and review workflow

For every task:

1. Read `AGENTS.md` and `PROJECT_STATUS.md`.
2. Inspect `git status` and the files relevant to the assigned task.
3. Identify the execution-plan step and confirm it is the approved one.
4. State the intended change briefly and flag conflicts or blockers.
5. Implement only the approved scope.
6. Run the relevant tests and verification commands.
7. Report files changed, decisions, commands, actual results, gaps, and whether the
   step's acceptance criteria are met.
8. Update `PROJECT_STATUS.md` with the verified outcome.
9. Stop at the checkpoint and wait for approval.

Never claim a feature works unless it was implemented and verified in this
repository.
