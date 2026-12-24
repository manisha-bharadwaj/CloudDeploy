"""Project services: CRUD limited to projects owned by the caller."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    DuplicateProjectNameError,
    DuplicateProjectSlugError,
    InvalidProjectSlugError,
    ProjectNotFoundError,
    QuotaExceededError,
)
from app.infrastructure.database.models import Project
from app.modules.projects.schemas import ProjectCreate, ProjectUpdate, slugify


DEFAULT_PROJECT_LIST_LIMIT = 50
MAX_PROJECT_LIST_LIMIT = 100


def _raise_project_conflict(error: IntegrityError) -> None:
    """Translate a project IntegrityError into the matching domain conflict."""
    detail = str(getattr(error, "orig", error)).lower()
    if "uq_projects_owner_name" in detail or "owner_id, name" in detail:
        raise DuplicateProjectNameError(
            "You already have a project with that name"
        ) from error
    if "ix_projects_slug" in detail or "projects_slug" in detail or "slug" in detail:
        raise DuplicateProjectSlugError("That slug is already in use") from error
    raise error


def create_project(
    db: Session,
    owner_id: UUID,
    payload: ProjectCreate,
    *,
    max_projects_per_user: int | None = None,
) -> Project:
    """Create a project owned by the given user."""
    if max_projects_per_user is not None:
        active_count = db.scalar(
            select(func.count(Project.id)).where(
                Project.owner_id == owner_id,
                Project.status == "active",
            )
        ) or 0
        if active_count >= max_projects_per_user:
            raise QuotaExceededError(
                f"Active project quota reached (limit: {max_projects_per_user}). "
                "Deprecate or delete an existing project first."
            )

    slug = payload.slug or slugify(payload.name)
    if not slug:
        raise InvalidProjectSlugError(
            "Project name must contain at least one letter or digit"
        )

    if _name_exists(db, owner_id, payload.name):
        raise DuplicateProjectNameError(
            f"You already have a project named '{payload.name}'"
        )

    if _slug_exists(db, slug):
        raise DuplicateProjectSlugError(f"Slug '{slug}' is already in use")

    project = Project(
        owner_id=owner_id,
        name=payload.name,
        slug=slug,
        description=payload.description,
        application_port=payload.application_port,
        health_check_path=payload.health_check_path,
        runtime_provider=payload.runtime_provider,
    )
    db.add(project)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        _raise_project_conflict(error)
    db.refresh(project)
    return project


def list_projects(
    db: Session,
    owner_id: UUID,
    *,
    limit: int = DEFAULT_PROJECT_LIST_LIMIT,
    offset: int = 0,
) -> list[Project]:
    """List a bounded page of projects owned by the given user."""
    bounded_limit = max(1, min(limit, MAX_PROJECT_LIST_LIMIT))
    bounded_offset = max(0, offset)
    return list(
        db.scalars(
            select(Project)
            .where(Project.owner_id == owner_id)
            .order_by(Project.created_at, Project.id)
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
    )


def get_project(db: Session, project_id: UUID, owner_id: UUID) -> Project:
    """Return a project owned by the given user or raise ProjectNotFoundError."""
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    )
    if project is None:
        raise ProjectNotFoundError("Project not found")
    return project


def update_project(
    db: Session, project: Project, payload: ProjectUpdate
) -> Project:
    """Apply an update to a project."""
    changes = payload.model_dump(exclude_unset=True)

    if "slug" in changes and changes["slug"]:
        slug = changes["slug"]
        if slug != project.slug and _slug_exists(db, slug):
            raise DuplicateProjectSlugError(f"Slug '{slug}' is already in use")

    if "name" in changes and changes["name"]:
        name = changes["name"]
        if name != project.name and _name_exists(db, project.owner_id, name, project.id):
            raise DuplicateProjectNameError(
                f"You already have a project named '{name}'"
            )

    for field, value in changes.items():
        if field != "description" and value is None:
            continue
        setattr(project, field, value)

    db.add(project)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        _raise_project_conflict(error)
    db.refresh(project)
    return project


def deprecate_project(db: Session, project: Project) -> Project:
    """Mark a project deprecated while preserving all historical metadata."""
    if project.status == "deprecated":
        return project
    project.status = "deprecated"
    project.deprecated_at = datetime.now(timezone.utc)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def delete_project(db: Session, project: Project) -> None:
    """Delete a project and its environments."""
    db.delete(project)
    db.commit()


def _slug_exists(db: Session, slug: str) -> bool:
    return db.scalar(select(Project).where(Project.slug == slug)) is not None


def _name_exists(
    db: Session, owner_id: UUID, name: str, exclude_id: UUID | None = None
) -> bool:
    statement = select(Project).where(Project.owner_id == owner_id, Project.name == name)
    if exclude_id is not None:
        statement = statement.where(Project.id != exclude_id)
    return db.scalar(statement) is not None
