"""Session tokens and encryption of users' own AI keys."""

from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

SESSION_COOKIE = "sf_session"


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Only the SHA-256 of a session token is stored: a database leak yields no usable sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


class KeyBox:
    """Encrypts secrets at rest with a key derived from the server secret (HKDF-SHA256 -> Fernet)."""

    def __init__(self, server_secret: str) -> None:
        derived = HKDF(
            algorithm=hashes.SHA256(), length=32, salt=b"studyflow-byok-v1", info=b"user-ai-keys"
        ).derive(server_secret.encode())
        self._fernet = Fernet(base64.urlsafe_b64encode(derived))

    def seal(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def open(self, token: str) -> str | None:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken:
            return None


def key_hint(secret: str) -> str:
    return secret[-4:] if len(secret) >= 8 else "****"
