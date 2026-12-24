"""Provider-neutral contract for source archive and artifact storage.

This module intentionally avoids importing FastAPI, SQLAlchemy, Docker SDK,
boto3, or queue clients (see ADR-002 and ADR-003).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


class StorageError(Exception):
    """Base error raised by storage providers."""


class StorageNotFoundError(StorageError):
    """Raised when a requested storage object does not exist."""


class StorageValidationError(StorageError):
    """Raised when a storage key or local path fails safety validation."""


@runtime_checkable
class StorageProvider(Protocol):
    """Contract implemented by local filesystem and future S3 storage adapters."""

    def put_object(self, key: str, source_path: Path) -> str:
        """Persist a local file under ``key`` and return the normalized key."""
        ...

    def get_object(self, key: str, destination_path: Path) -> None:
        """Copy the stored object at ``key`` to ``destination_path``."""
        ...

    def delete_object(self, key: str) -> None:
        """Delete the stored object at ``key`` if it exists."""
        ...

    def exists(self, key: str) -> bool:
        """Return True when an object exists at ``key``."""
        ...
