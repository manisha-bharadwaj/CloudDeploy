"""Tests for registration, login, tokens, and refresh-token rotation."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.infrastructure.database.models import RefreshToken, User

PASSWORD = "correct-horse-battery-staple"


def _register(client, email: str, password: str = PASSWORD):
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )


def _login(client, email: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_registration_returns_user_and_tokens(client) -> None:
    response = _register(client, "Person@Example.com")

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["expires_in"] > 0
    assert body["user"]["email"] == "person@example.com"
    assert "password" not in body["user"]
    assert client.cookies.get("clouddeploy_refresh")


def test_registration_stores_only_a_password_hash(client, db_session) -> None:
    _register(client, "person@example.com")

    user = db_session.scalar(select(User).where(User.email == "person@example.com"))
    assert user is not None
    assert user.password_hash != PASSWORD
    assert user.password_hash.startswith("$argon2")
    assert verify_password(PASSWORD, user.password_hash)


def test_duplicate_email_is_rejected(client) -> None:
    assert _register(client, "person@example.com").status_code == 201

    response = _register(client, "PERSON@example.com")

    assert response.status_code == 409
    assert "already registered" in response.json()["detail"].lower()


def test_short_password_is_rejected(client) -> None:
    response = _register(client, "person@example.com", password="short")

    assert response.status_code == 422


def test_login_succeeds_and_returns_access_token(client) -> None:
    _register(client, "person@example.com")

    response = _login(client, "person@example.com")

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert response.json()["user"]["email"] == "person@example.com"


def test_login_with_wrong_password_is_rejected(client) -> None:
    _register(client, "person@example.com")

    response = _login(client, "person@example.com", password="wrong-password")

    assert response.status_code == 401
    assert "incorrect" in response.json()["detail"].lower()


def test_login_with_unknown_email_is_rejected(client) -> None:
    response = _login(client, "nobody@example.com")

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_protected_endpoint_requires_a_token(client) -> None:
    response = client.get("/api/v1/users/me")

    assert response.status_code == 401


def test_protected_endpoint_returns_the_authenticated_user(client) -> None:
    registration = _register(client, "person@example.com")
    access_token = registration.json()["access_token"]

    response = client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {access_token}"}
    )

    assert response.status_code == 200
    assert response.json()["email"] == "person@example.com"


def test_protected_endpoint_ignores_client_supplied_user_id(client) -> None:
    first = _register(client, "first@example.com").json()
    second = _register(client, "second@example.com").json()

    response = client.get(
        "/api/v1/users/me",
        params={"user_id": second["user"]["id"]},
        headers={"Authorization": f"Bearer {first['access_token']}"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == first["user"]["id"]


def test_invalid_access_token_is_rejected(client) -> None:
    response = client.get(
        "/api/v1/users/me", headers={"Authorization": "Bearer not-a-real-token"}
    )

    assert response.status_code == 401


def test_expired_access_token_is_rejected(client) -> None:
    user = _register(client, "person@example.com").json()["user"]
    expired_token, _ = create_access_token(
        user["id"], expires_delta=timedelta(minutes=-1)
    )

    response = client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {expired_token}"}
    )

    assert response.status_code == 401


def test_refresh_rotates_the_token(client, db_session) -> None:
    _register(client, "person@example.com")
    _login(client, "person@example.com")
    original_cookie = client.cookies.get("clouddeploy_refresh")

    response = client.post("/api/v1/auth/refresh")

    assert response.status_code == 200
    rotated_cookie = client.cookies.get("clouddeploy_refresh")
    assert rotated_cookie
    assert rotated_cookie != original_cookie
    assert response.json()["access_token"]

    stored = db_session.scalars(select(RefreshToken)).all()
    # Registration and login each started a session; the rotation revoked the
    # token it replaced and issued a new one. The earlier registration session
    # stays valid because sessions are independent.
    assert len(stored) == 3
    assert sum(1 for token in stored if token.revoked_at is not None) == 1
    assert sum(1 for token in stored if token.revoked_at is None) == 2


def test_reusing_a_rotated_refresh_token_is_rejected(client) -> None:
    _register(client, "person@example.com")
    _login(client, "person@example.com")
    original_cookie = client.cookies.get("clouddeploy_refresh")

    assert client.post("/api/v1/auth/refresh").status_code == 200
    rotated_cookie = client.cookies.get("clouddeploy_refresh")

    client.cookies.clear()
    client.cookies.set("clouddeploy_refresh", original_cookie)
    reuse_response = client.post("/api/v1/auth/refresh")

    assert reuse_response.status_code == 401
    assert "reuse" in reuse_response.json()["detail"].lower()

    client.cookies.clear()
    client.cookies.set("clouddeploy_refresh", rotated_cookie)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_invalidates_the_refresh_token(client) -> None:
    _register(client, "person@example.com")
    _login(client, "person@example.com")

    logout_response = client.post("/api/v1/auth/logout")
    assert logout_response.status_code == 204

    refresh_response = client.post("/api/v1/auth/refresh")
    assert refresh_response.status_code == 401


def test_refresh_without_a_cookie_is_rejected(client) -> None:
    response = client.post("/api/v1/auth/refresh")

    assert response.status_code == 401


def test_password_change_revokes_existing_sessions(client) -> None:
    _register(client, "person@example.com")
    login_response = _login(client, "person@example.com")
    bearer = login_response.json()["access_token"]

    change_response = client.post(
        "/api/v1/users/me/password",
        json={"current_password": PASSWORD, "new_password": "another-strong-password"},
        headers={"Authorization": f"Bearer {bearer}"},
    )
    assert change_response.status_code == 204

    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert (
        _login(client, "person@example.com", password="another-strong-password").status_code
        == 200
    )
    assert _login(client, "person@example.com").status_code == 401


@pytest.mark.parametrize("password", ["short", "x" * 200])
def test_password_policy_is_enforced_on_registration(client, password: str) -> None:
    response = _register(client, "person@example.com", password=password)

    assert response.status_code == 422


def test_password_hashing_uses_argon2id_and_salt() -> None:
    first_hash = hash_password(PASSWORD)
    second_hash = hash_password(PASSWORD)

    assert first_hash != PASSWORD
    assert first_hash.startswith("$argon2id$")
    assert first_hash != second_hash
    assert verify_password(PASSWORD, first_hash)
    assert not verify_password("wrong-password", first_hash)
