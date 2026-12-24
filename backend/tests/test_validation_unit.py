"""Database-free unit tests for configuration, throttling, and validation rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.domain.exceptions import (
    DuplicateProjectNameError,
    DuplicateProjectSlugError,
)
from app.modules.auth.throttle import LoginThrottle, TooManyLoginAttemptsError
from app.modules.projects.schemas import ProjectCreate, ProjectUpdate
from app.modules.projects.service import _raise_project_conflict


@pytest.mark.parametrize(
    "secret",
    [
        "change-me-generate-a-random-secret-of-32-chars-or-more",
        "change-me-with-something-else-that-is-over-32-chars",
        "a" * 48,
        "too-short",
    ],
)
def test_insecure_auth_secret_key_is_rejected(monkeypatch, secret: str) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:5432/db")
    monkeypatch.setenv("AUTH_SECRET_KEY", secret)
    try:
        with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
            get_settings()
    finally:
        get_settings.cache_clear()


def test_strong_auth_secret_key_is_accepted(monkeypatch) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:5432/db")
    monkeypatch.setenv("AUTH_SECRET_KEY", "x9K2mP7qR4tW8yB1nC5vZ3hJ6fL0dS2g")
    try:
        settings = get_settings()
        assert settings.auth_secret_key == "x9K2mP7qR4tW8yB1nC5vZ3hJ6fL0dS2g"
    finally:
        get_settings.cache_clear()


def test_login_throttle_evicts_expired_entries_and_caps_size(monkeypatch) -> None:
    now = 100.0
    monkeypatch.setattr("app.modules.auth.throttle.time.monotonic", lambda: now)

    throttle = LoginThrottle(
        max_attempts=2, lockout_seconds=10, entry_ttl_seconds=30, max_entries=2
    )
    throttle.record_failure("user-1")
    throttle.record_failure("user-2")
    assert len(throttle._attempts) == 2

    # Adding a third key enforces max_entries.
    now = 101.0
    throttle.record_failure("user-3")
    assert len(throttle._attempts) == 2
    assert "user-1" not in throttle._attempts

    # After TTL passes, stale unlocked entries are evicted on next check.
    now = 200.0
    throttle.check("user-4")
    assert len(throttle._attempts) == 0


def test_login_throttle_locks_out_after_max_attempts(monkeypatch) -> None:
    now = 10.0
    monkeypatch.setattr("app.modules.auth.throttle.time.monotonic", lambda: now)

    throttle = LoginThrottle(max_attempts=2, lockout_seconds=30)
    throttle.record_failure("ip:user@example.com")
    throttle.check("ip:user@example.com")
    throttle.record_failure("ip:user@example.com")

    with pytest.raises(TooManyLoginAttemptsError):
        throttle.check("ip:user@example.com")

    now = 41.0
    throttle.check("ip:user@example.com")


@pytest.mark.parametrize("path", ["/../secret", "/health/../admin", "/.."])
def test_project_health_check_path_rejects_traversal(path: str) -> None:
    with pytest.raises(ValidationError):
        ProjectCreate(name="Demo", health_check_path=path)

    with pytest.raises(ValidationError):
        ProjectUpdate(health_check_path=path)


@pytest.mark.parametrize("path", ["/", "/health", "/api/v1/healthz", "/ready..now"])
def test_project_health_check_path_accepts_valid_paths(path: str) -> None:
    assert ProjectCreate(name="Demo", health_check_path=path).health_check_path == path


def test_raise_project_conflict_distinguishes_name_and_slug() -> None:
    name_err = IntegrityError(
        "UPDATE projects", {}, Exception('duplicate key value violates unique constraint "uq_projects_owner_name"')
    )
    slug_err = IntegrityError(
        "UPDATE projects", {}, Exception('duplicate key value violates unique constraint "ix_projects_slug"')
    )

    with pytest.raises(DuplicateProjectNameError):
        _raise_project_conflict(name_err)

    with pytest.raises(DuplicateProjectSlugError):
        _raise_project_conflict(slug_err)


@pytest.mark.parametrize(
    "payload",
    [
        {"name": None},
        {"application_port": None},
        {"health_check_path": None},
        {"runtime_provider": None},
    ],
)
def test_project_update_rejects_null_for_required_fields(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ProjectUpdate(**payload)


def test_project_update_allows_null_description() -> None:
    update = ProjectUpdate(description=None)
    assert update.description is None


def test_login_throttle_check_does_not_evict_active_entries(monkeypatch) -> None:
    now = 10.0
    monkeypatch.setattr("app.modules.auth.throttle.time.monotonic", lambda: now)

    throttle = LoginThrottle(
        max_attempts=1, lockout_seconds=30, entry_ttl_seconds=60, max_entries=1
    )
    throttle.record_failure("attacker")
    # Checking a different key must not evict the locked attacker.
    throttle.check("other-user")
    with pytest.raises(TooManyLoginAttemptsError):
        throttle.check("attacker")
