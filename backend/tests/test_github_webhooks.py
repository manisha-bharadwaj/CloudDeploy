"""Tests for secure GitHub webhook configuration and HMAC-verified deliveries."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.modules.builds.router import get_build_provider, get_storage_provider
from app.modules.deployments.router import get_deployment_enqueuer
from app.providers.build.base import BuildResult
from app.providers.storage.local import LocalStorageProvider

WEBHOOK_SECRET = "gh-webhook-secret-0123456789abcdef"


def _sign(body: bytes, secret: str = WEBHOOK_SECRET) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _make_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Dockerfile", b"FROM alpine:3.20\n")
    return buf.getvalue()


def _setup_project_with_build(client: TestClient, headers: dict, tmp_path: Path):
    storage = LocalStorageProvider(tmp_path / "storage")
    builder = MagicMock()
    builder.build_image.return_value = BuildResult(
        "clouddeploy/gh:b1", "sha256:gh1", None, 10, "ok\n"
    )
    client.app.dependency_overrides[get_storage_provider] = lambda: storage
    client.app.dependency_overrides[get_build_provider] = lambda: builder

    proj = client.post("/api/v1/projects", json={"name": "GH App"}, headers=headers).json()
    env = client.post(
        f"/api/v1/projects/{proj['id']}/environments",
        json={"name": "production"},
        headers=headers,
    ).json()
    build = client.post(
        f"/api/v1/projects/{proj['id']}/builds",
        files={"file": ("app.zip", _make_zip(), "application/zip")},
        headers=headers,
    ).json()
    return proj, env, build


def test_github_webhook_crud_signature_dedup_and_trigger(
    client: TestClient, register_user, tmp_path: Path
) -> None:
    enqueued: list[str] = []
    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: (
        lambda dep_id: (enqueued.append(dep_id), f"gh-task-{dep_id}")[1]
    )

    owner_headers, _ = register_user()
    other_headers, _ = register_user()
    proj, env, _ = _setup_project_with_build(client, owner_headers, tmp_path)

    # Configure GitHub connection; secret must never be returned.
    cfg = client.put(
        f"/api/v1/projects/{proj['id']}/github",
        json={
            "environment_id": env["id"],
            "repository_full_name": "octocat/hello-world",
            "branch": "main",
            "webhook_secret": WEBHOOK_SECRET,
            "is_active": True,
        },
        headers=owner_headers,
    )
    assert cfg.status_code == 200, cfg.text
    assert WEBHOOK_SECRET not in cfg.text
    assert cfg.json()["webhook_secret_configured"] is True

    # Cross-user access denied with 404.
    assert (
        client.get(f"/api/v1/projects/{proj['id']}/github", headers=other_headers).status_code
        == 404
    )

    webhook_url = f"/api/v1/webhooks/github/{proj['id']}"

    # Invalid / missing signature rejected with 401.
    ping_body = json.dumps({"repository": {"full_name": "octocat/hello-world"}}).encode()
    assert (
        client.post(
            webhook_url,
            content=ping_body,
            headers={"X-GitHub-Event": "ping", "X-GitHub-Delivery": "del-bad"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            webhook_url,
            content=ping_body,
            headers={
                "X-GitHub-Event": "ping",
                "X-GitHub-Delivery": "del-bad",
                "X-Hub-Signature-256": _sign(ping_body, "wrong-secret-0123456789"),
            },
        ).status_code
        == 401
    )

    # Valid ping returns pong.
    ping_resp = client.post(
        webhook_url,
        content=ping_body,
        headers={
            "X-GitHub-Event": "ping",
            "X-GitHub-Delivery": "del-ping-1",
            "X-Hub-Signature-256": _sign(ping_body),
            "Content-Type": "application/json",
        },
    )
    assert ping_resp.status_code == 200 and ping_resp.json()["status"] == "pong"

    # Unsupported event ignored.
    star_body = json.dumps({"repository": {"full_name": "octocat/hello-world"}}).encode()
    star_resp = client.post(
        webhook_url,
        content=star_body,
        headers={
            "X-GitHub-Event": "star",
            "X-GitHub-Delivery": "del-star-1",
            "X-Hub-Signature-256": _sign(star_body),
            "Content-Type": "application/json",
        },
    )
    assert star_resp.status_code == 200
    assert star_resp.json()["reason"] == "unsupported_event"

    # Wrong repository rejected with 403.
    wrong_repo = json.dumps(
        {"ref": "refs/heads/main", "repository": {"full_name": "evil/repo"}, "after": "abc"}
    ).encode()
    assert (
        client.post(
            webhook_url,
            content=wrong_repo,
            headers={
                "X-GitHub-Event": "push",
                "X-GitHub-Delivery": "del-evil-repo",
                "X-Hub-Signature-256": _sign(wrong_repo),
                "Content-Type": "application/json",
            },
        ).status_code
        == 403
    )

    # Non-matching branch ignored.
    other_branch = json.dumps(
        {
            "ref": "refs/heads/feature-x",
            "repository": {"full_name": "octocat/hello-world"},
            "after": "def",
        }
    ).encode()
    branch_resp = client.post(
        webhook_url,
        content=other_branch,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "del-branch-1",
            "X-Hub-Signature-256": _sign(other_branch),
            "Content-Type": "application/json",
        },
    )
    assert branch_resp.status_code == 200
    assert branch_resp.json()["reason"] == "branch_mismatch"

    # Valid push triggers deployment & records commit SHA.
    push_body = json.dumps(
        {
            "ref": "refs/heads/main",
            "repository": {"full_name": "octocat/hello-world"},
            "after": "1234567890abcdef",
        }
    ).encode()
    push_resp = client.post(
        webhook_url,
        content=push_body,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "del-push-1",
            "X-Hub-Signature-256": _sign(push_body),
            "Content-Type": "application/json",
        },
    )
    assert push_resp.status_code == 200, push_resp.text
    dep_id = push_resp.json()["deployment_id"]
    assert enqueued == [dep_id]

    events = client.get(f"/api/v1/deployments/{dep_id}/events", headers=owner_headers).json()
    assert any(
        e["event_type"] == "WEBHOOK_PUSH_RECEIVED"
        and e["event_metadata"]["commit_sha"] == "1234567890abcdef"
        for e in events
    )

    # Replay / duplicate delivery does NOT enqueue a second deployment.
    dup_resp = client.post(
        webhook_url,
        content=push_body,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "del-push-1",
            "X-Hub-Signature-256": _sign(push_body),
            "Content-Type": "application/json",
        },
    )
    assert dup_resp.status_code == 200 and dup_resp.json()["status"] == "duplicate"
    assert len(enqueued) == 1


def test_github_webhook_enqueue_failure_marks_deployment_and_delivery_failed(
    client: TestClient, register_user, tmp_path: Path
) -> None:
    def broken_enqueue(_dep_id: str) -> str:
        raise RuntimeError("redis down")

    client.app.dependency_overrides[get_deployment_enqueuer] = lambda: broken_enqueue
    headers, _ = register_user()
    proj, env, _ = _setup_project_with_build(client, headers, tmp_path)

    client.put(
        f"/api/v1/projects/{proj['id']}/github",
        json={
            "environment_id": env["id"],
            "repository_full_name": "octocat/hello-world",
            "branch": "main",
            "webhook_secret": WEBHOOK_SECRET,
        },
        headers=headers,
    )
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "repository": {"full_name": "octocat/hello-world"},
            "after": "deadbeef",
        }
    ).encode()
    resp = client.post(
        f"/api/v1/webhooks/github/{proj['id']}",
        content=body,
        headers={
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": "del-fail-1",
            "X-Hub-Signature-256": _sign(body),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 503
    deps = client.get(f"/api/v1/projects/{proj['id']}/deployments", headers=headers).json()
    assert deps[0]["status"] == "FAILED"
    conn = client.get(f"/api/v1/projects/{proj['id']}/github", headers=headers).json()
    assert conn["recent_deliveries"][0]["status"] == "failed"
