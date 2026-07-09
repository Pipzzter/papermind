"""Pydantic schemas for the invite-link lifecycle (DECISIONS D3, CONTRACTS C2).

An invite is a shareable link, minted by a Space owner, that grants plain
membership to that Space. These schemas cover the owner side (create/list) and
the invitee side (public preview + accept).
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

# ``UserRef`` — the email-less shared-surface user shape (DECISIONS D5) — is owned
# by Session 2 in ``app.schemas.user``. During Wave 1 this module carried a local
# copy so the invite worktree could build in parallel; Session 6 removed that
# duplicate and re-imports the single canonical definition. ``InvitePreview`` (and
# the invites router, which imports ``UserRef`` from here) reference this one.
from app.schemas.user import UserRef


class InviteCreate(BaseModel):
    """Request body for ``POST /subjects/{subject_id}/invites`` (owner only).

    ``expires_in_days`` defaults to 7 (DECISIONS D3); ``null`` means the link
    never expires. ``max_uses`` is an optional cap on accepts (``null`` =
    unlimited).
    """

    expires_in_days: Optional[int] = Field(default=7, ge=1, le=365)
    max_uses: Optional[int] = Field(default=None, ge=1, le=10000)


class InviteResponse(BaseModel):
    """An invite as returned to its owner (create + list).

    ``url`` is the pre-built shareable link
    (``{FRONTEND_BASE_URL}/join/{token}``) so the frontend never assembles it;
    ``is_active`` is the computed liveness flag (not revoked, not expired, uses
    remaining).
    """

    id: int
    token: str
    url: str
    created_at: datetime
    expires_at: Optional[datetime] = None
    max_uses: Optional[int] = None
    use_count: int
    revoked_at: Optional[datetime] = None
    is_active: bool


class InvitePreview(BaseModel):
    """Public preview of an invite shown on the join page (guests + authed).

    Deliberately reveals only the Space name, its owner, and a member count —
    NEVER any documents (DECISIONS D3). ``reason`` explains why an invalid link
    is dead; ``already_member`` is always false for guests.
    """

    subject_name: str
    owner: Optional[UserRef] = None
    member_count: int
    valid: bool
    reason: Optional[Literal["expired", "revoked", "exhausted"]] = None
    already_member: bool


class InviteAcceptResponse(BaseModel):
    """Result of accepting an invite — carries the parts to route to the Space.

    ``owner_username`` + ``slug`` build the owner-scoped Space URL
    (``/space/{owner_username}/{slug}``); ``already_member`` is true when the
    caller was the owner or an existing member (accept is idempotent).
    """

    subject_id: int
    owner_username: Optional[str] = None
    slug: str
    name: str
    already_member: bool
