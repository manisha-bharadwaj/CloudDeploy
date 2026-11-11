# ADR-001: Modular Monolith Instead of Microservices

- **Status:** Accepted
- **Date:** 2026-11-11

## Context

CloudDeploy coordinates authentication, projects, environments, builds,
deployments, routing, logs, and monitoring. The mandatory scope is a bounded,
single-installation platform with one Docker host. The team and expected load are
small.

Microservices would add independent deployment units, network boundaries, service
discovery, distributed tracing, and cross-service consistency concerns. None of
these are required by the product specification, and they would increase
operational cost and failure surface for a learning-scale project.

## Decision

Build the backend as a modular monolith in one Python codebase, organized by domain
modules (auth, users, projects, environments, builds, deployments, logs, domains,
monitoring, GitHub, audit). Run the API and worker as separate processes from the
same codebase.

Module boundaries are enforced by dependency rules: API routes call application
services; application services depend on domain contracts; provider adapters
implement those contracts; repositories own database access.

## Consequences

- One repository and one backend codebase to test and release.
- API and worker processes can scale and restart independently without splitting the
  domain model.
- Module boundaries must be respected by discipline and review because the compiler
  does not enforce them.
- Extracting a service later remains possible if a genuine requirement appears, but
  is not planned.

## Alternatives considered

- **Microservices per domain:** rejected as premature complexity with no scoped
  requirement.
- **Single process for API and workers:** rejected because long-running builds and
  deployments must not block HTTP requests or share failure with the API.
