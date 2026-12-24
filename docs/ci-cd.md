# CI/CD Pipeline (`.github/workflows/ci.yml`)

GitHub Actions automates validation on every push to `main` and every pull request.

## Jobs

1. **`backend-ci` (`ubuntu-latest`)**
   - Starts `postgres:16-alpine` and `redis:7-alpine` service containers with health checks.
   - Installs pinned `backend/requirements-dev.txt` with pip caching.
   - Byte-compiles `backend/app`, applies Alembic migrations to `head`, pulls `alpine:3.20`, and runs the complete Pytest suite (`pytest -v -rs --tb=short --junitxml=pytest-results.xml`).
   - Uploads `backend/pytest-results.xml` on failure.
2. **`frontend-ci` (`ubuntu-latest`)**
   - Uses Node.js 22 with npm caching and `npm ci`.
   - Runs `npx tsc --noEmit`, `npx vitest run`, and `npm run build`.
3. **`compose-and-e2e` (`ubuntu-latest`, depends on both jobs)**
   - Validates `docker compose config --quiet` using CI-only non-secret placeholders.
   - Migrates PostgreSQL to `head`, starts FastAPI + Vite, installs Playwright Chromium (`PW_CHANNEL=chromium`), runs `npx playwright test`, and uploads `frontend/test-results/` on failure.

## Security & Quality Practices

- Least-privilege token permissions (`contents: read`).
- Pinned action major versions (`actions/checkout@v4`, `actions/setup-python@v5`, `actions/setup-node@v4`, `actions/upload-artifact@v4`).
- Test-only CI secrets (never prints real credentials).
- Local verification: YAML syntax validated with PyYAML; cloud execution requires pushing to GitHub (`origin`: `https://github.com/manisha-bharadwaj/CloudDeploy-1.0.git`).
