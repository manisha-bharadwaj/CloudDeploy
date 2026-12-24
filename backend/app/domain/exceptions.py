"""Domain-level exceptions shared by application services."""

from __future__ import annotations


class AuthenticationError(Exception):
    """Raised when credentials or tokens cannot be validated."""


class RefreshTokenReuseError(AuthenticationError):
    """Raised when a refresh token that was already rotated is presented again."""


class EmailAlreadyRegisteredError(Exception):
    """Raised when a registration request reuses an existing email address."""


class ProjectNotFoundError(Exception):
    """Raised when a project does not exist or is not owned by the caller."""


class EnvironmentNotFoundError(Exception):
    """Raised when an environment does not exist or is not owned by the caller."""


class DuplicateProjectSlugError(Exception):
    """Raised when a project slug is already used by another project."""


class DuplicateProjectNameError(Exception):
    """Raised when a project name is already used by the same owner."""


class DuplicateEnvironmentNameError(Exception):
    """Raised when an environment name is already used inside the project."""


class InvalidProjectSlugError(Exception):
    """Raised when a project name or slug cannot produce a usable slug."""


class BuildNotFoundError(Exception):
    """Raised when a build does not exist or is not owned by the caller."""


class InvalidSourceArchiveError(Exception):
    """Raised when an uploaded source archive fails validation or extraction."""


class SourceArchiveTooLargeError(Exception):
    """Raised when an uploaded source archive exceeds the configured size limit."""


class DeploymentNotFoundError(Exception):
    """Raised when a deployment does not exist or is not owned by the caller."""


class DeploymentConflictError(Exception):
    """Raised when a deployment operation conflicts with current lifecycle state."""


class EnvironmentVariableNotFoundError(Exception):
    """Raised when an environment variable does not exist or is not owned by the caller."""


class DuplicateEnvironmentVariableError(Exception):
    """Raised when an environment variable key already exists in the environment."""


class SecretConfigurationError(Exception):
    """Raised when stored secrets cannot be encrypted or decrypted."""


class QuotaExceededError(Exception):
    """Raised when a user reaches a configured project or deployment quota."""


class ProjectDeprecatedError(Exception):
    """Raised when a mutating build/deploy action targets a deprecated project."""


class GitHubConnectionNotFoundError(Exception):
    """Raised when a project has no configured GitHub webhook connection."""


class WebhookVerificationError(Exception):
    """Raised when an incoming webhook signature or payload cannot be trusted."""
