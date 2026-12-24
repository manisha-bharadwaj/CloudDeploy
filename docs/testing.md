# Testing Guide

## Backend (`pytest`)

Run the complete suite (unit + PostgreSQL + Redis + Docker + Traefik + E2E):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v -rs --tb=short
```

All integration tests auto-skip with an explicit reason when their external
service (PostgreSQL, Redis, Docker, or Traefik) is unavailable.

## Frontend (`tsc`, `Vitest`, `vite build`, `Playwright`)

```powershell
cd frontend
npx tsc --noEmit
npx vitest run
npm run build
npm run test:e2e
```

See [`docs/interview-evidence/testing-summary.md`](interview-evidence/testing-summary.md)
for the exact categorized test breakdown without double-counting.
