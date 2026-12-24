"""Build routes: authenticated source upload and build inspection."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.domain.exceptions import (
    BuildNotFoundError,
    InvalidSourceArchiveError,
    ProjectNotFoundError,
    SourceArchiveTooLargeError,
)
from app.infrastructure.database.models import User
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.builds.archive import ArchiveLimits
from app.modules.builds.schemas import BuildDetail, BuildSummary
from app.modules.builds.service import (
    create_and_run_build as create_and_run_build_service,
)
from app.modules.builds.service import delete_build as delete_build_service
from app.modules.builds.service import get_build as get_build_service
from app.modules.builds.service import (
    list_project_builds as list_project_builds_service,
)
from app.modules.projects.service import get_project as get_project_service
from app.providers.build.base import BuildProvider
from app.providers.build.docker import LocalDockerBuildProvider
from app.providers.storage.base import StorageError, StorageProvider
from app.providers.storage.local import LocalStorageProvider

router = APIRouter(prefix="/api/v1", tags=["builds"])


def get_storage_provider() -> StorageProvider:
    """Return the configured local storage provider."""
    settings = get_settings()
    return LocalStorageProvider(settings.storage_local_root)


def get_build_provider() -> BuildProvider:
    """Return the local Docker build provider."""
    return LocalDockerBuildProvider()


@router.post(
    "/projects/{project_id}/builds",
    response_model=BuildDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_build(
    project_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageProvider, Depends(get_storage_provider)],
    builder: Annotated[BuildProvider, Depends(get_build_provider)],
    file: Annotated[UploadFile, File(...)],
    dockerfile_path: Annotated[str, Form()] = "Dockerfile",
) -> BuildDetail:
    """Upload a source ZIP archive and build a Docker image for an owned project."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    if project.status == "deprecated":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot create builds for a deprecated project.",
        )

    settings = get_settings()
    limits = ArchiveLimits(
        max_files=settings.build_max_files,
        max_extracted_bytes=settings.build_max_extracted_bytes,
        max_compression_ratio=settings.build_max_compression_ratio,
        max_depth=settings.build_max_archive_depth,
    )
    try:
        build = create_and_run_build_service(
            db,
            project=project,
            owner_id=current_user.id,
            filename=file.filename,
            upload_stream=file.file,
            dockerfile_path=dockerfile_path,
            storage=storage,
            builder=builder,
            max_upload_bytes=settings.build_max_upload_bytes,
            build_timeout_seconds=settings.build_timeout_seconds,
            max_log_bytes=settings.build_max_log_bytes,
            archive_limits=limits,
        )
    except SourceArchiveTooLargeError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(error)
        ) from error
    except InvalidSourceArchiveError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error
    except StorageError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist source archive.",
        ) from error
    record_audit_event(
        db,
        user_id=current_user.id,
        action="build.created",
        resource_type="build",
        resource_id=str(build.id),
        ip_address=extract_client_ip(request),
        detail={"project_id": str(project.id), "status": build.status},
    )
    return BuildDetail.model_validate(build)


@router.get("/projects/{project_id}/builds", response_model=list[BuildSummary])
def list_builds(
    project_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[BuildSummary]:
    """List builds belonging to a project owned by the authenticated user."""
    try:
        project = get_project_service(db, project_id, current_user.id)
    except ProjectNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    builds = list_project_builds_service(
        db, project.id, current_user.id, limit=limit, offset=offset
    )
    return [BuildSummary.model_validate(build) for build in builds]


@router.get("/builds/{build_id}", response_model=BuildDetail)
def read_build(
    build_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BuildDetail:
    """Return one build owned by the authenticated user."""
    try:
        build = get_build_service(db, build_id, current_user.id)
    except BuildNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return BuildDetail.model_validate(build)


@router.delete("/builds/{build_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_build(
    build_id: UUID,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[StorageProvider, Depends(get_storage_provider)],
) -> Response:
    """Delete a build record and its stored source archive."""
    try:
        build = get_build_service(db, build_id, current_user.id)
    except BuildNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error

    project_id = str(build.project_id)
    try:
        delete_build_service(db, build, storage)
    except StorageError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Build record deleted, but archive cleanup failed.",
        ) from error
    record_audit_event(
        db,
        user_id=current_user.id,
        action="build.deleted",
        resource_type="build",
        resource_id=str(build_id),
        ip_address=extract_client_ip(request),
        detail={"project_id": project_id},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
