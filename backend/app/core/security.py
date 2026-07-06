import base64
import hashlib
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Optional

from app.core.config import get_settings
from cryptography.fernet import Fernet
from jose import JWTError, jwt
from pwdlib import PasswordHash

settings = get_settings()
pwd_hasher = PasswordHash.recommended()


@lru_cache
def _get_fernet() -> Fernet:
    """Build a Fernet cipher from a key deterministically derived from SECRET_KEY.

    The Fernet key must be 32 url-safe base64-encoded bytes; we derive it from a
    SHA-256 digest of the application secret so it is stable across restarts and
    requires no extra configuration.
    """
    digest = hashlib.sha256(settings.secret_key.encode()).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret (e.g. a user's Gemini API key) for storage at rest."""
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(token: str) -> str:
    """Decrypt a secret previously produced by ``encrypt_secret``."""
    return _get_fernet().decrypt(token.encode()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_hasher.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_hasher.hash(password)


def create_access_token(
    subject: str | int, expires_delta: Optional[timedelta] = None
) -> str:
    expire = datetime.now(UTC) + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode: dict[str, Any] = {"sub": str(subject), "exp": expire}
    encoded_jwt = jwt.encode(
        to_encode, settings.secret_key, algorithm=settings.jwt_algorithm
    )
    return encoded_jwt


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token, settings.secret_key, algorithms=[settings.jwt_algorithm]
        )
    except JWTError as exc:
        raise ValueError("Invalid token") from exc
