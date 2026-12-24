# Environment Variables & Secrets at Rest (Step 10)

CloudDeploy encrypts all stored environment variable values at rest in
PostgreSQL using **Fernet** (`cryptography.fernet.MultiFernet`: AES-128-CBC +
HMAC-SHA256).

## Configuration

Set `ENCRYPTION_KEY` in the repository-root `.env` file. Generate a key with:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Startup validation rejects missing, placeholder (`change-me*`), or malformed
keys.

### Key Rotation

`ENCRYPTION_KEY` accepts comma-separated Fernet keys (newest first):

```text
ENCRYPTION_KEY=<new-key>,<previous-key>
```

New writes encrypt with the first key; reads can decrypt tokens created by any
key in the list.

## Security & Masking Rules

- Secret variables (`is_secret: true`, default) are **never** returned in API
  responses (`POST`, `PATCH`, or `GET`): `value` is always `null` and
  `masked_value` is always `••••••••`.
- Changing a secret variable to non-secret requires supplying a new value so a
  previously stored secret can never be revealed.
- Audit log entries record only variable `key`, `is_secret`, and metadata—never
  values.
- Valid keys match `^[A-Za-z_][A-Za-z0-9_]{0,127}$`; values are limited to 8192
  characters with no NUL bytes.
- Reserved/dangerous keys (`PATH`, `LD_PRELOAD`, `LD_LIBRARY_PATH`,
  `DOCKER_HOST`, `CD_PORT`, `CD_PATH`, `CD_TIMEOUT`, `IFS`, `ENV`, `BASH_ENV`)
  are rejected.

## Runtime Injection & Log Redaction

- On deployment execution, variables for the target environment are decrypted in
  the worker immediately before container creation and passed into the container
  environment (with `PORT` defaulted to the project's `application_port`).
- If decryption fails, the deployment transitions to `FAILED` with a generic,
  non-leaking error message.
- Secret values are passed as `extra_secrets` to `redact_build_logs` when
  serving build logs, runtime container logs, and error summaries so even
  unlabeled opaque secret strings are masked as `[REDACTED]`.
- Updating or deleting a variable takes effect on the **next** deployment.
