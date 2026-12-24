# CloudDeploy Sample Applications

Both samples are single-container HTTP services compatible with CloudDeploy's
ZIP upload, Docker build, health-check, Traefik routing, and environment-variable
injection workflow.

## 1. `hello-alpine-http` (fast, zero-download local verification)

Uses the locally cached `alpine:3.20` base image and BusyBox `nc`.

- **Application port:** `8080`
- **Health check path:** `/health`
- **Optional env vars:** `APP_VERSION`, `APP_GREETING`, `APP_SECRET`
  (reports `secret_set=yes|no` without echoing the secret value)

**Package (PowerShell):**

```powershell
Compress-Archive -Path samples/hello-alpine-http/* -DestinationPath hello-alpine-http.zip -Force
```

**Package (macOS / Linux):**

```bash
cd samples/hello-alpine-http && zip -r ../../hello-alpine-http.zip .
```

## 2. `fastapi-hello` (Python / FastAPI reference app)

Standard Python 3.11 FastAPI + Uvicorn HTTP service.

- **Application port:** `8080`
- **Health check path:** `/health`
- **Optional env vars:** `APP_VERSION`, `APP_GREETING`, `APP_SECRET`
  (reports `secret_configured: true|false` without echoing the secret value)

**Package (PowerShell):**

```powershell
Compress-Archive -Path samples/fastapi-hello/* -DestinationPath fastapi-hello.zip -Force
```

**Package (macOS / Linux):**

```bash
cd samples/fastapi-hello && zip -r ../../fastapi-hello.zip .
```

## Deploy via CloudDeploy Dashboard

1. Sign in to `http://127.0.0.1:5173`.
2. Create a project with **Application port** `8080` and **Health check path** `/health`.
3. Add a `production` environment.
4. Optionally add environment variables (`APP_GREETING`, secret `APP_SECRET`).
5. Upload the packaged `.zip` under **Builds** and wait for the build to succeed.
6. Queue a deployment under **Deployments** and open the generated URL (HTTP only locally).
