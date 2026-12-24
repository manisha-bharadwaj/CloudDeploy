"""Build services: source archive persistence, validation, and Docker builds."""

from __future__ import annotations

import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    BuildNotFoundError,
    InvalidSourceArchiveError,
    SourceArchiveTooLargeError,
)
from app.infrastructure.database.models import Build, Project
from app.modules.builds.archive import (
    ArchiveLimits,
    extract_source_archive,
    normalize_dockerfile_path,
    sanitize_filename,
)
from app.providers.build.base import (
    BuildExecutionError,
    BuildProvider,
    BuildSpec,
    BuildTimeoutError,
    BuildUnavailableError,
    BuildValidationError,
    redact_build_logs,
)
from app.providers.storage.base import (
    StorageNotFoundError,
    StorageProvider,
)

logger = logging.getLogger(__name__)

DEFAULT_BUILD_LIST_LIMIT = 50
MAX_BUILD_LIST_LIMIT = 100
_UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MiB
_ERROR_SUMMARY_MAX_CHARS = 1000


def _truncate_error_summary(message: str) -> str:
    safe = redact_build_logs(message).strip()
    if len(safe) <= _ERROR_SUMMARY_MAX_CHARS:
        return safe
    return safe[: _ERROR_SUMMARY_MAX_CHARS - 3] + "..."


