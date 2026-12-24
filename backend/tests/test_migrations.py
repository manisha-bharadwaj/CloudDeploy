"""Verify that Alembic migrations are applied to the test database."""

from __future__ import annotations

import os
import pathlib
from urllib.parse import quote

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _connection_parts() -> tuple[str, str, str, str]:
    user = quote(os.environ.get("POSTGRES_USER", "clouddeploy"))
    password = quote(os.environ.get("POSTGRES_PASSWORD", ""))
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return user, password, host, port


def _dsn_for(database_name: str) -> str:
    user, password, host, port = _connection_parts()
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{database_name}"


def _admin_dsn() -> str:
    user, password, host, port = _connection_parts()
    return f"postgresql://{user}:{password}@{host}:{port}/postgres"


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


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


def test_upgrade_preserves_existing_authentication_data(test_database_url: str) -> None:
    """Upgrading from the previous revision must not lose existing rows.

    The check runs against a scratch database so that it cannot disturb the
    shared test database.
    """
    import psycopg
    from sqlalchemy import create_engine

    scratch_name = "clouddeploy_migration_check"
    connect_timeout = int(os.environ.get("PGCONNECT_TIMEOUT", "5"))
    admin_dsn = _admin_dsn()
    scratch_dsn = _dsn_for(scratch_name)

    with psycopg.connect(
        admin_dsn, autocommit=True, connect_timeout=connect_timeout
    ) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{scratch_name}"')
        connection.execute(f'CREATE DATABASE "{scratch_name}"')

    config = _alembic_config(scratch_dsn)
    scratch_engine = create_engine(
        scratch_dsn, connect_args={"connect_timeout": connect_timeout}
    )
    try:
        command.upgrade(config, "09311f48c781")
        with scratch_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, is_active) "
                    "VALUES (gen_random_uuid(), 'preserve@example.com', 'hash', true)"
                )
            )

        command.upgrade(config, "head")

        with scratch_engine.connect() as connection:
            email = connection.execute(
                text("SELECT email FROM users WHERE email = 'preserve@example.com'")
            ).scalar_one()
        tables = set(inspect(scratch_engine).get_table_names())

        assert email == "preserve@example.com"
        assert {
            "users",
            "projects",
            "environments",
            "builds",
            "deployments",
            "deployment_events",
            "domains",
            "health_checks",
            "metric_samples",
            "environment_variables",
            "audit_logs",
            "github_connections",
            "webhook_deliveries",
        }.issubset(tables)
    finally:
        scratch_engine.dispose()
        with psycopg.connect(
            admin_dsn, autocommit=True, connect_timeout=connect_timeout
        ) as connection:
            connection.execute(f'DROP DATABASE IF EXISTS "{scratch_name}"')


def test_project_and_environment_tables_exist(engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    assert {
        "projects",
        "environments",
        "builds",
        "deployments",
        "deployment_events",
        "domains",
        "health_checks",
        "metric_samples",
        "environment_variables",
        "audit_logs",
        "github_connections",
        "webhook_deliveries",
    }.issubset(tables)
