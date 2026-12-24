"""Safe ZIP validation, extraction, and Dockerfile location helpers.

Treats every uploaded archive as untrusted input:
- Rejects corrupt/non-ZIP and encrypted archives.
- Rejects absolute POSIX paths, Windows drive/UNC paths, backslashes used for
  traversal, NUL bytes, and ``..`` segments (ZIP Slip).
- Rejects symbolic links and special Unix file modes (FIFOs, sockets, devices).
- Rejects duplicate normalized member names.
- Enforces file count, compression-ratio (zip bomb), and actual streamed
  decompressed byte limits (never trusts header sizes alone).
- Resolves every extracted path inside the workspace boundary.
- Always deletes temporary workspaces on exit (success or failure).
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterator

from app.domain.exceptions import InvalidSourceArchiveError

_DRIVE_PREFIX_PATTERN = re.compile(r"^[A-Za-z]:")
_READ_CHUNK_BYTES = 64 * 1024
_RATIO_CHECK_MIN_BYTES = 1024 * 1024  # 1 MiB
_FLAG_ENCRYPTED = 0x1
_ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


@dataclass(frozen=True)
class ArchiveLimits:
    """Resource caps enforced while validating and extracting a ZIP archive."""

    max_files: int = 10_000
    max_extracted_bytes: int = 100_000_000  # 100 MB (exact decimal bytes)
    max_compression_ratio: int = 100
    max_depth: int = 20
    reject_nested_archives: bool = True


@dataclass(frozen=True)
class ExtractedSource:
    """Validated build context extracted inside a temporary workspace."""

    workspace_dir: Path
    context_dir: Path
    dockerfile_rel_path: str
    file_count: int
    total_bytes: int


def sanitize_filename(filename: str | None) -> str:
    """Strip directory components and control characters from an uploaded name."""
    if not filename:
        return "source.zip"
    normalized = filename.replace("\\", "/").split("/")[-1].strip()
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", normalized)
    if not cleaned or cleaned in (".", ".."):
        return "source.zip"
    return cleaned[:255]


def normalize_dockerfile_path(raw_path: str | None) -> str:
    """Validate and normalize a relative Dockerfile path inside the build context."""
    value = (raw_path or "Dockerfile").strip()
    if not value or "\x00" in value:
        raise InvalidSourceArchiveError("Dockerfile path must not be empty.")
    if "\\" in value or _DRIVE_PREFIX_PATTERN.match(value) or value.startswith("/"):
        raise InvalidSourceArchiveError(
            "Dockerfile path must be a relative path inside the archive."
        )
    parts = PurePosixPath(value).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise InvalidSourceArchiveError(
            "Dockerfile path must not contain '.' or '..' segments."
        )
    return PurePosixPath(*parts).as_posix()


def _normalize_member_path(raw_name: str) -> tuple[str, bool]:
    """Return ``(normalized_posix_path, is_directory)`` or raise on unsafe paths."""
    if not raw_name or "\x00" in raw_name:
        raise InvalidSourceArchiveError("Archive contains an empty or invalid path.")
    if raw_name.startswith(("/", "\\")) or _DRIVE_PREFIX_PATTERN.match(raw_name):
        raise InvalidSourceArchiveError(
            f"Archive entry '{raw_name}' uses an absolute path, which is not allowed."
        )

    is_dir = raw_name.endswith(("/", "\\"))
    # Reject raw backslashes explicitly so Windows-style traversal cannot sneak past.
    if "\\" in raw_name:
        raise InvalidSourceArchiveError(
            f"Archive entry '{raw_name}' contains disallowed backslash separators."
        )

    raw_parts = raw_name.rstrip("/").split("/")
    cleaned_parts: list[str] = []
    for part in raw_parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise InvalidSourceArchiveError(
                f"Archive entry '{raw_name}' attempts path traversal ('..')."
            )
        if _DRIVE_PREFIX_PATTERN.match(part):
            raise InvalidSourceArchiveError(
                f"Archive entry '{raw_name}' contains a disallowed drive prefix."
            )
        cleaned_parts.append(part)

    if not cleaned_parts:
        return "", True
    return PurePosixPath(*cleaned_parts).as_posix(), is_dir


def _validate_member_mode(info: zipfile.ZipInfo, normalized_name: str) -> None:
    if info.flag_bits & _FLAG_ENCRYPTED:
        raise InvalidSourceArchiveError(
            f"Archive entry '{normalized_name}' is encrypted and cannot be extracted."
        )
    unix_mode = info.external_attr >> 16
    file_type = stat.S_IFMT(unix_mode)
    if file_type != 0 and file_type not in (stat.S_IFREG, stat.S_IFDIR):
        raise InvalidSourceArchiveError(
            f"Archive entry '{normalized_name}' uses an unsupported file type (e.g. symlink or device)."
        )


def _locate_context_and_dockerfile(
    workspace_dir: Path, dockerfile_rel_path: str
) -> tuple[Path, str]:
    workspace_resolved = workspace_dir.resolve()
    direct = (workspace_resolved / dockerfile_rel_path).resolve()
    try:
        direct.relative_to(workspace_resolved)
    except ValueError as error:
        raise InvalidSourceArchiveError(
            "Dockerfile path escapes the extraction workspace."
        ) from error
    if direct.is_file():
        if direct.stat().st_size == 0:
            raise InvalidSourceArchiveError(
                f"Dockerfile '{dockerfile_rel_path}' is empty."
            )
        return workspace_resolved, dockerfile_rel_path
    if direct.exists():
        raise InvalidSourceArchiveError(
            f"'{dockerfile_rel_path}' must be a regular file, not a directory."
        )

    # Support standard GitHub/ZIP archives that wrap the project in a single root folder.
    entries = [entry for entry in workspace_resolved.iterdir()]
    if len(entries) == 1 and entries[0].is_dir() and not entries[0].is_symlink():
        nested_context = entries[0].resolve()
        try:
            nested_context.relative_to(workspace_resolved)
        except ValueError as error:
            raise InvalidSourceArchiveError(
                "Build context escapes the extraction workspace."
            ) from error
        nested_dockerfile = (nested_context / dockerfile_rel_path).resolve()
        try:
            nested_dockerfile.relative_to(nested_context)
        except ValueError as error:
            raise InvalidSourceArchiveError(
                "Dockerfile path escapes the build context."
            ) from error
        if nested_dockerfile.is_file():
            if nested_dockerfile.stat().st_size == 0:
                raise InvalidSourceArchiveError(
                    f"Dockerfile '{dockerfile_rel_path}' is empty."
                )
            return nested_context, dockerfile_rel_path
        if nested_dockerfile.exists():
            raise InvalidSourceArchiveError(
                f"'{dockerfile_rel_path}' must be a regular file, not a directory."
            )

    raise InvalidSourceArchiveError(
        f"Dockerfile '{dockerfile_rel_path}' was not found in the uploaded archive."
    )


@contextmanager
def extract_source_archive(
    archive_path: Path,
    *,
    dockerfile_path: str = "Dockerfile",
    limits: ArchiveLimits | None = None,
) -> Iterator[ExtractedSource]:
    """Safely validate and extract ``archive_path`` into a temporary workspace.

    The temporary workspace is always deleted when exiting the context manager.
    """
    active_limits = limits or ArchiveLimits()
    normalized_dockerfile = normalize_dockerfile_path(dockerfile_path)

    src = Path(archive_path)
    if not src.is_file() or not zipfile.is_zipfile(src):
        raise InvalidSourceArchiveError("Uploaded file is not a valid ZIP archive.")

    workspace = Path(tempfile.mkdtemp(prefix="clouddeploy-build-")).resolve()
    try:
        try:
            zf_ctx = zipfile.ZipFile(src, mode="r")
        except (zipfile.BadZipFile, OSError) as error:
            raise InvalidSourceArchiveError(
                "Uploaded file is not a valid ZIP archive."
            ) from error

        with zf_ctx as archive:
            infos = archive.infolist()
            if not infos:
                raise InvalidSourceArchiveError("Uploaded ZIP archive is empty.")
            if len(infos) > active_limits.max_files:
                raise InvalidSourceArchiveError(
                    f"Archive contains too many entries (limit: {active_limits.max_files})."
                )

            seen_files_lower: set[str] = set()
            seen_dirs_lower: set[str] = set()
            declared_total = 0
            declared_compressed_total = 0
            extracted_files = 0
            extracted_bytes = 0

            # Pass 1: validate every header before writing anything to disk.
            validated_members: list[tuple[zipfile.ZipInfo, str, bool]] = []
            for info in infos:
                normalized_name, is_dir = _normalize_member_path(info.filename)
                if not normalized_name:
                    continue
                _validate_member_mode(info, normalized_name)
                is_dir = is_dir or info.is_dir()
                lowered = normalized_name.lower()

                # Track parent directories so file-vs-directory collisions fail fast.
                parts = lowered.split("/")
                if len(parts) > active_limits.max_depth:
                    raise InvalidSourceArchiveError(
                        f"Archive entry '{normalized_name}' exceeds maximum nesting depth ({active_limits.max_depth})."
                    )
                for depth in range(1, len(parts)):
                    ancestor = "/".join(parts[:depth])
                    if ancestor in seen_files_lower:
                        raise InvalidSourceArchiveError(
                            f"Archive entry '{normalized_name}' collides with existing file '{ancestor}'."
                        )
                    seen_dirs_lower.add(ancestor)

                if is_dir:
                    if lowered in seen_files_lower:
                        raise InvalidSourceArchiveError(
                            f"Archive directory '{normalized_name}' collides with an existing file."
                        )
                    seen_dirs_lower.add(lowered)
                else:
                    if lowered in seen_files_lower:
                        raise InvalidSourceArchiveError(
                            f"Archive contains duplicate entry '{normalized_name}'."
                        )
                    if lowered in seen_dirs_lower:
                        raise InvalidSourceArchiveError(
                            f"Archive entry '{normalized_name}' collides with an existing directory."
                        )
                    if active_limits.reject_nested_archives and lowered.endswith(".zip"):
                        raise InvalidSourceArchiveError(
                            f"Archive entry '{normalized_name}' is a nested ZIP archive, which is not allowed."
                        )
                    seen_files_lower.add(lowered)
                    declared_total += info.file_size
                    declared_compressed_total += max(0, info.compress_size)
                    if declared_total > active_limits.max_extracted_bytes:
                        raise InvalidSourceArchiveError(
                            "Archive exceeds the maximum allowed extracted size."
                        )
                    if info.file_size >= _RATIO_CHECK_MIN_BYTES:
                        if info.compress_size <= 0 or (
                            info.file_size / info.compress_size
                            > active_limits.max_compression_ratio
                        ):
                            raise InvalidSourceArchiveError(
                                f"Archive entry '{normalized_name}' exceeds the allowed compression ratio."
                            )
                validated_members.append((info, normalized_name, is_dir))

            if not seen_files_lower:
                raise InvalidSourceArchiveError(
                    "Uploaded ZIP archive contains no regular files."
                )
            if declared_total >= _RATIO_CHECK_MIN_BYTES and (
                declared_compressed_total <= 0
                or declared_total / declared_compressed_total
                > active_limits.max_compression_ratio
            ):
                raise InvalidSourceArchiveError(
                    "Archive exceeds the allowed overall compression ratio."
                )

            # Pass 2: extract safely with streamed byte-count enforcement.
            for info, normalized_name, is_dir in validated_members:
                target = (workspace / normalized_name).resolve(strict=False)
                try:
                    target.relative_to(workspace)
                except ValueError as error:
                    raise InvalidSourceArchiveError(
                        f"Archive entry '{normalized_name}' escapes the workspace."
                    ) from error

                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue

                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.parent.resolve().relative_to(workspace)
                except ValueError as error:
                    raise InvalidSourceArchiveError(
                        f"Archive entry '{normalized_name}' parent escapes the workspace."
                    ) from error

                written_for_entry = 0
                try:
                    with archive.open(info, mode="r") as member_stream, open(
                        target, "wb"
                    ) as output_file:
                        while True:
                            chunk = member_stream.read(_READ_CHUNK_BYTES)
                            if not chunk:
                                break
                            if (
                                active_limits.reject_nested_archives
                                and written_for_entry == 0
                                and chunk.startswith(_ZIP_MAGIC_PREFIXES)
                            ):
                                raise InvalidSourceArchiveError(
                                    f"Archive entry '{normalized_name}' appears to be a nested ZIP archive, which is not allowed."
                                )
                            written_for_entry += len(chunk)
                            extracted_bytes += len(chunk)
                            if extracted_bytes > active_limits.max_extracted_bytes:
                                raise InvalidSourceArchiveError(
                                    "Archive exceeds the maximum allowed extracted size."
                                )
                            if written_for_entry >= _RATIO_CHECK_MIN_BYTES:
                                if info.compress_size <= 0 or (
                                    written_for_entry / info.compress_size
                                    > active_limits.max_compression_ratio
                                ):
                                    raise InvalidSourceArchiveError(
                                        f"Archive entry '{normalized_name}' exceeds the allowed compression ratio."
                                    )
                            output_file.write(chunk)
                except (zipfile.BadZipFile, RuntimeError, OSError) as error:
                    if isinstance(error, InvalidSourceArchiveError):
                        raise
                    raise InvalidSourceArchiveError(
                        f"Failed to extract archive entry '{normalized_name}'."
                    ) from error

                extracted_files += 1

        context_dir, resolved_dockerfile = _locate_context_and_dockerfile(
            workspace, normalized_dockerfile
        )
        yield ExtractedSource(
            workspace_dir=workspace,
            context_dir=context_dir,
            dockerfile_rel_path=resolved_dockerfile,
            file_count=extracted_files,
            total_bytes=extracted_bytes,
        )
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
        # Double-check removal if read-only bits prevented cleanup on Windows.
        if workspace.exists():  # pragma: no cover - OS specific
            def _handle_readonly(func, path, _exc):
                os.chmod(path, stat.S_IWRITE)
                func(path)

            shutil.rmtree(workspace, onerror=_handle_readonly)
