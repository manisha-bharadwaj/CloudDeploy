# Security Decisions & Trade-offs

- **No Docker socket in workloads or Traefik:** Traefik uses its watched file provider on an isolated `clouddeploy-apps` bridge network; user containers receive zero socket/host mounts.
- **Passwords & sessions:** Argon2id (`pwdlib`), HS256 JWT access tokens, SHA-256 hashed rotating refresh tokens with reuse revocation, HttpOnly `SameSite=Lax` cookies, password-change session invalidation.
- **Secrets at rest:** Fernet (`MultiFernet`) encryption for both `environment_variables` and `github_connections.encrypted_webhook_secret`, supporting zero-downtime key rotation. Secret values are write-only in APIs and redacted from build/runtime logs & streams (`extra_secrets`).
- **ZIP Slip & ZIP bomb defense:** 25 MB upload cap (`25,000,000` B), 100 MB extracted cap (`100,000,000` B), max depth 20, nested `.zip` rejection (extension + magic bytes), compression ratio checks, symlink/special-file rejection, case-insensitive collision checks, workspace cleanup in `finally`.
- **Webhook authenticity:** Constant-time HMAC-SHA256 (`X-Hub-Signature-256`), replay deduplication (`webhook_deliveries.delivery_id`), exact repo/branch matching, strict event allow-list.
- **Resource & API abuse controls:** Pure ASGI middleware (`413` JSON limit, `429` sliding-window rate limits, `X-Request-ID`, `nosniff`, `DENY`, `no-referrer`), user-level project/deployment quotas, container CPU/memory/PID caps.
- **Hostile-code caveat:** Standard Docker builds/containers are **not** a complete hostile-code sandbox. Public multi-tenant execution requires gVisor/Firecracker/dedicated rootless build hosts and strict network egress policies.
