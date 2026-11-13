"""Tests for environment CRUD and ownership isolation."""

from __future__ import annotations

import pytest


def _project(client, headers, name="Portfolio"):
    response = client.post("/api/v1/projects", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_create_environment_returns_the_environment(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)

    response = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development", "description": "Local work"},
        headers=headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "development"
    assert body["description"] == "Local work"
    assert body["project_id"] == project_id


def test_list_environments_of_a_project(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    for name in ("development", "staging", "production"):
        response = client.post(
            f"/api/v1/projects/{project_id}/environments",
            json={"name": name},
            headers=headers,
        )
        assert response.status_code == 201

    response = client.get(f"/api/v1/projects/{project_id}/environments", headers=headers)

    assert response.status_code == 200
    assert [environment["name"] for environment in response.json()] == [
        "development",
        "staging",
        "production",
    ]


def test_duplicate_environment_name_is_rejected(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    first = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "staging"},
        headers=headers,
    )
    assert first.status_code == 201

    response = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "staging"},
        headers=headers,
    )

    assert response.status_code == 409
    assert "already exists" in response.json()["detail"].lower()


@pytest.mark.parametrize("name", ["dev", "PRODUCTION", "qa", ""])
def test_invalid_environment_name_is_rejected(client, register_user, name) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)

    response = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": name},
        headers=headers,
    )

    assert response.status_code == 422


def test_get_environment_returns_its_details(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()["id"]

    response = client.get(f"/api/v1/environments/{environment_id}", headers=headers)

    assert response.status_code == 200
    assert response.json()["name"] == "production"


def test_update_environment_changes_name_and_description(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development"},
        headers=headers,
    ).json()["id"]

    response = client.patch(
        f"/api/v1/environments/{environment_id}",
        json={"name": "staging", "description": "Pre-release"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "staging"
    assert body["description"] == "Pre-release"


def test_update_environment_to_an_existing_name_is_rejected(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development"},
        headers=headers,
    )
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "staging"},
        headers=headers,
    ).json()["id"]

    response = client.patch(
        f"/api/v1/environments/{environment_id}",
        json={"name": "development"},
        headers=headers,
    )

    assert response.status_code == 409


def test_delete_environment_removes_it(client, register_user) -> None:
    headers, _ = register_user()
    project_id = _project(client, headers)
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development"},
        headers=headers,
    ).json()["id"]

    response = client.delete(f"/api/v1/environments/{environment_id}", headers=headers)

    assert response.status_code == 204
    assert (
        client.get(f"/api/v1/environments/{environment_id}", headers=headers).status_code
        == 404
    )


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/api/v1/projects/00000000-0000-0000-0000-000000000000/environments"),
        ("post", "/api/v1/projects/00000000-0000-0000-0000-000000000000/environments"),
        ("get", "/api/v1/environments/00000000-0000-0000-0000-000000000000"),
        ("patch", "/api/v1/environments/00000000-0000-0000-0000-000000000000"),
        ("delete", "/api/v1/environments/00000000-0000-0000-0000-000000000000"),
    ],
)
def test_environment_endpoints_require_authentication(client, method, path) -> None:
    extra = {"json": {"name": "development"}} if method in {"post", "patch"} else {}
    response = getattr(client, method)(path, **extra)

    assert response.status_code == 401


def test_cross_user_environment_access_is_rejected(client, register_user) -> None:
    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    project_id = _project(client, owner_headers)
    environment_id = client.post(
        f"/api/v1/projects/{project_id}/environments",
        json={"name": "development"},
        headers=owner_headers,
    ).json()["id"]

    assert (
        client.get(f"/api/v1/environments/{environment_id}", headers=other_headers).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/environments/{environment_id}",
            json={"name": "production"},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/environments/{environment_id}", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/projects/{project_id}/environments", headers=other_headers
        ).status_code
        == 404
    )

    # The environment is unchanged for its owner.
    assert (
        client.get(f"/api/v1/environments/{environment_id}", headers=owner_headers).json()[
            "name"
        ]
        == "development"
    )
