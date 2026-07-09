from datetime import datetime, timezone

from app.db.base import Base
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class SubjectInvite(Base):
    """A shareable invite link that grants plain membership to a Space.

    See DECISIONS D3 and CONTRACTS C1/C2. An invite is minted by a Space owner
    and grants a joining user a ``subject_members`` row — nothing more (no role
    column, no publishing). Tokens are ``secrets.token_urlsafe(24)`` stored
    **raw** (unique-indexed) so the owner can re-copy an existing link; this is
    acceptable because an invite only confers space membership, not account
    access (contrast: password-reset tokens are hashed).

    Lifecycle knobs:
    - ``expires_at`` — optional hard expiry (default 7 days, owner-chosen; null = never).
    - ``max_uses`` — optional cap on accepts (null = unlimited).
    - ``use_count`` — accepts so far (incremented atomically on accept).
    - ``revoked_at`` — set when the owner revokes; an invite is dead thereafter.
    """

    __tablename__ = "subject_invites"

    id: int = Column(Integer, primary_key=True, index=True)
    subject_id: int = Column(
        Integer,
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Raw URL-safe token (see class docstring). Unique so a token maps to exactly
    # one invite; the join/preview endpoints look an invite up by this value.
    # ``unique + index`` yields the unique index ``ix_subject_invites_token`` both
    # under Alembic and under ``Base.metadata.create_all`` (tests).
    token: str = Column(String(64), nullable=False, unique=True, index=True)
    # The owner who minted the link. SET NULL (not CASCADE) so revoking a user
    # account does not silently delete the audit trail of who created a link.
    created_by_user_id: int | None = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )
    max_uses: int | None = Column(Integer, nullable=True)
    use_count: int = Column(
        Integer, nullable=False, server_default="0", default=0
    )
    revoked_at: datetime | None = Column(
        DateTime(timezone=True), nullable=True
    )

    subject = relationship("Subject")
    created_by = relationship("User", foreign_keys=[created_by_user_id])

    @property
    def is_active(self) -> bool:
        """True when the link may still be accepted.

        An invite is active iff it is not revoked, not past ``expires_at``, and
        has uses remaining (``use_count < max_uses`` when ``max_uses`` is set).
        Naive ``expires_at`` values (as some sqlite/round-trips produce) are
        treated as UTC so the comparison never raises on tz-mismatch.
        """
        if self.revoked_at is not None:
            return False
        if self.expires_at is not None:
            expires_at = self.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return False
        if self.max_uses is not None and (self.use_count or 0) >= self.max_uses:
            return False
        return True
