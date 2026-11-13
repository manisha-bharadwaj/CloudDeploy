# CloudDeploy 🚀

### Self-Service Cloud Application Deployment Platform

CloudDeploy is a self-service application deployment platform designed to simplify the process of building, deploying, and managing containerized web applications.

Inspired by platforms like Render and Heroku, CloudDeploy aims to provide developers with a centralized interface to manage application deployments without manually handling infrastructure, container orchestration, or deployment configurations.

The platform is being built with a local-first architecture, with an optional AWS-backed deployment mode planned for later development.

**Project Status:** Under Active Development

---

## 🎯 Project Objectives

- Simplify application deployment through a self-service interface.
- Automate Docker-based application builds and deployments.
- Provide centralized project and environment management.
- Track deployment status, logs, and application health.
- Support local development and optional AWS infrastructure.
- Maintain a modular architecture that separates deployment orchestration from infrastructure providers.

## ✨ Features

### Implemented

- [x] Git repository initialization and structured project organization.
- [x] FastAPI backend with health monitoring endpoint.
- [x] React + TypeScript frontend.
- [x] Docker Compose-based PostgreSQL and Redis environment.
- [x] Frontend-to-backend connectivity monitoring.
- [x] User registration and authentication.
- [x] Secure password hashing using Argon2id.
- [x] JWT-based access-token authentication.
- [x] Refresh-token rotation and reuse detection.
- [x] HttpOnly refresh-token cookies.
- [x] Protected API endpoints.
- [x] PostgreSQL integration using SQLAlchemy.
- [x] Database migrations using Alembic.
- [x] Automated backend authentication tests.

### Planned

- [ ] Project and environment management.
- [ ] Application source-code upload through ZIP files.
- [ ] Docker image building.
- [ ] Asynchronous deployment orchestration.
- [ ] Application container lifecycle management.
- [ ] Application routing and generated public URLs.
- [ ] Deployment history and rollback.
- [ ] Build and runtime logs.
- [ ] Application health monitoring.
- [ ] AWS-backed storage, image registry, and compute integration.
- [ ] Final integration, testing, and documentation.

---

## 🏗️ Architecture Overview

CloudDeploy follows a modular monolith architecture with a separation between the control plane and deployment infrastructure.

**Control Plane**

Responsible for:
- User authentication and authorization.
- Project and environment management.
- Deployment configuration.
- Deployment lifecycle management.
- Logs, status, and monitoring information.

**Deployment Infrastructure**

Planned responsibilities:
- Application source management.
- Docker image building.
- Container execution.
- Application networking and routing.
- Infrastructure provider integration.

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Styling | Tailwind CSS |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Authentication | JWT, Argon2id, HttpOnly cookies |
| Cache / Queue Infrastructure | Redis (local service configured) |
| Containerization | Docker, Docker Compose |
| Cloud Infrastructure | AWS (planned) |
| Backend Testing | Pytest |
| Frontend Build | Vite, TypeScript |

---

## 📁 Repository Structure

```text
CloudDeploy/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── domain/
│   │   ├── infrastructure/
│   │   │   └── database/
│   │   └── modules/
│   │       ├── auth/
│   │       └── users/
│   │
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   └── alembic.ini
│
├── frontend/
│   ├── src/
│   │   ├── features/
│   │   └── services/
│   ├── package.json
│   └── vite.config.ts
│
├── infrastructure/
│   ├── local/
│   └── aws/
│
├── docs/
│   ├── decisions/
│   └── development-conventions.md
│
├── scripts/
│
├── docker-compose.yml
├── .env.example
├── .gitignore
├── AGENTS.md
├── PROJECT_STATUS.md
├── README.md
│
├── clouddeploy_architecture.md
├── clouddeploy_product_specification.md
└── clouddeploy_execution_plan.md
```

---

## ⚙️ Local Development Setup

### Prerequisites

Install the following:

- Python 3.11+
- Node.js and npm
- Docker Desktop
- Git

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/CloudDeploy.git
cd CloudDeploy
```

### 2. Configure environment variables

Create your local environment file:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

Review `.env` and configure the required local values.

Never commit `.env` or actual credentials to GitHub.

### 3. Start PostgreSQL and Redis

```bash
docker compose up -d
```

Verify the services:

```bash
docker compose ps
```

Both PostgreSQL and Redis should report healthy.

### 4. Set up the backend

Open a terminal:

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Apply database migrations:

```powershell
python -m alembic upgrade head
```

Start FastAPI:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Backend:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

### 5. Set up the frontend

Open another terminal:

```powershell
cd frontend

npm install

