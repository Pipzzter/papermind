"""Username (URL handle) normalization, validation, and uniqueness.

A user's ``username`` scopes their space URLs (``/chat/<username>/<slug>``), so it
must be URL-safe and unique. These rules are the single source of truth, shared
by registration (``services/auth.py``) and the ``PUT /users/me/username``
endpoint (via the ``UserCreate`` / ``UsernameUpdate`` schema validators).

Rules:
- normalized to lowercase, surrounding whitespace stripped;
- 2..30 characters of lowercase letters, digits and hyphens, with NO leading or
  trailing hyphen (so a handle is always alphanumeric at both ends);
- not one of a small reserved set (route-collision / clarity hygiene).

``validate_username`` is a pure function (no DB) so it can back a Pydantic
validator and be unit-tested directly; uniqueness needs a session and lives in
``is_username_taken``.
"""

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

# Length bounds (also the ``users.username`` column cap is 30).
MIN_USERNAME_LEN = 2
MAX_USERNAME_LEN = 30

# Lowercase letters/digits with internal hyphens; must start AND end with an
# alphanumeric (no leading/trailing hyphen). The ``{0,28}`` middle span makes the
# total length 1 + 0..28 + 1 = 2..30 characters, matching the bounds above.
USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,28}[a-z0-9]")

# Reserved handles: top-level route names + a few generic terms. Kept lowercase
# so the check runs against the already-normalized candidate. ``u``/``space``/
# ``join`` are v3 URL namespaces (``/u/:username``, ``/space/:owner/...``,
# ``/join/:token``) — reserved so a handle can never shadow a route (DECISIONS D4).
RESERVED_USERNAMES = frozenset(
    {
        "admin",
        "api",
        "login",
        "register",
        "profile",
        "library",
        "chat",
        "study",
        "settings",
        "me",
        "new",
        "u",
        "space",
        "join",
    }
)

_FORMAT_MESSAGE = (
    "Username must be 2–30 characters using lowercase letters, numbers and "
    "hyphens, and cannot start or end with a hyphen."
)


class UsernameError(ValueError):
    """Raised when a candidate username fails format/reserved validation.

    Subclasses ``ValueError`` so a Pydantic field validator surfaces it as a 422
    automatically. ``code`` ('invalid' | 'reserved') lets non-Pydantic callers
    branch if they want a more specific message/status.
    """

    def __init__(self, message: str, *, code: str = "invalid") -> None:
        super().__init__(message)
        self.code = code


def normalize_username(raw: str) -> str:
    """Lowercase + strip surrounding whitespace (pure string transform)."""
    return (raw or "").strip().lower()


def validate_username(raw: str) -> str:
    """Normalize and validate ``raw``; return the normalized handle.

    Raises :class:`UsernameError` (code ``'invalid'`` for a bad format / length,
    ``'reserved'`` for a reserved word). Does NOT check uniqueness — that needs a
    DB session (see :func:`is_username_taken`).
    """
    username = normalize_username(raw)
    # Reserved-word check runs FIRST so a reserved handle is always reported as
    # such — even a route namespace that is also format-invalid on its own (e.g.
    # the single-char "u", below the 2-char minimum) is rejected as "reserved".
    if username in RESERVED_USERNAMES:
        raise UsernameError("That username is reserved.", code="reserved")
    if (
        len(username) < MIN_USERNAME_LEN
        or len(username) > MAX_USERNAME_LEN
        or USERNAME_RE.fullmatch(username) is None
    ):
        raise UsernameError(_FORMAT_MESSAGE, code="invalid")
    return username


async def is_username_taken(
    session: AsyncSession,
    username: str,
    *,
    exclude_user_id: int | None = None,
) -> bool:
    """Return True if ``username`` already belongs to another user.

    Compared case-insensitively (handles are stored normalized-lowercase, but the
    ``func.lower`` guards any legacy/mixed value). ``exclude_user_id`` lets a user
    re-save their own current handle without a false self-conflict.
    """
    stmt = select(User.id).where(func.lower(User.username) == username.lower())
    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None
