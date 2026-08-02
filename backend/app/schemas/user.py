from typing import Annotated, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app.services.username import validate_username

#: The AI providers a user may store a key for / pick as their default. Mirrors
#: ``AIProvider`` (services/agents/providers/base.py) as a ``Literal`` so FastAPI
#: rejects an unknown value with a 422 *before* a handler runs, and so the
#: generated OpenAPI schema lists the choices for the frontend picker.
AIProviderName = Literal["gemini", "openai"]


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
    # Optional URL handle chosen at registration. Password users pick one here;
    # Google/legacy users omit it (None) and are gated to a "choose username"
    # page app-side. A blank value is treated as "not provided" (-> None); a
    # non-blank value is format/reserved-validated (uniqueness is checked in the
    # register service, which maps a collision to a 409).
    username: Optional[str] = None

    @field_validator("username")
    @classmethod
    def _validate_username(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        # Raises UsernameError (a ValueError) -> 422 on bad format / reserved.
        return validate_username(v)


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
    # URL handle. Null until the user picks one (Google/legacy users are gated to
    # a "choose username" page; the frontend router redirects on a null value).
    username: Optional[str] = None
    # Profile picture URL (Google users get Google's picture; null otherwise —
    # the frontend renders the user's initial via UserAvatar when null).
    avatar_url: Optional[str] = None
    # Public-profile fields (v3, DECISIONS D4 / CONTRACTS C3). Additive: existing
    # ``/users/me`` consumers ignore them. ``github_url`` is normalized to
    # ``https://github.com/<handle>`` on write; ``bio`` is a short free-text blurb.
    bio: Optional[str] = None
    github_url: Optional[str] = None
    # Per-provider key flags. ``has_gemini_key`` predates OpenAI support and is
    # still what the frontend auth store reads, so it stays — it is NOT a
    # synonym for "can use AI" any more, just "a Gemini key is stored".
    has_gemini_key: bool
    has_openai_key: bool = False
    # The provider that would run an unqualified request RIGHT NOW — i.e. the
    # *effective* default (``default_provider``), not the raw ``users.ai_provider``
    # column: a stored preference whose key was since deleted is ignored, and a
    # user with one key gets that one even without ever setting a preference.
    # ``None`` only when the user holds no key at all.
    ai_provider: Optional[str] = None
    # Every provider the user holds a usable key for, in preference order. The
    # model picker renders exactly this list, so a stale option can never be
    # offered (picking one the user has no key for is a 422 server-side).
    available_providers: list[str] = []
    is_admin: bool = False


class UsernameUpdate(BaseModel):
    """Request body for PUT /users/me/username.

    ``username`` is format/reserved-validated by the shared ``validate_username``
    helper (a bad value raises here -> 422); uniqueness is enforced by the router
    (a collision -> 409).
    """

    username: str

    @field_validator("username")
    @classmethod
    def _validate_username(cls, v: str) -> str:
        return validate_username(v)


class UsernameAvailability(BaseModel):
    """Response for GET /users/username-available.

    ``valid`` is whether the candidate passes the format/reserved rules;
    ``available`` is whether it is free (excluding the caller's own current
    handle). ``available`` is only meaningful when ``valid`` is True.
    """

    available: bool
    valid: bool


class UserSummary(BaseModel):
    """Lightweight user representation for lists and member pickers."""

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class UserRef(BaseModel):
    """The ONLY user shape allowed on shared / public surfaces (DECISIONS D5).

    Deliberately carries **no email** — it is used for uploader chips, member
    avatar stacks, activity-feed actors and space-owner references. Built either
    from a ``User`` model (``from_attributes``) or from selected columns. The TS
    mirror ``UserRef`` lives in ``frontend/src/types/index.ts`` (Session 0).
    """

    id: int
    username: Optional[str] = None
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


# Trimmed, length-capped free-text fields for the profile editor (CONTRACTS C3).
FullNameStr = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=255)
]
BioStr = Annotated[str, StringConstraints(max_length=500)]


class UserProfileUpdate(BaseModel):
    """Request body for PATCH /users/me (CONTRACTS C3, DECISIONS D4).

    All fields are optional; only those explicitly present in the request are
    applied (the router uses ``model_dump(exclude_unset=True)``). An explicit
    ``null`` or ``""`` clears the stored value. ``github_url`` is normalized /
    validated by ``app.services.profile.normalize_github_url`` on the router side
    (a bad host or handle -> 422 with a friendly message).
    """

    full_name: Optional[FullNameStr] = None
    bio: Optional[BioStr] = None
    github_url: Optional[str] = None


class AIKeyUpdate(BaseModel):
    """Request body for PUT /users/me/ai-keys/{provider} (and the Gemini alias).

    Provider-agnostic on purpose: the provider is a path parameter, so one body
    shape serves every provider and adding a third needs no new schema.
    """

    api_key: Annotated[str, Field(min_length=1)]


class AIKeyStatus(BaseModel):
    """Response confirming a provider key's state after a store/delete.

    ``provider``/``has_key`` describe the provider that was just written, while
    ``has_gemini_key``/``has_openai_key`` report the caller's *whole* key state so
    a client can refresh its UI from one response. ``has_gemini_key`` is also
    what the pre-OpenAI frontend reads off ``PUT /users/me/gemini-key``, which is
    why it keeps its historical name and stays populated.
    """

    provider: Optional[str] = None
    has_key: bool = False
    has_gemini_key: bool = False
    has_openai_key: bool = False


class AIKeyReveal(BaseModel):
    """Response for GET /users/me/ai-keys/{provider} (owner-only key reveal).

    ``api_key`` is the decrypted plaintext of the caller's stored key for that
    provider, or ``None`` when no key is set (or a rotated ENCRYPTION_KEY made it
    undecryptable). See DECISIONS D5 — keys are stored under a reversible Fernet
    cipher and may be revealed to their owner over the authenticated channel.

    Deliberately a single-field body: the settings page's show/hide eye toggle
    reads ``api_key`` and nothing else, and echoing less around a plaintext
    secret is the safer default.
    """

    api_key: Optional[str] = None


class AIProviderUpdate(BaseModel):
    """Request body for PUT /users/me/ai-provider.

    Only names the *preference*; the router rejects (422) a provider the caller
    holds no key for, so ``users.ai_provider`` can never point at a dead choice.
    """

    provider: AIProviderName


# Historical names, kept so the pre-OpenAI Gemini routes (and any client typed
# against them) keep compiling. They are aliases, not copies — one shape.
GeminiKeyUpdate = AIKeyUpdate
GeminiKeyStatus = AIKeyStatus
GeminiKeyReveal = AIKeyReveal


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
