import base64
import hashlib
import logging
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Optional

from app.core.config import get_settings
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from pwdlib import PasswordHash

logger = logging.getLogger(__name__)

settings = get_settings()
pwd_hasher = PasswordHash.recommended()


@lru_cache
def _get_fernet() -> Fernet:
    """Build the Fernet cipher used to encrypt secrets (e.g. Gemini keys) at rest.

    Prefers a dedicated ``ENCRYPTION_KEY`` (a 32-byte url-safe base64 Fernet key,
    generated via ``Fernet.generate_key()``) so the encryption key is independent
    of the JWT-signing ``SECRET_KEY``. If ``ENCRYPTION_KEY`` is unset we fall back
    to deriving a key from ``SECRET_KEY`` (SHA-256 -> urlsafe-b64) as before, but
    log a loud warning: that fallback is for development only.
    """
    configured = settings.encryption_key
    if configured:
        try:
            # A valid Fernet key is 32 url-safe base64 bytes; construct directly.
            return Fernet(configured.encode())
        except (ValueError, TypeError) as exc:
            raise RuntimeError(
                "ENCRYPTION_KEY is set but is not a valid Fernet key. Generate one "
                'with: python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from exc

    logger.warning(
        "ENCRYPTION_KEY is not set; deriving the at-rest encryption key from "
        "SECRET_KEY. This is acceptable for development only — set a dedicated "
        "ENCRYPTION_KEY in production so stored secrets do not share the JWT key."
    )
    digest = hashlib.sha256(settings.secret_key.encode()).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret (e.g. a user's Gemini API key) for storage at rest."""
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(token: str) -> str | None:
    """Decrypt a secret previously produced by ``encrypt_secret``.

    Returns ``None`` if the token cannot be decrypted (e.g. it was encrypted
    under a different key). Callers should treat ``None`` as "no usable secret"
    rather than surfacing a 500 — this keeps a rotated/changed ``ENCRYPTION_KEY``
    from breaking the whole app; affected users simply re-enter their key.
    """
    try:
        return _get_fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError, TypeError):
        logger.warning(
            "Failed to decrypt a stored secret; treating it as unset. This "
            "usually means the encryption key changed since it was stored."
        )
        return None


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
