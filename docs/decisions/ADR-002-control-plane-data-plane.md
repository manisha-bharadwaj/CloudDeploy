# ADR-002: Separate the Control Plane from the Workload Runtime

- **Status:** Accepted
- **Date:** 2026-11-11

## Context

CloudDeploy must manage deployments locally and, later, on AWS infrastructure. The
control plane location and the workload runtime are independent choices: the
dashboard and API may run locally while managing a remote EC2 Docker host, or run on
AWS while managing a different runtime.

Providers expose different resource models. Local Docker returns a container ID;
an ECS or EC2-based runtime returns different identifiers. The control plane must not
assume Docker-specific identity or embed provider details in generic business state.

## Decision

Separate the control plane from the data plane:

- The **control plane** owns authentication, projects, configuration, deployment
  requests, desired state, scheduling, status, events, and dashboard APIs. It stores
  provider-neutral deployment state plus opaque, structured provider resource
  references.
- The **data plane** performs source validation, image builds, registry pushes,
  container lifecycle operations, health checks, log collection, and routing
  configuration.

Long-running work is executed by workers, not inside HTTP requests. Provider-specific
identifiers and metadata are persisted in a documented provider metadata field rather
than leaking into generic API responses.

## Consequences

- Deployment state remains portable across providers.
- The API stays responsive and returns a deployment ID promptly.
- Workers and providers can fail and be retried without corrupting desired state.
- A provider-neutral state machine and event history are required.
- Provider capability differences must be modeled explicitly instead of assumed.

## Alternatives considered

- **A single `deployment_mode` flag:** rejected because it conflates control-plane
  location with runtime choice.
- **Synchronous operations inside API requests:** rejected due to timeouts, duplicate
  work, and poor crash recovery.
