# CloudDeploy Development Conventions

These conventions apply to all execution steps. They do not override the approved
architecture, product specification, or execution plan.

## Branching

- `main` is the stable, working branch. Direct feature work happens on branches.
- Use short-lived branches named `<type>/step-<n>-<short-slug>`, for example
  `feat/step-3-authentication` or `fix/step-5-container-stop`.
- Allowed types: `feat`, `fix`, `docs`, `test`, `chore`, `refactor`.
- Rebase or merge `main` before opening a pull request; keep history free of
  unrelated changes.

## Commits

- Use imperative, scoped messages: `<type>(<area>): <summary>`, for example
  `feat(auth): add refresh-token rotation`.
- One logical change per commit. Do not mix formatting-only changes with behavior
  changes.
- Never commit `.env` files, credentials, tokens, private keys, or generated
  artifacts.

## Pull requests

- State the execution step and objective being implemented.
- List files changed, tests run, and actual results.
- Call out deviations, known limitations, and follow-up work.
- Keep the PR within the current execution step. Future-step work is not allowed
  even if it seems convenient.
- A PR is ready for review only when the step's exit gate is met and no test failure
  is hidden.

## Scope discipline

- Implement the current execution-plan step only.
- Do not add technologies, services, or abstractions without a requirement in the
  approved documents.
- Do not create placeholder implementations that pretend to work.
- If the architecture conflicts with a real technical constraint, document the
  problem and wait for approval before changing the design.
- Add dependencies only when the current step needs them.

## Configuration and secrets

- Configuration is supplied through environment variables.
- `.env.example` contains placeholders only; real values live in an uncommitted
  `.env` file.
- No credentials, tokens, passwords, or account identifiers belong in source,
  fixtures, logs, or error messages.
- Validate required configuration at startup and fail fast.

## Code organization

- Keep API, application/domain logic, provider adapters, workers, and infrastructure
  separated as defined in the architecture.
- Domain code must not import FastAPI, SQLAlchemy, Docker SDK, boto3, or queue
  clients directly.
- Provider-specific behavior stays behind provider contracts.
- Follow the language's standard formatting and linting once tooling is introduced in
  the step that needs it.

## Testing

- Every behavior change includes tests appropriate to the current step.
- Keep unit tests fast and deterministic. Integration tests that need PostgreSQL,
  Redis, or Docker must be documented and skippable when those services are absent.
- A failing test caused by a change must be fixed, not ignored or deleted.
- Report actual test commands and results; never claim untested behavior works.

## Documentation and decisions

- Update `README.md` and the relevant guide when developer-facing behavior changes.
- Record architecture-level decisions as ADRs in `docs/decisions/` using
  `ADR-<nnn>-<slug>.md`. Each ADR states status, date, context, decision, and
  consequences.
- Supersede an ADR rather than rewriting accepted history.
