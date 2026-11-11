# CloudDeploy

CloudDeploy is a bounded, self-service platform for deploying containerized HTTP
applications. A developer uploads application source (initially a ZIP containing a
Dockerfile), CloudDeploy builds a Docker image, runs it, and exposes it through a
generated URL. The product also covers deployment history, logs, health, versioning,
and rollback.

The platform is designed to run locally (standalone mode) without an AWS account.
AWS-backed operation (S3, ECR, and an EC2 Docker host) is an optional later phase,
only within the AWS account's verified zero-charge allowance.

This is a deliberately small project, not a general-purpose PaaS. Excluded by design:
Kubernetes, multi-cloud, autoscaling, billing, microservices, and arbitrary
infrastructure-as-code execution.

## Planned technology stack

| Area | Technology |
| --- | --- |
| Frontend | React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Data access | SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Queue and workers | Redis, Celery |
| Containers | Docker Engine, Docker SDK for Python |
| Local routing | Traefik |
| Local storage | Filesystem |
| AWS (optional phase) | S3, ECR, EC2 Docker, boto3, IAM |
| Tests | Pytest, Vitest, Playwright |
| CI | GitHub Actions |

Technologies are introduced only in the phase that needs them. Nothing in this table
is installed or configured yet unless the development status below says so.

## Repository structure

```text
clouddeploy/
├── frontend/                 # React + TypeScript dashboard (phase 2 onward)
├── backend/                  # FastAPI API and worker code (phase 2 onward)
├── infrastructure/
│   ├── local/                # Local Docker Compose, Traefik, development services
│   └── aws/                  # AWS configuration and notes (later phase)
├── docs/
│   ├── decisions/            # Architecture Decision Records
│   └── development-conventions.md
├── scripts/                  # Developer and operational helper scripts
├── clouddeploy_architecture.md
├── clouddeploy_product_specification.md
├── clouddeploy_execution_plan.md
├── .env.example
└── README.md
```

The three root markdown documents are the approved architecture, product
specification, and execution plan. They are the source of truth for scope.

## Prerequisites

For the foundation step only:

- Git 2.40 or newer.

Required from the local environment step (Step 2) onward:

- Node.js 20 LTS or newer and npm.
- Python 3.11 or newer.
- Docker Engine (Linux containers) with the Docker daemon reachable.
- PostgreSQL 15 or newer (local service or container).
- Redis 7 or newer (local service or container).

Optional, only for the AWS phase:

- An AWS account eligible for the applicable Free account plan or legacy Free Tier
  allowances. No AWS credentials are required for local development.

Verified on the current development machine during Step 1: Git 2.49.0, Node.js
22.19.0, npm 10.9.3, Python 3.11.9, Docker 29.2.1.

## Getting started

Step 1 contains repository and documentation scaffolding only. There is no runnable
application yet.

1. Clone the repository.
2. Copy `.env.example` to `.env` and replace the placeholder values.
3. The local development stack will be documented here when Step 2 is implemented.

## Development status

| Execution step | Status |
| --- | --- |
| 1. Requirements freeze and repository initialization | Complete |
| 2. Local development environment and application skeleton | Not started |
| 3. Authentication and authorization | Not started |
| 4. Project and environment management | Not started |
| 5. Local Docker runtime integration | Not started |
| 6. ZIP upload, source validation, and build engine | Not started |
| 7. Asynchronous deployment orchestration | Not started |
| 8. Application routing and generated URLs | Not started |
| 9. History, rollback, logs, and monitoring | Not started |
| 10. Standalone product completion | Not started |
| 11. AWS Free Tier eligibility verification | Not started |
| 12. AWS storage and image registry adapters | Not started |
| 13. AWS EC2 Docker runtime | Not started |
| 14. Final integration, CI, documentation, and release | Not started |

No application features are implemented. The dashboard, API, database schema,
workers, and infrastructure integrations do not exist yet.

## Documentation

- [Architecture](clouddeploy_architecture.md)
- [Product specification](clouddeploy_product_specification.md)
- [Execution plan](clouddeploy_execution_plan.md)
- [Development conventions](docs/development-conventions.md)
- [Architecture Decision Records](docs/decisions/)

## Security notes

- Never commit real `.env` files, credentials, tokens, or private keys.
- Deployed application containers must never receive the platform Docker socket.
- Docker containers alone are not a complete security boundary for hostile code;
  stronger build and runtime isolation is required before accepting arbitrary
  untrusted workloads.
