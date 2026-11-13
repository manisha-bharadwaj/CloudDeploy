"""Application configuration loaded from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ENV_FILE = _REPO_ROOT / ".env"
_VALID_ENVIRONMENTS = ("development", "test", "production")
_DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
_MIN_SECRET_KEY_LENGTH = 32
_MIN_TOKEN_EXPIRY_MINUTES = 1
_MIN_TOKEN_EXPIRY_DAYS = 1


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

    @property
    def secure_cookies(self) -> bool:
        """Cookies are marked Secure outside local development."""
        return self.environment == "production"


def _read_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except ValueError:
        raise RuntimeError("BACKEND_PORT must be an integer") from None
    if not 1 <= port <= 65535:
        raise RuntimeError("BACKEND_PORT must be between 1 and 65535")
    return port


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
    )
