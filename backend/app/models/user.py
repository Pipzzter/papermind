from datetime import datetime

from app.db.base import Base
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func


class User(Base):
    __tablename__ = "users"

    id: int = Column(Integer, primary_key=True, index=True)
    email: str = Column(String(255), unique=True, nullable=False, index=True)
    # Nullable since the v2 pivot: Google-only users (see ``google_id``) have no
    # password. ``authenticate_user`` must reject password login for a null-hash
    # user cleanly rather than passing ``None`` to ``verify_password``.
    hashed_password: str | None = Column(String(255), nullable=True)
    full_name: str = Column(String(255), nullable=True)
    # URL handle chosen by the user, used to scope space URLs
    # (``/chat/<username>/<space-slug>``). Unique + URL-safe (2..30 chars,
    # lowercase letters/digits/hyphens, no leading/trailing hyphen — see
    # ``services/username.validate_username``). Nullable because a user can exist
    # before picking one (password users pick at registration; Google/legacy
    # users are gated to a "choose your username" page app-side). Multiple NULLs
    # coexist under a unique index in Postgres.
    username: str | None = Column(
        String(30), unique=True, nullable=True, index=True
    )
    # Google Identity Services "sub" claim, set when a user signs in with Google
    # (Session 1). Unique so one Google account maps to exactly one user;
    # nullable because password-only users never set it (multiple NULLs are
    # allowed under a unique index in Postgres).
    google_id: str | None = Column(
        String(255), unique=True, nullable=True, index=True
    )
    # Profile picture URL — Google's ``picture`` for Google users; null for
    # password users (they render their initial via the UserAvatar primitive).
    avatar_url: str | None = Column(String(1024), nullable=True)
    # Public-profile fields (v3, DECISIONS D4). ``github_url`` is normalized
    # server-side to ``https://github.com/<handle>`` (Session 2); ``bio`` is a
    # short free-text blurb. Both are surfaced on the public profile at
    # ``/u/:username`` and never expose the user's email.
    github_url: str | None = Column(String(255), nullable=True)
    bio: str | None = Column(String(500), nullable=True)
    # The user's own AI provider keys, each encrypted at rest (Fernet) and
    # nullable until set. A user may hold either, both, or neither; the
    # orchestrator (services/agents/providers/orchestrator.py) picks which one
    # runs a given request. NOTE: these cover *generation* only — embeddings
    # always use the server's OPENAI_API_KEY so the vector index stays coherent.
    gemini_api_key_encrypted: str = Column(Text, nullable=True)
    openai_api_key_encrypted: str | None = Column(Text, nullable=True)
    # The user's preferred provider ("gemini" | "openai") when both keys are set.
    # Nullable: with one key there is nothing to choose, and the orchestrator
    # falls back to whichever key exists. An unusable value (provider key later
    # removed) is ignored rather than erroring.
    ai_provider: str | None = Column(String(16), nullable=True)
    # Admins may publish global content and list all users. Bootstrapped from the
    # ADMIN_EMAILS setting on register/login (see services/auth.py).
    is_admin: bool = Column(
        Boolean, nullable=False, server_default="false", default=False
    )
    # Password-reset flow: we store only the SHA-256 hash of the emailed token
    # (never the token itself) plus its expiry. Both are nullable and are cleared
    # once a reset succeeds so a token cannot be reused. See services/auth.py and
    # routers/auth.py (forgot-password / reset-password).
    reset_token_hash: str = Column(String(64), nullable=True)
    reset_token_expires_at: datetime = Column(
        DateTime(timezone=True), nullable=True
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: datetime = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def set_password(self, password_hash: str) -> None:
        self.hashed_password = password_hash
