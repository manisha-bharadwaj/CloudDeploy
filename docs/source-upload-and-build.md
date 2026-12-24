# Source Upload & Docker Build Engine (Step 6)

CloudDeploy accepts a `.zip` archive containing application source and a
`Dockerfile`, validates and extracts it safely into a temporary workspace, builds
a single Docker image, stores the result and bounded redacted logs in
PostgreSQL, and cleans up temporary files.

> **Scope note:** In Step 6, builds execute inside the build service call.
> Asynchronous worker orchestration with Celery/Redis is deferred to Step 7.

## Components

- Storage contract & local adapter:
  - `backend/app/providers/storage/base.py` (`StorageProvider`)
  - `backend/app/providers/storage/local.py` (`LocalStorageProvider`)
- Build contract & local Docker adapter:
  - `backend/app/providers/build/base.py` (`BuildProvider`, `BuildSpec`, `BuildResult`, `redact_build_logs`)
  - `backend/app/providers/build/docker.py` (`LocalDockerBuildProvider`)
- Safe ZIP validator & extractor:
  - `backend/app/modules/builds/archive.py`
- Database model & migration:
  - `Build` (`builds` table), Alembic revision `b4f8d2c1e9a3`
- API module:
  - `backend/app/modules/builds/` (`schemas.py`, `service.py`, `router.py`)
- Frontend UI:
  - `frontend/src/services/builds.ts`
  - `frontend/src/features/builds/ProjectBuildsSection.tsx`

## API Endpoints

All endpoints require authentication and enforce project/build ownership (`404`
for cross-user access).

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/projects/{project_id}/builds` | Multipart ZIP upload (`file`, optional `dockerfile_path`). Enforces upload size (`413`), ZIP safety (`400`), persists build result (`201`). |
| `GET` | `/api/v1/projects/{project_id}/builds` | Paginated build list (`limit` 1–100 default 50, `offset` >= 0). |
| `GET` | `/api/v1/builds/{build_id}` | Build detail including bounded, redacted `log_output`. |
| `DELETE` | `/api/v1/builds/{build_id}` | Deletes build record and stored source archive (`204`). |

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `STORAGE_LOCAL_ROOT` | `<repo>/tmp/clouddeploy_storage` | Directory for uploaded source archives. |
| `BUILD_MAX_UPLOAD_BYTES` | `25000000` (25 MB decimal) | Maximum ZIP upload size. |
| `BUILD_TIMEOUT_SECONDS` | `600` (10 min) | Maximum wall-clock duration per image build. |
| `BUILD_MAX_EXTRACTED_BYTES` | `100000000` (100 MB decimal) | Maximum total extracted size (header + streamed check). |
| `BUILD_MAX_FILES` | `10000` | Maximum archive entry count. |
| `BUILD_MAX_ARCHIVE_DEPTH` | `20` | Maximum directory nesting depth inside archives. |
| `BUILD_MAX_COMPRESSION_RATIO` | `100` | Zip-bomb ratio limit for entries >= 1 MiB. |
| `BUILD_MAX_LOG_BYTES` | `524288` (512 KiB) | Maximum captured build log output size. |

## Security Controls

- **Upload streaming:** streamed to a temporary file while counting bytes so oversized uploads abort before buffering the full payload.
- **Extension & signature checks:** rejects non-`.zip` filenames and non-ZIP/corrupt/encrypted archives.
- **ZIP Slip & path checks:** rejects `..`, absolute POSIX paths, Windows drive/UNC paths, raw backslashes, NUL bytes, and duplicate normalized paths.
- **Special file rejection:** rejects symbolic links, FIFOs, sockets, and device nodes.
- **Resource bounds:** enforces entry count, nesting depth (`20`), nested ZIP rejection (`.zip` extension + `PK\x03\x04`/`PK\x05\x06`/`PK\x07\x08` magic bytes), compression ratio, and actual streamed decompressed byte caps (`100,000,000` B).
- **Explicit Dockerfile only:** Automatic framework detection and generated Dockerfiles are intentionally excluded per Product Specification Section 6 so builds stay transparent and predictable.
- **Build context checks:** Dockerfile must be a non-empty regular file strictly inside the workspace (supports root or single top-level directory archives).
- **Cleanup:** temporary workspaces are always removed in `finally`; rejected archives are removed from local storage.
- **Secret redaction:** common secret patterns (`Authorization: Bearer`, `*PASSWORD*`, `*SECRET*`, `*TOKEN*`, `*API_KEY*`, AWS `AKIA...`, GitHub `gh*_...`) are redacted from build logs and error summaries.
- **Immutable image identity:** tags use `clouddeploy/{project_slug}:build-{id12}` and persist Docker `image_id` and `image_digest`.
- **Timeout & failure cleanup:** on build timeout, the active Docker HTTP stream and owned client are closed, the worker thread is joined briefly, and any partial/tagged image is removed best-effort. Partial images are also cleaned up on Docker build error events.
- **Extended secret redaction & line buffering:** `_BoundedLogBuffer` buffers trailing incomplete lines so secrets split across stream chunks are still caught; redacts Bearer/Basic auth headers, URL credentials, PEM private keys, `PASSWORD`/`PASSWD`/`SECRET`/`TOKEN`/`API_KEY`/`ACCESS_KEY`/`PRIVATE_KEY` assignments, AWS `AKIA...` keys, and GitHub `gh*_...` tokens.
- **Archive collision & overall ratio checks:** rejects case-insensitive duplicate member names, file-vs-directory collisions, and archives whose combined compression ratio exceeds `BUILD_MAX_COMPRESSION_RATIO`.
- **Build-option hardening:** passes `pull=False`, `use_config_proxy=False`, `rm=True`, `forcerm=True`, `timeout`, and `container_limits` (`memory` + `memswap`, default `512 MiB`). Rejects symlinked `Dockerfile` paths.
- **Upload/DB consistency:** validates and extracts archives *before* persisting to storage; cleans up stored archives if initial DB insert fails; marks builds `failed` with a generic error summary on unexpected exceptions so rows never stay stuck in `building`; enforces both `Build.owner_id` and `Project.owner_id` on single-build lookups.

## Build Isolation Limitation

A standard Docker build executes arbitrary commands inside `Dockerfile` `RUN`
instructions and is **not** a complete security boundary for hostile, untrusted
code. Production hostile-code isolation requires dedicated isolated build
workers (rootless Docker, gVisor, or microVMs) with restricted network egress
and no access to host credentials or the platform Docker socket.
