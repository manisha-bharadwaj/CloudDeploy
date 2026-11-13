"""Domain-level exceptions shared by application services."""

from __future__ import annotations


class AuthenticationError(Exception):
    """Raised when credentials or tokens cannot be validated."""


class RefreshTokenReuseError(AuthenticationError):
    """Raised when a refresh token that was already rotated is presented again."""


class EmailAlreadyRegisteredError(Exception):
    """Raised when a registration request reuses an existing email address."""
