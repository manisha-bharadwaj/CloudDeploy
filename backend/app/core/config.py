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


@dataclass(frozen=True)
class Settings:
    """Validated runtime settings for the API process."""

    app_name: str
    environment: str
    host: str
    port: int
    cors_allow_origins: tuple[str, ...]


def _read_port(raw_value: str) -> int:
    try:
        port = int(raw_value)
    except ValueError:
        raise RuntimeError("BACKEND_PORT must be an integer") from None
    if not 1 <= port <= 65535:
        raise RuntimeError("BACKEND_PORT must be between 1 and 65535")
    return port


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

    return Settings(
        app_name="CloudDeploy API",
        environment=environment,
        host=host,
        port=port,
        cors_allow_origins=origins,
    )
