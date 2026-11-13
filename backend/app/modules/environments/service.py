"""Environment services: CRUD limited to environments of an owned project."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.exceptions import (
    DuplicateEnvironmentNameError,
    EnvironmentNotFoundError,
)
from app.infrastructure.database.models import Environment, Project


def create_environment(
    db: Session, project: Project, name: str, description: str | None
) -> Environment:
    """Create an environment inside a project."""
    existing = db.scalar(
        select(Environment).where(
            Environment.project_id == project.id, Environment.name == name
        )
    )
    if existing is not None:
        raise DuplicateEnvironmentNameError(
            f"Environment '{name}' already exists in this project"
        )

    environment = Environment(
        project_id=project.id, name=name, description=description
    )
    db.add(environment)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise DuplicateEnvironmentNameError(
            f"Environment '{name}' already exists in this project"
        ) from error
    db.refresh(environment)
    return environment


def list_environments(db: Session, project: Project) -> list[Environment]:
    """List the environments of a project."""
    return list(
        db.scalars(
            select(Environment)
            .where(Environment.project_id == project.id)
            .order_by(Environment.created_at)
        ).all()
    )


def get_environment_for_owner(
    db: Session, environment_id: UUID, owner_id: UUID
) -> Environment:
    """Return an environment that belongs to a project owned by the caller."""
    environment = db.scalar(
        select(Environment)
        .join(Project, Project.id == Environment.project_id)
        .where(Environment.id == environment_id, Project.owner_id == owner_id)
    )
    if environment is None:
        raise EnvironmentNotFoundError("Environment not found")
    return environment


def update_environment(
    db: Session,
    environment: Environment,
    name: str | None,
    description: str | None,
    description_provided: bool,
) -> Environment:
    """Apply an update to an environment."""
    if name is not None and name != environment.name:
        duplicate = db.scalar(
            select(Environment).where(
                Environment.project_id == environment.project_id,
                Environment.name == name,
                Environment.id != environment.id,
            )
        )
        if duplicate is not None:
            raise DuplicateEnvironmentNameError(
                f"Environment '{name}' already exists in this project"
            )
        environment.name = name

    if description_provided:
        environment.description = description

    db.add(environment)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise DuplicateEnvironmentNameError(
            "An environment with that name already exists in this project"
        ) from error
    db.refresh(environment)
    return environment


def delete_environment(db: Session, environment: Environment) -> None:
    """Delete an environment."""
    db.delete(environment)
    db.commit()
