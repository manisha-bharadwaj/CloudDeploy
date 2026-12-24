"""Application configuration loaded from environment variables."""

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ENV_FILE = _REPO_ROOT / ".env"
_DEFAULT_STORAGE_ROOT = _REPO_ROOT / "tmp" / "clouddeploy_storage"
_DEFAULT_TRAEFIK_DYNAMIC_DIR = _REPO_ROOT / "infrastructure" / "local" / "traefik" / "dynamic"
_DOMAIN_LABEL_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_VALID_ENVIRONMENTS = ("development", "test", "production")
_DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
_MIN_SECRET_KEY_LENGTH = 32
_INSECURE_SECRET_KEYS = frozenset(
    {
        "change-me-generate-a-random-secret-of-32-chars-or-more",
        "change-me-locally",
        "changeme",
        "secret",
        "development",
        "test",
    }
)
_MIN_TOKEN_EXPIRY_MINUTES = 1
_MIN_TOKEN_EXPIRY_DAYS = 1
_DEFAULT_MAX_UPLOAD_BYTES = 25_000_000  # 25 MB (exact decimal bytes)
_DEFAULT_BUILD_TIMEOUT_SECONDS = 600  # 10 minutes
_DEFAULT_MAX_EXTRACTED_BYTES = 100_000_000  # 100 MB (exact decimal bytes)
_DEFAULT_MAX_ARCHIVE_FILES = 10_000
_DEFAULT_MAX_ARCHIVE_DEPTH = 20
_DEFAULT_MAX_COMPRESSION_RATIO = 100
_DEFAULT_MAX_BUILD_LOG_BYTES = 512 * 1024  # 512 KiB
_DEFAULT_LOG_STREAM_MAX_BYTES = 5 * 1024 * 1024  # 5 MiB (5,242,880 bytes)
_DEFAULT_MAX_PROJECTS_PER_USER = 20
_DEFAULT_MAX_ACTIVE_DEPLOYMENTS_PER_USER = 10
_DEFAULT_MAX_IN_FLIGHT_DEPLOYMENTS_PER_USER = 3
_DEFAULT_REDIS_URL = "redis://127.0.0.1:6379/0"
_DEFAULT_CELERY_RESULT_BACKEND = "redis://127.0.0.1:6379/1"
_DEFAULT_DEPLOYMENT_MAX_RETRIES = 2
_DEFAULT_DEPLOYMENT_RETRY_BASE_SECONDS = 5
_DEFAULT_DEPLOYMENT_STALE_TIMEOUT_SECONDS = 900  # 15 minutes
_DEFAULT_ROUTING_BASE_DOMAIN = "apps.localhost"
_DEFAULT_TRAEFIK_HTTP_PORT = 8081
_DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS = 5
_DEFAULT_HEALTH_CHECK_STARTUP_ATTEMPTS = 10
_DEFAULT_HEALTH_CHECK_STARTUP_INTERVAL_SECONDS = 1
_DEFAULT_RETENTION_DAYS = 7
_DEFAULT_IMAGE_RETENTION_COUNT = 5
_DEFAULT_API_MAX_JSON_BODY_BYTES = 1024 * 1024  # 1 MiB
_DEFAULT_API_RATE_LIMIT_PER_MINUTE = 300
_DEFAULT_API_SENSITIVE_RATE_LIMIT_PER_MINUTE = 60
_DEFAULT_AUDIT_RETENTION_DAYS = 90


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for the API process."""

    app_name: str
    environment: str
    host: str
    port: int
    cors_allow_origins: tuple[str, ...]
    database_url: str
    auth_secret_key: str
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    login_max_attempts: int
    login_lockout_seconds: int
    refresh_cookie_name: str
    storage_local_root: Path
    build_max_upload_bytes: int
    build_timeout_seconds: int
    build_max_extracted_bytes: int
    build_max_files: int
    build_max_archive_depth: int
    build_max_compression_ratio: int
    build_max_log_bytes: int
    log_stream_max_bytes: int
    max_projects_per_user: int
    max_active_deployments_per_user: int
    max_in_flight_deployments_per_user: int
    redis_url: str
    celery_broker_url: str
    celery_result_backend: str
    deployment_max_retries: int
    deployment_retry_base_seconds: int
    deployment_stale_timeout_seconds: int
    routing_base_domain: str
    traefik_http_port: int
    traefik_dynamic_dir: Path
    health_check_timeout_seconds: int
    health_check_startup_attempts: int
    health_check_startup_interval_seconds: int
    retention_days: int
    image_retention_count: int
    encryption_keys: tuple[bytes, ...]
    api_max_json_body_bytes: int
    api_rate_limit_per_minute: int
    api_sensitive_rate_limit_per_minute: int
    audit_retention_days: int

    @property
    def secure_cookies(self) -> bool:
        """Cookies are marked Secure outside local development."""
        return self.environment == "production"


def _read_port(raw_value: str, name: str = "BACKEND_PORT") -> int:
    try:
        port = int(raw_value)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer") from None
    if not 1 <= port <= 65535:
        raise RuntimeError(f"{name} must be between 1 and 65535")
    return port


def _validate_base_domain(raw_value: str) -> str:
    domain = raw_value.strip().lower().rstrip(".")
    if not domain or len(domain) > 200 or "." not in domain:
        raise RuntimeError(
            "ROUTING_BASE_DOMAIN must be a valid DNS domain (e.g. apps.localhost)"
        )
    labels = domain.split(".")
    if not all(_DOMAIN_LABEL_PATTERN.match(label) for label in labels):
        raise RuntimeError(
            "ROUTING_BASE_DOMAIN labels must use lowercase letters, digits, and hyphens"
        )
    return domain


def _read_int(name: str, raw_value: str, minimum: int) -> int:
    try:
        value = int(raw_value)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer") from None
    if value < minimum:
        raise RuntimeError(f"{name} must be at least {minimum}")
    return value


@lru_cache
def get_settings() -> Settings:
    """Load and validate settings. Raises RuntimeError on invalid configuration."""
    load_dotenv(_ENV_FILE, override=False)

    environment = os.getenv("CLOUDDEPLOY_ENV", "development").strip().lower()
    if environment not in _VALID_ENVIRONMENTS:
        allowed = ", ".join(_VALID_ENVIRONMENTS)
        raise RuntimeError(f"CLOUDDEPLOY_ENV must be one of: {allowed}")

    host = os.getenv("BACKEND_HOST", "127.0.0.1").strip()
    if not host:
        raise RuntimeError("BACKEND_HOST must not be empty")

    port = _read_port(os.getenv("BACKEND_PORT", "8000"))

    raw_origins = os.getenv("CORS_ALLOW_ORIGINS", _DEFAULT_CORS_ORIGINS)
    origins = tuple(
        origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip()
    )
    if not origins:
        raise RuntimeError("CORS_ALLOW_ORIGINS must contain at least one origin")

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set")

    auth_secret_key = os.getenv("AUTH_SECRET_KEY", "").strip()
    if len(auth_secret_key) < _MIN_SECRET_KEY_LENGTH:
        raise RuntimeError(
            f"AUTH_SECRET_KEY must be set and contain at least {_MIN_SECRET_KEY_LENGTH} characters"
        )
    if (
        auth_secret_key.lower() in _INSECURE_SECRET_KEYS
        or auth_secret_key.lower().startswith("change-me")
        or len(set(auth_secret_key)) < 8
    ):
        raise RuntimeError(
            "AUTH_SECRET_KEY must not be a placeholder or low-entropy secret"
        )

    access_token_expire_minutes = _read_int(
        "AUTH_ACCESS_TOKEN_EXPIRE_MINUTES",
        os.getenv("AUTH_ACCESS_TOKEN_EXPIRE_MINUTES", "15"),
        _MIN_TOKEN_EXPIRY_MINUTES,
    )
    refresh_token_expire_days = _read_int(
        "AUTH_REFRESH_TOKEN_EXPIRE_DAYS",
        os.getenv("AUTH_REFRESH_TOKEN_EXPIRE_DAYS", "7"),
        _MIN_TOKEN_EXPIRY_DAYS,
    )
    login_max_attempts = _read_int(
        "AUTH_LOGIN_MAX_ATTEMPTS", os.getenv("AUTH_LOGIN_MAX_ATTEMPTS", "5"), 1
    )
    login_lockout_seconds = _read_int(
        "AUTH_LOGIN_LOCKOUT_SECONDS",
        os.getenv("AUTH_LOGIN_LOCKOUT_SECONDS", "300"),
        1,
    )

    raw_storage_root = os.getenv("STORAGE_LOCAL_ROOT", "").strip()
    storage_local_root = (
        Path(raw_storage_root).expanduser().resolve()
        if raw_storage_root
        else _DEFAULT_STORAGE_ROOT.resolve()
    )
    build_max_upload_bytes = _read_int(
        "BUILD_MAX_UPLOAD_BYTES",
        os.getenv("BUILD_MAX_UPLOAD_BYTES", str(_DEFAULT_MAX_UPLOAD_BYTES)),
        1,
    )
    build_timeout_seconds = _read_int(
        "BUILD_TIMEOUT_SECONDS",
        os.getenv("BUILD_TIMEOUT_SECONDS", str(_DEFAULT_BUILD_TIMEOUT_SECONDS)),
        1,
    )
    build_max_extracted_bytes = _read_int(
        "BUILD_MAX_EXTRACTED_BYTES",
        os.getenv("BUILD_MAX_EXTRACTED_BYTES", str(_DEFAULT_MAX_EXTRACTED_BYTES)),
        1,
    )
    build_max_files = _read_int(
        "BUILD_MAX_FILES",
        os.getenv("BUILD_MAX_FILES", str(_DEFAULT_MAX_ARCHIVE_FILES)),
        1,
    )
    build_max_archive_depth = _read_int(
        "BUILD_MAX_ARCHIVE_DEPTH",
        os.getenv("BUILD_MAX_ARCHIVE_DEPTH", str(_DEFAULT_MAX_ARCHIVE_DEPTH)),
        1,
    )
    build_max_compression_ratio = _read_int(
        "BUILD_MAX_COMPRESSION_RATIO",
        os.getenv("BUILD_MAX_COMPRESSION_RATIO", str(_DEFAULT_MAX_COMPRESSION_RATIO)),
        1,
    )
    build_max_log_bytes = _read_int(
        "BUILD_MAX_LOG_BYTES",
        os.getenv("BUILD_MAX_LOG_BYTES", str(_DEFAULT_MAX_BUILD_LOG_BYTES)),
        1024,
    )
    log_stream_max_bytes = _read_int(
        "LOG_STREAM_MAX_BYTES",
        os.getenv("LOG_STREAM_MAX_BYTES", str(_DEFAULT_LOG_STREAM_MAX_BYTES)),
        1024,
    )
    max_projects_per_user = _read_int(
        "MAX_PROJECTS_PER_USER",
        os.getenv("MAX_PROJECTS_PER_USER", str(_DEFAULT_MAX_PROJECTS_PER_USER)),
        1,
    )
    max_active_deployments_per_user = _read_int(
        "MAX_ACTIVE_DEPLOYMENTS_PER_USER",
        os.getenv(
            "MAX_ACTIVE_DEPLOYMENTS_PER_USER",
            str(_DEFAULT_MAX_ACTIVE_DEPLOYMENTS_PER_USER),
        ),
        1,
    )
    max_in_flight_deployments_per_user = _read_int(
        "MAX_IN_FLIGHT_DEPLOYMENTS_PER_USER",
        os.getenv(
            "MAX_IN_FLIGHT_DEPLOYMENTS_PER_USER",
            str(_DEFAULT_MAX_IN_FLIGHT_DEPLOYMENTS_PER_USER),
        ),
        1,
    )

    redis_url = os.getenv("REDIS_URL", _DEFAULT_REDIS_URL).strip() or _DEFAULT_REDIS_URL
    celery_broker_url = (
        os.getenv("CELERY_BROKER_URL", redis_url).strip() or redis_url
    )
    celery_result_backend = (
        os.getenv("CELERY_RESULT_BACKEND", _DEFAULT_CELERY_RESULT_BACKEND).strip()
        or _DEFAULT_CELERY_RESULT_BACKEND
    )
    deployment_max_retries = _read_int(
        "DEPLOYMENT_MAX_RETRIES",
        os.getenv("DEPLOYMENT_MAX_RETRIES", str(_DEFAULT_DEPLOYMENT_MAX_RETRIES)),
        0,
    )
    deployment_retry_base_seconds = _read_int(
        "DEPLOYMENT_RETRY_BASE_SECONDS",
        os.getenv(
            "DEPLOYMENT_RETRY_BASE_SECONDS",
            str(_DEFAULT_DEPLOYMENT_RETRY_BASE_SECONDS),
        ),
        1,
    )
    deployment_stale_timeout_seconds = _read_int(
        "DEPLOYMENT_STALE_TIMEOUT_SECONDS",
        os.getenv(
            "DEPLOYMENT_STALE_TIMEOUT_SECONDS",
            str(_DEFAULT_DEPLOYMENT_STALE_TIMEOUT_SECONDS),
        ),
        60,
    )

    routing_base_domain = _validate_base_domain(
        os.getenv("ROUTING_BASE_DOMAIN", _DEFAULT_ROUTING_BASE_DOMAIN)
    )
    traefik_http_port = _read_port(
        os.getenv("TRAEFIK_HTTP_PORT", str(_DEFAULT_TRAEFIK_HTTP_PORT)),
        name="TRAEFIK_HTTP_PORT",
    )
    raw_traefik_dir = os.getenv("TRAEFIK_DYNAMIC_DIR", "").strip()
    traefik_dynamic_dir = (
        Path(raw_traefik_dir).expanduser().resolve()
        if raw_traefik_dir
        else _DEFAULT_TRAEFIK_DYNAMIC_DIR.resolve()
    )
    health_check_timeout_seconds = _read_int(
        "HEALTH_CHECK_TIMEOUT_SECONDS",
        os.getenv(
            "HEALTH_CHECK_TIMEOUT_SECONDS",
            str(_DEFAULT_HEALTH_CHECK_TIMEOUT_SECONDS),
        ),
        1,
    )
    health_check_startup_attempts = _read_int(
        "HEALTH_CHECK_STARTUP_ATTEMPTS",
        os.getenv(
            "HEALTH_CHECK_STARTUP_ATTEMPTS",
            str(_DEFAULT_HEALTH_CHECK_STARTUP_ATTEMPTS),
        ),
        1,
    )
    health_check_startup_interval_seconds = _read_int(
        "HEALTH_CHECK_STARTUP_INTERVAL_SECONDS",
        os.getenv(
            "HEALTH_CHECK_STARTUP_INTERVAL_SECONDS",
            str(_DEFAULT_HEALTH_CHECK_STARTUP_INTERVAL_SECONDS),
        ),
        0,
    )
    retention_days = _read_int(
        "RETENTION_DAYS",
        os.getenv("RETENTION_DAYS", str(_DEFAULT_RETENTION_DAYS)),
        1,
    )
    image_retention_count = _read_int(
        "IMAGE_RETENTION_COUNT",
        os.getenv("IMAGE_RETENTION_COUNT", str(_DEFAULT_IMAGE_RETENTION_COUNT)),
        1,
    )

    from app.core.encryption import parse_fernet_keys

    encryption_keys = parse_fernet_keys(os.getenv("ENCRYPTION_KEY", ""))
    api_max_json_body_bytes = _read_int(
        "API_MAX_JSON_BODY_BYTES",
        os.getenv("API_MAX_JSON_BODY_BYTES", str(_DEFAULT_API_MAX_JSON_BODY_BYTES)),
        1024,
    )
    api_rate_limit_per_minute = _read_int(
        "API_RATE_LIMIT_PER_MINUTE",
        os.getenv("API_RATE_LIMIT_PER_MINUTE", str(_DEFAULT_API_RATE_LIMIT_PER_MINUTE)),
        1,
    )
    api_sensitive_rate_limit_per_minute = _read_int(
        "API_SENSITIVE_RATE_LIMIT_PER_MINUTE",
        os.getenv(
            "API_SENSITIVE_RATE_LIMIT_PER_MINUTE",
            str(_DEFAULT_API_SENSITIVE_RATE_LIMIT_PER_MINUTE),
        ),
        1,
    )
    audit_retention_days = _read_int(
        "AUDIT_RETENTION_DAYS",
        os.getenv("AUDIT_RETENTION_DAYS", str(_DEFAULT_AUDIT_RETENTION_DAYS)),
        1,
    )

    return Settings(
        app_name="CloudDeploy API",
        environment=environment,
        host=host,
        port=port,
        cors_allow_origins=origins,
        database_url=database_url,
        auth_secret_key=auth_secret_key,
        access_token_expire_minutes=access_token_expire_minutes,
        refresh_token_expire_days=refresh_token_expire_days,
        login_max_attempts=login_max_attempts,
        login_lockout_seconds=login_lockout_seconds,
        refresh_cookie_name="clouddeploy_refresh",
        storage_local_root=storage_local_root,
        build_max_upload_bytes=build_max_upload_bytes,
        build_timeout_seconds=build_timeout_seconds,
        build_max_extracted_bytes=build_max_extracted_bytes,
        build_max_files=build_max_files,
        build_max_archive_depth=build_max_archive_depth,
        build_max_compression_ratio=build_max_compression_ratio,
        build_max_log_bytes=build_max_log_bytes,
        log_stream_max_bytes=log_stream_max_bytes,
        max_projects_per_user=max_projects_per_user,
        max_active_deployments_per_user=max_active_deployments_per_user,
        max_in_flight_deployments_per_user=max_in_flight_deployments_per_user,
        redis_url=redis_url,
        celery_broker_url=celery_broker_url,
        celery_result_backend=celery_result_backend,
        deployment_max_retries=deployment_max_retries,
        deployment_retry_base_seconds=deployment_retry_base_seconds,
        deployment_stale_timeout_seconds=deployment_stale_timeout_seconds,
        routing_base_domain=routing_base_domain,
        traefik_http_port=traefik_http_port,
        traefik_dynamic_dir=traefik_dynamic_dir,
        health_check_timeout_seconds=health_check_timeout_seconds,
        health_check_startup_attempts=health_check_startup_attempts,
        health_check_startup_interval_seconds=health_check_startup_interval_seconds,
        retention_days=retention_days,
        image_retention_count=image_retention_count,
        encryption_keys=encryption_keys,
        api_max_json_body_bytes=api_max_json_body_bytes,
        api_rate_limit_per_minute=api_rate_limit_per_minute,
        api_sensitive_rate_limit_per_minute=api_sensitive_rate_limit_per_minute,
        audit_retention_days=audit_retention_days,
    )
