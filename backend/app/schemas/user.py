from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None


# Shared password constraint (min 8 / max 128) so registration and password
# reset enforce the exact same policy. See UserCreate and ResetPasswordRequest.
PasswordStr = Annotated[str, Field(min_length=8, max_length=128)]


class UserCreate(UserBase):
    # Enforce a minimum password length (8) and a sane maximum (128) to resist
    # trivially weak passwords while capping hashing cost / abuse.
    password: PasswordStr


class UserRead(UserBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserProfile(BaseModel):
    """Response for GET /users/me."""

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    # Profile picture URL (Google users get Google's picture; null otherwise —
    # the frontend renders the user's initial via UserAvatar when null).
    avatar_url: Optional[str] = None
    has_gemini_key: bool
    is_admin: bool = False


class UserSummary(BaseModel):
    """Lightweight user representation for lists and member pickers."""

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class GeminiKeyUpdate(BaseModel):
    """Request body for PUT /users/me/gemini-key."""

    api_key: Annotated[str, Field(min_length=1)]


class GeminiKeyStatus(BaseModel):
    """Response confirming the key state."""

    has_gemini_key: bool


class GeminiKeyReveal(BaseModel):
    """Response for GET /users/me/gemini-key (owner-only key reveal).

    ``api_key`` is the decrypted plaintext of the caller's stored Gemini key, or
    ``None`` when no key is set (or a rotated ENCRYPTION_KEY made it
    undecryptable). See DECISIONS D5 — the key is stored under a reversible
    Fernet cipher and may be revealed to its owner over the authenticated
    channel.
    """

    api_key: Optional[str] = None


class ForgotPasswordRequest(BaseModel):
    """Request body for POST /auth/forgot-password."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Request body for POST /auth/reset-password.

    ``new_password`` is validated against the SAME policy as registration
    (``PasswordStr``: min 8 / max 128) so a reset cannot set a weaker password.
    """

    token: Annotated[str, Field(min_length=1)]
    new_password: PasswordStr


class MessageResponse(BaseModel):
    """Generic message envelope (used by the anti-enumeration password flow)."""

    message: str
