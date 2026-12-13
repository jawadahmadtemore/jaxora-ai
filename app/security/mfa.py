"""TOTP MFA (Stage 5). Secret stored Fernet-encrypted with
INTEGRATION_ENCRYPTION_KEY; without that key MFA setup returns an
honest 503 — secrets are never stored in plaintext. Recovery codes are
shown once and stored only as SHA-256 hashes.
"""
from __future__ import annotations

import secrets

import pyotp

from app.integrations.crypto import (EncryptionNotConfigured, decrypt_token,
                                     encrypt_token, encryption_configured)
from app.security.web import sha256_hex

ISSUER = "JAXORA AI"


def mfa_configured(settings) -> bool:
    return encryption_configured(settings)


def new_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def verify_code(secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def encrypt_secret(settings, secret: str) -> str:
    return encrypt_token(settings, secret)  # raises EncryptionNotConfigured


def decrypt_secret(settings, ciphertext: str) -> str:
    return decrypt_token(settings, ciphertext)


def new_recovery_codes(count: int = 8) -> list[str]:
    return [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}"
            for _ in range(count)]


def hash_recovery_codes(codes: list[str]) -> str:
    return ",".join(sha256_hex(c.strip().lower()) for c in codes)


def consume_recovery_code(stored_hashes: str, code: str) -> str | None:
    """Return remaining hashes string if code matched, else None."""
    target = sha256_hex((code or "").strip().lower())
    hashes = [h for h in (stored_hashes or "").split(",") if h]
    if target not in hashes:
        return None
    hashes.remove(target)
    return ",".join(hashes)
