# Security Architecture & Hardening (Step 10)

## Implemented Controls

- **Authentication & Sessions:** Argon2id password hashing, HS256 JWT access
  tokens (15-min default), opaque SHA-256-hashed refresh tokens with rotation,
  reuse revocation, HttpOnly `SameSite=Lax` cookies, and password-change session
  revocation.
- **Authorization:** Every project, environment, environment variable, build,
  deployment, log, health, metric, route, and audit endpoint enforces ownership
  server-side (cross-user access returns `404`).
- **Environment Variable Protection:** Fernet (`MultiFernet`) encryption at
  rest, write-only secret APIs (`value: null`, `masked_value: ••••••••`),
  reserved-key rejection, and runtime/build log secret redaction.
- **Upload & Build Protections:** 100 MB default upload cap, ZIP Slip / path
  traversal / symlink / case-insensitive collision / compression-ratio ZIP bomb
  checks, Dockerfile boundary validation, `memory_limit` build cap, 10-min
  timeout with stream abort and partial image cleanup, and temporary workspace
  removal.
- **Container & Network Isolation:** Non-privileged containers,
  `no-new-privileges:true`, `cap_drop: ["ALL"]`, CPU/memory/PID caps, no swap
  overflow, zero host mounts, zero Docker socket mounts into user containers or
  Traefik, isolated `clouddeploy-apps` bridge network separate from PostgreSQL
  and Redis, and loopback-only published service ports (`127.0.0.1`).
- **Traefik Routing Hardening:** Strict hostname and route-key validation,
  JSON-subset YAML serialization to prevent YAML/rule injection, disabled
  dashboard/insecure API, and health-gated route activation.
- **API Hardening Middleware (Pure ASGI):** `X-Request-ID`,
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, JSON payload size limit (`413`), and bounded
  in-memory sliding-window rate limits (`429` + `Retry-After`) without buffering
  SSE or multipart uploads.
- **Audit Logging:** Security-sensitive operations (`auth.*`, `project.*`,
  `env_var.*`, `build.*`, `deployment.*`, `github.*`) persist sanitized
  metadata in `audit_logs` with 90-day retention cleanup.
- **Resource Quotas & Lifecycle Deprecation:** Per-user caps (20 active
  projects, 10 active deployments, 3 concurrent in-flight deployments) plus an
  explicit `POST /api/v1/projects/{id}/deprecate` lifecycle that stops running
  containers/routes while preserving history and blocking new mutations.
- **Bounded Live Log Streaming:** `GET /api/v1/deployments/{id}/logs/stream`
  enforces a hard **5 MiB (`5,242,880` B)** SSE byte budget, redacts secrets
  line-by-line, and closes runtime stream handles immediately on client
  disconnect.
- **GitHub Webhooks:** Constant-time HMAC-SHA256 signature verification
  (`X-Hub-Signature-256`), replay deduplication (`webhook_deliveries.delivery_id`),
  exact repository/branch validation, encrypted webhook secrets, and strict
  event allow-listing (`ping`, `push`).

## Explicit Limitations

- **Hostile-code isolation:** Standard Docker containers and standard Docker
  builds are **not** a complete sandbox for arbitrary hostile code. Stronger
  isolation (dedicated build hosts, rootless execution, gVisor, or microVMs)
  and strict egress controls are required before accepting untrusted public
  workloads.
- **Local HTTPS:** Local Traefik serves **HTTP only** (`http://<hostname>:8081`).
  HTTPS requires a developer-owned public domain and TLS certificate config.
- **Single-process limits:** Login throttling and API rate limiting are
  process-local; multi-worker deployments require shared state (e.g., Redis).