npm run dev
```

Frontend:

```text
http://127.0.0.1:5173
```

### 6. Verify backend health

Open:

```text
http://127.0.0.1:8000/health
```

Expected response:

```json
{
  "status": "ok",
  "service": "CloudDeploy API",
  "environment": "development"
}
```

### 7. Run backend tests

From the backend directory:

```powershell
python -m pytest -v
```

### 8. Stop the local environment

Stop the frontend and backend using `Ctrl+C`.

Then stop Docker services:

```bash
docker compose down
```

**Important:** Do not use `docker compose down -v` unless you intentionally want to delete the persistent PostgreSQL volume and its data.

---

## 🔌 API Endpoints

The following endpoints are currently implemented.

| Method | Endpoint | Description | Authentication |
|---|---|---|---|
| GET | `/health` | Backend health check | No |
| POST | `/api/v1/auth/register` | Register a user | No |
| POST | `/api/v1/auth/login` | Authenticate a user | No |
| POST | `/api/v1/auth/refresh` | Refresh access token | Refresh cookie |
| POST | `/api/v1/auth/logout` | Invalidate refresh session | Refresh cookie |
| GET | `/api/v1/users/me` | Retrieve current user | Yes |
| POST | `/api/v1/users/me/password` | Change account password | Yes |

---

## 🔐 Security

Security is considered throughout the development process.

Current security measures include:

- Argon2id password hashing.
- JWT signature and expiration validation.
- Short-lived access tokens.
- Hashed refresh-token storage.
- Refresh-token rotation and reuse detection.
- HttpOnly refresh-token cookies.
- Environment-based secret management.
- Protected API endpoints.
- User identity derived from validated authentication credentials.
- Restricted CORS configuration.
- Generic authentication error responses.

Additional infrastructure and application isolation controls will be addressed as deployment functionality is introduced.

---

## ☁️ AWS Integration

CloudDeploy is being designed to support two execution modes:

1. **Standalone Mode:** Local infrastructure using Docker.
2. **AWS Mode:** Cloud-backed deployment infrastructure.

The AWS implementation will be introduced only after the standalone deployment workflow is functional.

The project follows a strict AWS cost constraint:

- Use only services covered by the account's verified Free Tier allowance or credits.
- Verify account eligibility before provisioning.
- Avoid services that introduce unapproved charges.
- Keep AWS integration optional.
- Preserve local functionality independently of AWS.

No AWS deployment functionality is currently implemented.

---

## 🗺️ Development Roadmap

| Phase | Milestone | Status |
|---|---|---|
| 1 | Repository initialization | Completed |
| 2 | Development environment and project skeleton | Completed |
| 3 | Authentication and database foundation | Completed |
| 4 | Project and environment management | Next |
| 5 | Local Docker runtime integration | Planned |
| 6 | ZIP upload and Docker image building | Planned |
| 7 | Asynchronous deployment orchestration | Planned |
| 8 | Application routing and generated URLs | Planned |
| 9 | Deployment history, rollback, logs and monitoring | Planned |
| 10 | Standalone product hardening | Planned |
| 11 | AWS Free Tier eligibility and cost verification | Planned |
| 12 | AWS storage and container registry integration | Planned |
| 13 | AWS EC2 deployment runtime | Planned |
| 14 | Final integration and release | Planned |

---

## 🧪 Testing Strategy

The project uses automated backend tests to verify:

- Authentication and authorization.
- Database operations.
- API behavior.
- Input validation.
- Token lifecycle and security.
- Database migration compatibility.

Frontend production builds are verified using TypeScript and Vite.

Additional integration and end-to-end tests will be introduced as deployment features are implemented.

---

## 📌 Project Development Principles

- Local-first development.
- Modular monolith architecture.
- Clear separation of control plane and deployment infrastructure.
- Minimal dependencies and services.
- Secure authentication and authorization.
- Automated testing at every development milestone.
- Incremental implementation with verified checkpoints.
- Strict adherence to AWS cost constraints.

---

## 📄 Project Documentation

Detailed project documentation is available in the repository:

- `clouddeploy_architecture.md` — System architecture and technical design.
- `clouddeploy_product_specification.md` — Product requirements and scope.
- `clouddeploy_execution_plan.md` — Sequential implementation plan.
- `AGENTS.md` — Permanent instructions for coding agents.
- `PROJECT_STATUS.md` — Current implementation status and portable agent handoff.
- `docs/decisions/` — Architecture decision records.

---

## 👨‍💻 Development Status

CloudDeploy is actively under development.

The initial development foundation, authentication system, and database migration infrastructure have been implemented and verified. The next milestone is project and environment management, followed by local Docker-based application deployment.

The goal is to build a functional, understandable, and cost-conscious deployment platform while keeping the architecture practical and extensible.

---

**CloudDeploy — Simplifying Application Deployment.**