def _stream_upload_to_tempfile(
    upload_stream: BinaryIO,
    max_upload_bytes: int,
) -> tuple[Path, int]:
    """Copy an uploaded stream to a temp file while enforcing ``max_upload_bytes``."""
    fd, tmp_name = tempfile.mkstemp(prefix="clouddeploy-upload-", suffix=".zip")
    tmp_path = Path(tmp_name)
    total_bytes = 0
    try:
        with os.fdopen(fd, "wb") as target:
            while True:
                chunk = upload_stream.read(_UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_upload_bytes:
                    raise SourceArchiveTooLargeError(
                        f"Uploaded archive exceeds the maximum size of {max_upload_bytes} bytes."
                    )
                target.write(chunk)
        if total_bytes == 0:
            raise InvalidSourceArchiveError("Uploaded ZIP archive is empty.")
        return tmp_path, total_bytes
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _validate_upload_filename(filename: str | None) -> str:
    safe_name = sanitize_filename(filename)
    if not safe_name.lower().endswith(".zip"):
        raise InvalidSourceArchiveError("Uploaded source archive must be a .zip file.")
    return safe_name


def create_and_run_build(
    db: Session,
    *,
    project: Project,
    owner_id: UUID,
    filename: str | None,
    upload_stream: BinaryIO,
    dockerfile_path: str | None,
    storage: StorageProvider,
    builder: BuildProvider,
    max_upload_bytes: int,
    build_timeout_seconds: int,
    max_log_bytes: int,
    archive_limits: ArchiveLimits,
) -> Build:
    """Validate, store, extract, and build a Docker image for an uploaded ZIP.

    In Step 6 builds execute directly within the service call. Asynchronous
    worker orchestration via Celery/Redis is introduced in Step 7.
    """
    safe_filename = _validate_upload_filename(filename)
    normalized_dockerfile = normalize_dockerfile_path(dockerfile_path)

    tmp_archive, size_bytes = _stream_upload_to_tempfile(upload_stream, max_upload_bytes)
    source_id = f"src_{uuid.uuid4().hex}"
    storage_key = f"projects/{project.id}/sources/{source_id}.zip"
    build_id = uuid.uuid4()
    image_repository = f"clouddeploy/{project.slug}"
    image_tag = f"{image_repository}:build-{build_id.hex[:12]}"

    try:
        # Validate and extract before persisting to storage so rejected archives
        # never consume storage space or risk being orphaned.
        with extract_source_archive(
            tmp_archive,
            dockerfile_path=normalized_dockerfile,
            limits=archive_limits,
        ) as extracted:
            storage.put_object(storage_key, tmp_archive)
            build_persisted = False
            try:
                build = Build(
                    id=build_id,
                    project_id=project.id,
                    owner_id=owner_id,
                    source_id=source_id,
                    source_storage_key=storage_key,
                    source_filename=safe_filename,
                    source_size_bytes=size_bytes,
                    dockerfile_path=extracted.dockerfile_rel_path,
                    status="building",
                    image_repository=image_repository,
                    image_tag=image_tag,
                )
                db.add(build)
                db.commit()
                db.refresh(build)
                build_persisted = True
            except Exception:
                db.rollback()
                if not build_persisted:
                    try:
                        storage.delete_object(storage_key)
                    except Exception:
                        logger.warning(
                            "Failed to remove archive after DB error",
                            extra={"storage_key": storage_key},
                        )
                raise

            spec = BuildSpec(
                context_dir=extracted.context_dir,
                dockerfile_rel_path=extracted.dockerfile_rel_path,
                image_tag=image_tag,
                timeout_seconds=build_timeout_seconds,
                max_log_bytes=max_log_bytes,
                labels={
                    "clouddeploy.project_id": str(project.id),
                    "clouddeploy.build_id": str(build.id),
                    "clouddeploy.source_id": source_id,
                },
            )
            try:
                result = builder.build_image(spec)
            except BuildTimeoutError as error:
                build.status = "timed_out"
                build.duration_ms = error.duration_ms
                build.log_output = error.logs
                build.log_truncated = error.log_truncated
                build.error_summary = _truncate_error_summary(str(error))
                build.completed_at = datetime.now(timezone.utc)
                db.add(build)
                db.commit()
                db.refresh(build)
                return build
            except (BuildExecutionError, BuildValidationError, BuildUnavailableError) as error:
                build.status = "failed"
                build.duration_ms = getattr(error, "duration_ms", None)
                build.log_output = getattr(error, "logs", "") or None
                build.log_truncated = bool(getattr(error, "log_truncated", False))
                build.error_summary = _truncate_error_summary(str(error))
                build.completed_at = datetime.now(timezone.utc)
                db.add(build)
                db.commit()
                db.refresh(build)
                return build
            except Exception:
                # Never leave a build row stuck in "building" on unexpected errors.
                db.rollback()
                build.status = "failed"
                build.error_summary = "Unexpected internal error during image build."
                build.completed_at = datetime.now(timezone.utc)
                db.add(build)
                db.commit()
                raise

            build.status = "succeeded"
            build.image_id = result.image_id
            build.image_digest = result.image_digest
            build.duration_ms = result.duration_ms
            build.log_output = result.logs
            build.log_truncated = result.log_truncated
            build.error_summary = None
            build.completed_at = datetime.now(timezone.utc)
            db.add(build)
            db.commit()
            db.refresh(build)
            logger.info(
                "Build completed",
                extra={
                    "build_id": str(build.id),
                    "project_id": str(project.id),
                    "status": build.status,
                    "duration_ms": build.duration_ms,
                },
            )
            return build
    finally:
        tmp_archive.unlink(missing_ok=True)


def list_project_builds(
    db: Session,
    project_id: UUID,
    owner_id: UUID,
    *,
    limit: int = DEFAULT_BUILD_LIST_LIMIT,
    offset: int = 0,
) -> list[Build]:
    """List a bounded page of builds for an owned project."""
    bounded_limit = max(1, min(limit, MAX_BUILD_LIST_LIMIT))
    bounded_offset = max(0, offset)
    return list(
        db.scalars(
            select(Build)
            .where(Build.project_id == project_id, Build.owner_id == owner_id)
            .order_by(Build.created_at.desc(), Build.id.desc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
    )


def get_build(db: Session, build_id: UUID, owner_id: UUID) -> Build:
    """Return a build owned by the caller or raise BuildNotFoundError."""
    build = db.scalar(
        select(Build)
        .join(Project, Project.id == Build.project_id)
        .where(
            Build.id == build_id,
            Build.owner_id == owner_id,
            Project.owner_id == owner_id,
        )
    )
    if build is None:
        raise BuildNotFoundError("Build not found")
    return build


def delete_build(db: Session, build: Build, storage: StorageProvider) -> None:
    """Delete a build record and its stored source archive safely."""
    storage_key = build.source_storage_key
    db.delete(build)
    db.commit()
    try:
        storage.delete_object(storage_key)
    except StorageNotFoundError:
        return
    except Exception:
        logger.warning(
            "Failed to delete stored source archive after build deletion",
            extra={"storage_key": storage_key},
        )
        raise
