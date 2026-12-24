"""Authenticated symmetric encryption at rest for environment variables.

Uses Fernet (AES-128-CBC + HMAC-SHA256) with MultiFernet key rotation support.
Keys are loaded exclusively from validated configuration and never hardcoded.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


class SecretEncryptionError(Exception):
    """Raised when secret encryption or decryption fails safely."""


def parse_fernet_keys(raw_value: str) -> tuple[bytes, ...]:
    """Parse and validate one or more comma-separated Fernet keys."""
    if not raw_value or not raw_value.strip():
        raise RuntimeError(
            "ENCRYPTION_KEY must be set to a valid Fernet key. "
            'Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
        )

    parts = [part.strip() for part in raw_value.split(",") if part.strip()]
    if not parts:
        raise RuntimeError("ENCRYPTION_KEY must contain at least one Fernet key.")

    validated: list[bytes] = []
    for part in parts:
        lower = part.lower()
        if lower.startswith("change-me") or lower in {"placeholder", "secret", "test"}:
            raise RuntimeError(
                "ENCRYPTION_KEY must not be a placeholder value."
            )
        key_bytes = part.encode("utf-8")
        try:
            Fernet(key_bytes)
        except Exception as error:
            raise RuntimeError(
                "ENCRYPTION_KEY contains an invalid Fernet key. "
                "Expected URL-safe base64-encoded 32-byte keys (comma-separated for rotation)."
            ) from error
        validated.append(key_bytes)

    return tuple(validated)


class SecretCipher:
    """Encrypts and decrypts secret values using MultiFernet."""

    def __init__(self, keys: tuple[bytes, ...]) -> None:
        if not keys:
            raise SecretEncryptionError("At least one encryption key is required.")
        try:
            self._fernet = MultiFernet([Fernet(key) for key in keys])
        except Exception as error:
            raise SecretEncryptionError("Encryption cipher initialization failed.") from error

    def encrypt(self, plaintext: str) -> str:
        """Encrypt a plaintext string into a base64 token string."""
        if not isinstance(plaintext, str):
            raise SecretEncryptionError("Secret value must be text.")
        try:
            return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
        except Exception as error:
            raise SecretEncryptionError("Failed to encrypt secret value.") from error

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt a stored token string back into plaintext."""
        if not ciphertext or not isinstance(ciphertext, str):
            raise SecretEncryptionError("Failed to decrypt stored secret.")
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, TypeError, ValueError, UnicodeError) as error:
            raise SecretEncryptionError("Failed to decrypt stored secret.") from error


@lru_cache
def _cached_cipher(keys: tuple[bytes, ...]) -> SecretCipher:
    return SecretCipher(keys)


def get_secret_cipher() -> SecretCipher:
    """Return the configured SecretCipher instance."""
    settings = get_settings()
    return _cached_cipher(settings.encryption_keys)
