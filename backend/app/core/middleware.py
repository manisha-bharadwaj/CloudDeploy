"""Pure ASGI security, request-size, request-ID, and rate-limit middleware.

Implemented as pure ASGI middleware (rather than BaseHTTPMiddleware) so SSE
streaming endpoints and multipart UploadFile streams are never buffered.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from app.core.config import get_settings
from app.core.rate_limit import get_api_rate_limiter

_BUILD_UPLOAD_PATH_RE = re.compile(r"^/api/v1/projects/[^/]+/builds/?$")
_DEPLOY_PATH_RE = re.compile(r"^/api/v1/projects/[^/]+/deployments/?$")
_ROLLBACK_PATH_RE = re.compile(r"^/api/v1/deployments/[^/]+/rollback/?$")
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024  # 1 MiB


def _get_header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    target = name.lower()
    for key, value in headers:
        if key.lower() == target:
            return value.decode("latin-1", errors="ignore")
    return None


def _client_ip(scope: dict[str, Any]) -> str:
    client = scope.get("client")
    if client and isinstance(client, (tuple, list)) and client[0]:
        return str(client[0])
    return "unknown"


def _is_sensitive_endpoint(method: str, path: str) -> bool:
    if method != "POST":
        return False
    normalized = path.rstrip("/")
    if normalized in ("/api/v1/auth/register", "/api/v1/auth/login"):
        return True
    return bool(
        _BUILD_UPLOAD_PATH_RE.match(path)
        or _DEPLOY_PATH_RE.match(path)
        or _ROLLBACK_PATH_RE.match(path)
    )


async def _send_json_error(
    send: Any,
    *,
    status_code: int,
    detail: str,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": headers,
        }
    )
    await send({"type": "http.response.body", "body": body})


class SecurityAndLimitsMiddleware:
    """Enforce request size limits, rate limits, request IDs, and security headers."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        method = str(scope.get("method", "GET")).upper()
        path = str(scope.get("path", ""))
        headers = list(scope.get("headers") or ())

        raw_request_id = _get_header(headers, b"x-request-id")
        if raw_request_id and _SAFE_REQUEST_ID_RE.match(raw_request_id.strip()):
            request_id = raw_request_id.strip()
        else:
            request_id = f"req_{uuid.uuid4().hex}"

        security_headers: list[tuple[bytes, bytes]] = [
            (b"x-request-id", request_id.encode("ascii")),
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
            (b"referrer-policy", b"no-referrer"),
        ]

        # Enforce request body size limits before reading the body.
        if method in ("POST", "PATCH", "PUT"):
            raw_content_length = _get_header(headers, b"content-length")
            if raw_content_length is not None:
                try:
                    content_length = int(raw_content_length.strip())
                except ValueError:
                    await _send_json_error(
                        send,
                        status_code=400,
                        detail="Invalid Content-Length header.",
                        extra_headers=security_headers,
                    )
                    return

                is_build_upload = method == "POST" and bool(_BUILD_UPLOAD_PATH_RE.match(path))
                max_bytes = (
                    settings.build_max_upload_bytes + _MULTIPART_OVERHEAD_BYTES
                    if is_build_upload
                    else settings.api_max_json_body_bytes
                )
                if content_length > max_bytes:
                    await _send_json_error(
                        send,
                        status_code=413,
                        detail="Request payload exceeds the maximum allowed size.",
                        extra_headers=security_headers,
                    )
                    return

        # Enforce rate limiting on API routes (skip /health and OPTIONS preflight).
        if path.startswith("/api/v1/") and method != "OPTIONS":
            limiter = get_api_rate_limiter()
            client = _client_ip(scope)
            if _is_sensitive_endpoint(method, path):
                allowed, retry_after = limiter.check_and_record(
                    "sensitive",
                    client,
                    limit=settings.api_sensitive_rate_limit_per_minute,
                )
            else:
                allowed, retry_after = limiter.check_and_record(
                    "general",
                    client,
                    limit=settings.api_rate_limit_per_minute,
                )
            if not allowed:
                await _send_json_error(
                    send,
                    status_code=429,
                    detail="Too many requests. Please slow down and try again shortly.",
                    extra_headers=[
                        *security_headers,
                        (b"retry-after", str(retry_after).encode("ascii")),
                    ],
                )
                return

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                existing = list(message.get("headers") or ())
                existing_names = {key.lower() for key, _ in existing}
                for key, value in security_headers:
                    if key.lower() not in existing_names:
                        existing.append((key, value))
                message = {**message, "headers": existing}
            await send(message)

        await self.app(scope, receive, send_with_headers)
