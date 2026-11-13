"""Verify that Alembic migrations are applied to the test database."""

from __future__ import annotations

import pathlib

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_migrations_are_applied_at_head(engine) -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    head_revision = ScriptDirectory.from_config(config).get_current_head()

    with engine.connect() as connection:
        applied_revision = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()

    assert applied_revision == head_revision


def test_expected_tables_exist(engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    assert {"users", "refresh_tokens", "alembic_version"}.issubset(tables)


def test_user_email_is_unique(engine) -> None:
    inspector = inspect(engine)
    unique_constraints = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("users")
    }
    indexes = {
        tuple(index["column_names"])
        for index in inspector.get_indexes("users")
        if index.get("unique")
    }

    assert ("email",) in unique_constraints or ("email",) in indexes
