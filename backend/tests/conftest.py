"""Shared pytest fixtures.

Integration tests run against a dedicated PostgreSQL database so that
development data is never modified. The test database is created on demand and
migrated with Alembic, which also verifies that migrations apply cleanly.
"""

from __future__ import annotations

import os
import pathlib
from urllib.parse import quote

import pytest
from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent

load_dotenv(REPO_ROOT / ".env", override=False)

# Test-only signing and encryption keys. Set before app modules are imported
# so startup configuration validation succeeds.
os.environ.setdefault("AUTH_SECRET_KEY", "test-only-auth-secret-key-0123456789abcdef")
os.environ.setdefault("ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")

TEST_DATABASE_NAME = os.environ.get("TEST_DATABASE_NAME", "clouddeploy_test")
DEV_DATABASE_NAME = os.environ.get("POSTGRES_DB", "clouddeploy")
POSTGRES_CONNECT_TIMEOUT = int(os.environ.get("PGCONNECT_TIMEOUT", "5"))


def _assert_isolated_test_database() -> None:
    if TEST_DATABASE_NAME == DEV_DATABASE_NAME:
        raise RuntimeError(
            "TEST_DATABASE_NAME must differ from POSTGRES_DB so tests cannot "
            "modify development data."
        )


def _admin_url() -> str:
    user = quote(os.environ.get("POSTGRES_USER", "clouddeploy"))
    password = quote(os.environ.get("POSTGRES_PASSWORD", ""))
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return f"postgresql://{user}:{password}@{host}:{port}/postgres"


def _test_url() -> str:
    user = quote(os.environ.get("POSTGRES_USER", "clouddeploy"))
    password = quote(os.environ.get("POSTGRES_PASSWORD", ""))
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{TEST_DATABASE_NAME}"


def _ensure_test_database() -> None:
    import psycopg

    _assert_isolated_test_database()
    with psycopg.connect(
        _admin_url(), autocommit=True, connect_timeout=POSTGRES_CONNECT_TIMEOUT
    ) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DATABASE_NAME,)
        ).fetchone()
        if not exists:
            connection.execute(f'CREATE DATABASE "{TEST_DATABASE_NAME}"')


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Return the test database URL, skipping the test when PostgreSQL is absent."""
    _assert_isolated_test_database()
    try:
        _ensure_test_database()
    except Exception as error:  # pragma: no cover - environment dependent
        pytest.skip(f"PostgreSQL is not available for integration tests: {error}")
    return _test_url()


@pytest.fixture(scope="session")
def migrated_database(test_database_url: str) -> str:
    """Apply all Alembic migrations to the test database."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", test_database_url.replace("%", "%%"))
    command.upgrade(config, "head")
    return test_database_url


@pytest.fixture(scope="session")
def engine(migrated_database: str) -> Engine:
    """Engine bound to the migrated test database."""
    return create_engine(
        migrated_database,
        pool_pre_ping=True,
        connect_args={"connect_timeout": POSTGRES_CONNECT_TIMEOUT},
    )


@pytest.fixture
def clean_tables(engine: Engine):
    """Remove rows created by a test so DB-backed tests stay independent."""
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE users, refresh_tokens, audit_logs RESTART IDENTITY CASCADE")
        )
    yield


@pytest.fixture
def db_session(engine: Engine, clean_tables):
    """Session bound to the test database."""
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def register_user(client):
    """Return a helper that registers a user and yields its auth headers."""
    import uuid

    def _register(email: str | None = None, password: str = "correct-horse-battery-staple"):
        address = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        response = client.post(
            "/api/v1/auth/register", json={"email": address, "password": password}
        )
        assert response.status_code == 201, response.text
        body = response.json()
        return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]

    return _register


@pytest.fixture
def client(engine: Engine, clean_tables):
    """FastAPI test client wired to the test database."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.core.rate_limit import get_api_rate_limiter
    from app.infrastructure.database.session import get_db
    from app.main import app

    get_api_rate_limiter().reset()
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_api_rate_limiter().reset()
