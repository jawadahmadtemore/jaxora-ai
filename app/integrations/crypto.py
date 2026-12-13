"""Fernet encryption for stored integration tokens (Stage 4).

Tokens are encrypted at rest with INTEGRATION_ENCRYPTION_KEY. Without a
valid key, connecting an integration fails honestly with 503 — tokens
are never stored in plaintext.
"""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class EncryptionNotConfigured(Exception):
    pass


def _fernet(settings) -> Fernet:
    key = (settings.integration_encryption_key or "").strip()
    if not key:
        raise EncryptionNotConfigured(
            "Integration token encryption is not configured: set "
            "INTEGRATION_ENCRYPTION_KEY (generate one with: python -c "
            "\"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\")")
    try:
        return Fernet(key.encode())
    except Exception as exc:
        raise EncryptionNotConfigured(
            f"INTEGRATION_ENCRYPTION_KEY is not a valid Fernet key: {exc}")


def encryption_configured(settings) -> bool:
    try:
        _fernet(settings)
        return True
    except EncryptionNotConfigured:
        return False


def encrypt_token(settings, plaintext: str) -> str:
    return _fernet(settings).encrypt(plaintext.encode()).decode()


def decrypt_token(settings, ciphertext: str) -> str:
    try:
        return _fernet(settings).decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise EncryptionNotConfigured(
            "Stored integration token cannot be decrypted (encryption "
            "key changed?). Disconnect and reconnect the integration.") from exc
