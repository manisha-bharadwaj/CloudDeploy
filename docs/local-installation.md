# Local Installation Guide

## Prerequisites

- **Python 3.11+**
- **Node.js 20+ and npm** (verified on Node `22.19.0`, npm `10.9.3`)
- **Docker Desktop / Docker Engine** with Docker Compose v2+
- **Git**

## 1. Clone and configure `.env`

```powershell
git clone <your-repo-url> CloudDeploy
cd CloudDeploy
Copy-Item .env.example .env
```

Generate and set **both** required secrets in `.env`:

```powershell
# AUTH_SECRET_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"

# ENCRYPTION_KEY (Fernet)
.\backend\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set a strong local `POSTGRES_PASSWORD` and matching `DATABASE_URL` in `.env`.
Never commit `.env`.

## 2. Start infrastructure services

```powershell
docker compose up -d
docker compose ps
```

Confirm all three containers report **healthy**:
- `postgres` (`127.0.0.1:5432`)
- `redis` (`127.0.0.1:6379`)
- `traefik` (`127.0.0.1:8081`)

## 3. Backend setup & migrations

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
```

Start the FastAPI server (terminal 1):

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Start the Celery worker (terminal 2):

```powershell
cd backend
.\.venv\Scripts\python.exe -m celery -A app.workers.celery_app worker --loglevel=info --pool=solo
```

*(On Linux/macOS omit `--pool=solo` if desired.)*

## 4. Frontend setup

Start the Vite dev server (terminal 3):

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## 5. Run verification checks

```powershell
# Backend tests (real PG, Redis, Docker, Traefik + unit tests)
cd backend
.\.venv\Scripts\python.exe -m pytest -v -rs --tb=short

# Frontend typecheck, unit tests, and production build
cd frontend
npx tsc --noEmit
npm test
npm run build
```

See [samples/README.md](../samples/README.md) to deploy your first sample app.
