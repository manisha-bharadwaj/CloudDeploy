"""Project services: CRUD limited to projects owned by the caller."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    DuplicateProjectNameError,
    DuplicateProjectSlugError,
    InvalidProjectSlugError,
    ProjectNotFoundError,
)
from app.infrastructure.database.models import Project
from app.modules.projects.schemas import ProjectCreate, ProjectUpdate, slugify


def create_project(
    db: Session, owner_id: UUID, payload: ProjectCreate
) -> Project:
    """Create a project owned by the given user."""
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
        raise DuplicateProjectSlugError(
            "A project with the same slug or name already exists"
        ) from error
    db.refresh(project)
    return project


def list_projects(db: Session, owner_id: UUID) -> list[Project]:
    """List the projects owned by the given user."""
    return list(
        db.scalars(
            select(Project)
            .where(Project.owner_id == owner_id)
            .order_by(Project.created_at)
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
        setattr(project, field, value)

    db.add(project)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise DuplicateProjectSlugError(
            "A project with the same slug or name already exists"
        ) from error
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
