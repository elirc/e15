from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from app.config import SESSION_TTL_DAYS
from app.db import utcnow


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 390000)
    return base64.b64encode(salt + digest).decode("ascii")


def verify_password(password: str, stored_hash: str) -> bool:
    decoded = base64.b64decode(stored_hash.encode("ascii"))
    salt, digest = decoded[:16], decoded[16:]
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 390000)
    return hmac.compare_digest(digest, candidate)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry():
    return utcnow() + timedelta(days=SESSION_TTL_DAYS)

