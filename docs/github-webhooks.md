# GitHub Webhook Integration

CloudDeploy supports minimal, secure push-triggered deployments using the
existing Celery/Redis background pipeline and project build artifacts.

## API Endpoints

- `PUT /api/v1/projects/{project_id}/github` (Auth) — Configure or update repository (`owner/repo`), branch, target environment, and webhook secret (encrypted at rest via Fernet/`MultiFernet`; never returned in responses).
- `GET /api/v1/projects/{project_id}/github` (Auth) — Read configuration (`webhook_secret_configured: true`, `webhook_url_path`) and recent delivery records.
- `DELETE /api/v1/projects/{project_id}/github` (Auth) — Remove the webhook configuration.
- `POST /api/v1/webhooks/github/{project_id}` (Public, HMAC-SHA256 verified) — Receives GitHub webhook deliveries.

## Security Guarantees

1. **HMAC-SHA256 verification:** Validates `X-Hub-Signature-256` (`sha256=<hex>`) in constant time (`hmac.compare_digest`). Missing/invalid signatures return `401`.
2. **Replay & duplicate protection:** Requires `X-GitHub-Delivery` and enforces uniqueness in `webhook_deliveries.delivery_id`. Duplicates return `200 {"status": "duplicate"}` without creating another deployment.
3. **Strict repository & branch matching:** Only exact `repository.full_name` matches are accepted (`403` on mismatch). Pushes to non-configured branches are safely ignored (`200 {"status": "ignored", "reason": "branch_mismatch"}`).
4. **Event allow-listing:** Supports `ping` (`200 {"status": "pong"}`) and `push`. All other events return `200 {"status": "ignored", "reason": "unsupported_event"}`.
5. **No arbitrary code execution:** Never executes commands from webhook payloads; queues the project's latest succeeded build via `create_deployment(..., idempotency_key=f"gh:{delivery_id}")`.
6. **Enqueue failure safety:** If Celery/Redis is unreachable, marks both the deployment and delivery record as `failed` and returns `503`.
7. **Secret hygiene:** Webhook secrets are encrypted at rest and never logged or returned.

## Local Development Limitation

GitHub cannot deliver webhooks directly to `http://127.0.0.1:8000`. To test
safely without exposing your workstation:

- Use the automated HMAC-signed test suite (`backend/tests/test_github_webhooks.py`), or
- Send locally signed test requests to `POST /api/v1/webhooks/github/{project_id}`, or
- Only when intentionally testing live GitHub delivery, use a temporary authenticated tunnel scoped solely to that webhook path and revoke it immediately afterward.
