"""V2 web security: Argon2id passwords, JWT access tokens, hashed
refresh tokens / API keys. No insecure defaults: without JWT_SECRET the
web auth API returns 503."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import Settings

_hasher = PasswordHasher()  # Argon2id defaults


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def password_policy_error(password: str) -> str | None:
    if len(password) < 10:
        return "Password must be at least 10 characters."
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Password must contain letters and digits."
    return None


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_refresh_token() -> tuple[str, str, str]:
    """Return (plaintext, hash, family_id). Only the hash is stored."""
    plain = secrets.token_urlsafe(48)
    return plain, sha256_hex(plain), str(uuid.uuid4())


def new_api_key() -> tuple[str, str, str]:
    """Return (plaintext shown once, prefix, hash)."""
    plain = "jax_" + secrets.token_urlsafe(32)
    return plain, plain[:12], sha256_hex(plain)


def create_access_token(settings: Settings, user) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id), "email": user.email, "role": user.role,
        "plan": user.plan, "type": "access",
        "iat": now, "exp": now + timedelta(minutes=settings.jwt_access_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(settings: Settings, token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
