# ADR-003: Isolate Local and AWS Operations Behind Provider Adapters

- **Status:** Accepted
- **Date:** 2026-11-11

## Context

CloudDeploy must support local filesystem storage, local image handling, and Docker
routing now, and S3, ECR, EC2 Docker, and AWS logging later. These implementations
differ in APIs, credentials, identifiers, failure modes, and capabilities.

Embedding provider SDK calls in domain or API code would make the local workflow
depend on AWS concepts, duplicate branching logic, and prevent contract testing.

## Decision

Define separate, typed provider contracts for distinct responsibilities:
`StorageProvider`, `ImageRegistryProvider`, `BuildProvider`, `RuntimeProvider`,
`RoutingProvider`, `LogProvider`, `MetricsProvider`, and `SecretProvider`. Do not
create one broad cloud-provider interface.

- Provider adapters implement the contracts and translate SDK errors into documented
  platform exceptions.
- Application and domain code depend only on the contracts.
- Provider configuration selects each responsibility independently (for example
  `storage_provider`, `registry_provider`, `runtime_provider`, `routing_provider`).
- Each provider advertises capabilities explicitly so callers and the dashboard can
  hide unsupported operations.
- Every adapter must pass shared contract tests covering status mapping, safe
  retries, error mapping, and resource references.

Providers are introduced only in the phase that implements their feature. The local
implementations remain the default and must work without AWS credentials.

## Consequences

- The local workflow does not depend on AWS services or credentials.
- Adding a provider requires implementing and testing the relevant contracts.
- Additional interface and adapter code exists, justified by the required dual
  local/AWS support.
- Capability differences remain visible instead of being silently assumed.

## Alternatives considered

- **One unified cloud interface:** rejected because unrelated operations would force
  every provider to implement unsupported behavior.
- **Direct SDK usage in services:** rejected because it leaks infrastructure details
  into business logic and blocks contract testing.
