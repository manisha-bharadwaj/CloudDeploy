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
