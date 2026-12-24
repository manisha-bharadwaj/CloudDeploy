# Networking & Generated URLs (Step 8)

CloudDeploy routes HTTP traffic to deployed containers through a local **Traefik
v3** reverse proxy using its watched file provider. No Docker socket is mounted
into Traefik or any deployed user container.

## Local architecture

- Static config: `infrastructure/local/traefik/traefik.yml`
- Dynamic route files (gitignored): `infrastructure/local/traefik/dynamic/*.yml`
- Bind-mount reload compatibility: `docker-compose.yml` mounts `./infrastructure/local/traefik/dynamic` read-only at `/etc/traefik/dynamic-src` and runs a 1-second POSIX `sh` sync loop into container-local `/etc/traefik/dynamic` (using `cmp -s` and atomic `mv -f` from `/etc/traefik/dynamic-tmp`) so Traefik's `fsnotify` file watcher reloads reliably on Windows/macOS Docker Desktop bind mounts without mounting the Docker socket.
- Shared bridge network: `clouddeploy-apps` (isolated from PostgreSQL & Redis on the default platform network)
- Proxy binding: `127.0.0.1:${TRAEFIK_HTTP_PORT:-8081}:80` (loopback only)
- Dashboard/insecure API: disabled (`api.dashboard: false`, `api.insecure: false`)
- Provider contract & adapter:
  - `backend/app/providers/routing/base.py` (`RoutingProvider`, hostname validation/generation)
  - `backend/app/providers/routing/traefik.py` (`TraefikFileRoutingProvider`)

## Generated hostname convention

- `production` environment: `<project_slug>.<ROUTING_BASE_DOMAIN>`
- Other environments: `<project_slug>-<environment>.<ROUTING_BASE_DOMAIN>`
- Default base domain: `apps.localhost`
- Labels longer than 63 characters receive a deterministic 6-character SHA-256 suffix.
- Route keys are strictly validated (`[a-zA-Z0-9._-]`, no `..`) and serialized as strict JSON inside `.yml` files (valid YAML 1.2 subset) to prevent YAML and Traefik rule injection.

## Local DNS / hosts-file setup

Modern browsers resolve `*.localhost` to `127.0.0.1` automatically. For tools or
OS resolvers that do not resolve `*.apps.localhost`, add entries to your hosts
file (Windows: `C:\Windows\System32\drivers\etc\hosts`, Linux/macOS:
`/etc/hosts`):

```text
127.0.0.1 portfolio.apps.localhost
127.0.0.1 portfolio-staging.apps.localhost
```

Then open `http://portfolio.apps.localhost:8081`.

## Security & HTTPS note

- **Local mode serves HTTP only.** Do not claim HTTPS is active locally.
- Enabling HTTPS requires a developer-owned public domain pointing to the host,
  open ports `80`/`443`, and a configured TLS certificate resolver (e.g., Let's
  Encrypt ACME) or externally supplied certificates.
- Deployed application containers do not expose host ports directly in normal
  operation and never receive the Docker socket.
