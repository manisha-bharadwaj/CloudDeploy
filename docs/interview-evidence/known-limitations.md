# Known Limitations & Deferred Work

- **AWS intentionally skipped:** No S3, ECR, EC2, or IAM integration is implemented in this local standalone release.
- **Local HTTP only:** Local Traefik routes HTTP (`http://<hostname>:8081`). HTTPS requires a public domain and TLS certificates.
- **Windows Docker Desktop `fsnotify` sync:** Host bind mounts do not reliably emit Linux `inotify` events, so `docker-compose.yml` uses a 1-second inline POSIX `sh` sync loop (~1s route propagation delay locally).
- **Windows symlink test skip:** `test_local_docker_build_provider_rejects_symlink_dockerfile` skips on unprivileged Windows hosts (runs on Linux/CI or elevated Windows).
- **Hostile-workload boundary:** Standard Docker is not a complete sandbox for arbitrary untrusted code.
- **Single-process rate limiting & login throttling:** Process-local in-memory state; multi-worker deployments need shared Redis state.
- **GitHub webhook local reachability:** GitHub cannot reach `127.0.0.1` directly without an external tunnel; tested locally via signed HTTP requests in `test_github_webhooks.py`.
- **GitHub Actions cloud run:** `.github/workflows/ci.yml` is validated locally with PyYAML; cloud execution occurs when pushed to GitHub.
- **Automatic Dockerfile generation:** Intentionally excluded per Product Specification Section 6 (explicit Dockerfile-only builds).
