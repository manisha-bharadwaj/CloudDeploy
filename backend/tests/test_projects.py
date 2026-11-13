"""Tests for project CRUD and ownership isolation."""

from __future__ import annotations

import pytest


def _create_project(client, headers, **payload):
    body = {"name": "Portfolio", **payload}
    return client.post("/api/v1/projects", json=body, headers=headers)


def test_create_project_returns_the_created_project(client, register_user) -> None:
    headers, user = register_user()

    response = _create_project(client, headers)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Portfolio"
    assert body["slug"] == "portfolio"
    assert body["owner_id"] == user["id"]
    assert body["application_port"] == 8000
    assert body["health_check_path"] == "/health"
    assert body["runtime_provider"] == "docker"
    assert body["description"] is None


def test_create_project_uses_the_supplied_slug_and_settings(client, register_user) -> None:
    headers, _ = register_user()

    response = _create_project(
        client,
        headers,
        slug="my-app",
        description="Demo app",
        application_port=3000,
        health_check_path="/api/health",
        runtime_provider="ec2_docker",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["slug"] == "my-app"
    assert body["description"] == "Demo app"
    assert body["application_port"] == 3000
    assert body["health_check_path"] == "/api/health"
    assert body["runtime_provider"] == "ec2_docker"


def test_duplicate_project_slug_is_rejected(client, register_user) -> None:
    headers, _ = register_user()
    assert _create_project(client, headers, slug="shared").status_code == 201

    response = _create_project(client, headers, slug="shared", name="Another")

    assert response.status_code == 409
    assert "slug" in response.json()["detail"].lower()


def test_duplicate_project_name_is_rejected_for_the_same_owner(
    client, register_user
) -> None:
    headers, _ = register_user()
    assert _create_project(client, headers).status_code == 201

    response = _create_project(client, headers)

    assert response.status_code == 409
    assert "name" in response.json()["detail"].lower()


def test_two_users_cannot_use_the_same_project_slug(client, register_user) -> None:
    """Project slugs are unique across the installation because they become hostnames."""
    first_headers, _ = register_user()
    second_headers, _ = register_user()

    assert _create_project(client, first_headers).status_code == 201
    response = _create_project(client, second_headers)

    assert response.status_code == 409
    assert "slug" in response.json()["detail"].lower()


@pytest.mark.parametrize(
    "payload",
    [
        {"name": ""},
        {"name": "App", "application_port": 0},
        {"name": "App", "application_port": 70000},
        {"name": "App", "slug": "Not A Slug"},
        {"name": "App", "health_check_path": "health"},
        {"name": "App", "runtime_provider": "kubernetes"},
    ],
)
def test_invalid_project_input_is_rejected(client, register_user, payload) -> None:
    headers, _ = register_user()

    response = client.post("/api/v1/projects", json=payload, headers=headers)

    assert response.status_code == 422


def test_list_projects_returns_only_the_projects_of_the_caller(
    client, register_user
) -> None:
    headers, _ = register_user()
    other_headers, _ = register_user()
    assert _create_project(client, headers, name="Mine").status_code == 201
    assert _create_project(client, other_headers, name="Theirs").status_code == 201

    response = client.get("/api/v1/projects", headers=headers)

    assert response.status_code == 200
    names = [project["name"] for project in response.json()]
    assert names == ["Mine"]


def test_get_project_returns_detail_with_environments(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _create_project(client, headers).json()["id"]
    created = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development"},
        headers=headers,
    )
    assert created.status_code == 201

    response = client.get(f"/api/v1/projects/{project_id}", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == project_id
    assert [environment["name"] for environment in body["environments"]] == [
        "development"
    ]


def test_get_unknown_project_returns_404(client, register_user) -> None:
    headers, _ = register_user()

    response = client.get(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000", headers=headers
    )

    assert response.status_code == 404


def test_update_project_changes_the_stored_values(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _create_project(client, headers).json()["id"]

    response = client.patch(
        f"/api/v1/projects/{project_id}",
        json={"name": "Renamed", "application_port": 8080, "description": "Updated"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed"
    assert body["application_port"] == 8080
    assert body["description"] == "Updated"


def test_update_project_to_an_existing_slug_is_rejected(client, register_user) -> None:
    headers, _ = register_user()
    assert _create_project(client, headers, slug="taken").status_code == 201
    project_id = _create_project(client, headers, slug="free", name="Second").json()["id"]

    response = client.patch(
        f"/api/v1/projects/{project_id}", json={"slug": "taken"}, headers=headers
    )

    assert response.status_code == 409


def test_delete_project_removes_it_and_its_environments(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _create_project(client, headers).json()["id"]
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()["id"]

    response = client.delete(f"/api/v1/projects/{project_id}", headers=headers)

    assert response.status_code == 204
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers).status_code == 404
    assert (
        client.get(f"/api/v1/environments/{environment_id}", headers=headers).status_code
        == 404
    )


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/projects"),
        ("post", "/api/v1/projects"),
        ("get", "/api/v1/projects/00000000-0000-0000-0000-000000000000"),
        ("patch", "/api/v1/projects/00000000-0000-0000-0000-000000000000"),
        ("delete", "/api/v1/projects/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_project_endpoints_require_authentication(client, method, path) -> None:
    extra = {"json": {"name": "App"}} if method in {"post", "patch"} else {}
    response = getattr(client, method)(path, **extra)

    assert response.status_code == 401


def test_cross_user_project_access_is_rejected(client, register_user) -> None:
    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    project_id = _create_project(client, owner_headers).json()["id"]

    assert client.get(f"/api/v1/projects/{project_id}", headers=other_headers).status_code == 404
    assert (
        client.patch(
            f"/api/v1/projects/{project_id}", json={"name": "Hijacked"}, headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/projects/{project_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/environments", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/projects/{project_id}/environments",
            json={"name": "development"},
            headers=other_headers,
        ).status_code
        == 404
    )

    # The project is unchanged for its owner.
    assert (
        client.get(f"/api/v1/projects/{project_id}", headers=owner_headers).json()["name"]
        == "Portfolio"
    )
