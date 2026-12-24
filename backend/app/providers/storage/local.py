"""Local filesystem implementation of the StorageProvider contract."""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from pathlib import Path, PurePosixPath

from app.providers.storage.base import (
    StorageError,
    StorageNotFoundError,
    StorageValidationError,
)

logger = logging.getLogger(__name__)

_SAFE_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_DRIVE_PREFIX_PATTERN = re.compile(r"^[A-Za-z]:")


def normalize_storage_key(key: str) -> str:
    """Validate and normalize a forward-slash object key."""
    if not key or "\x00" in key:
        raise StorageValidationError("Storage key must be a non-empty string.")
    if "\\" in key or _DRIVE_PREFIX_PATTERN.match(key) or key.startswith("/"):
        raise StorageValidationError("Storage key must be a relative POSIX path.")

    pure = PurePosixPath(key)
    if pure.is_absolute() or not pure.parts:
        raise StorageValidationError("Storage key must be a relative POSIX path.")

    for part in pure.parts:
        if part in ("", ".", "..") or not _SAFE_SEGMENT_PATTERN.match(part):
            raise StorageValidationError(f"Storage key segment '{part}' is not allowed.")

    return pure.as_posix()


class LocalStorageProvider:
    """Store uploaded source archives safely under a single local root directory."""

    def __init__(self, root_dir: Path | str) -> None:
        self._root = Path(root_dir).expanduser().resolve()

    @property
    def root_dir(self) -> Path:
        return self._root

    def _resolve_key(self, key: str) -> tuple[str, Path]:
        normalized = normalize_storage_key(key)
        candidate = self._root.joinpath(*normalized.split("/"))
        # Reject symlinked ancestors or targets that escape the storage root.
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self._root)
        except ValueError as error:
            raise StorageValidationError(
                "Resolved storage path escapes the configured storage root."
            ) from error
        if candidate.is_symlink():
            raise StorageValidationError("Storage path must not be a symbolic link.")
        return normalized, resolved

    def put_object(self, key: str, source_path: Path) -> str:
        src = Path(source_path)
        if not src.is_file():
            raise StorageValidationError("Source file does not exist or is not a file.")

        normalized, target = self._resolve_key(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Re-verify parent stays inside root after directory creation.
        try:
            target.parent.resolve().relative_to(self._root)
        except ValueError as error:
            raise StorageValidationError(
                "Storage parent directory escapes the configured storage root."
            ) from error

        fd, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=target.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as dst, src.open("rb") as reader:
                shutil.copyfileobj(reader, dst, length=1024 * 1024)
            os.replace(tmp_path, target)
        except OSError as error:
            tmp_path.unlink(missing_ok=True)
            raise StorageError(f"Failed to persist object '{normalized}': {error}") from error

        logger.info("Stored source archive", extra={"storage_key": normalized})
        return normalized

    def get_object(self, key: str, destination_path: Path) -> None:
        normalized, target = self._resolve_key(key)
        if not target.is_file():
            raise StorageNotFoundError(f"Stored object '{normalized}' was not found.")
        dst = Path(destination_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(target, dst)
        except OSError as error:
            raise StorageError(f"Failed to read object '{normalized}': {error}") from error

    def delete_object(self, key: str) -> None:
        normalized, target = self._resolve_key(key)
        if not target.exists():
            return
        try:
            target.unlink()
            logger.info("Deleted source archive", extra={"storage_key": normalized})
        except OSError as error:
            raise StorageError(f"Failed to delete object '{normalized}': {error}") from error

    def exists(self, key: str) -> bool:
        _, target = self._resolve_key(key)
        return target.is_file()
