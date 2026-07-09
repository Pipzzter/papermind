"""Public-profile response schema (CONTRACTS C3, PRODUCT §4.11).

``PublicProfile`` is the payload of ``GET /users/{username}``. It composes the
user's public identity (never their email) with their **public** spaces (owned
``is_global`` subjects, same ``SubjectResponse`` shape as ``/subjects/public``)
and two vanity-free stats.

This lives in its own module (rather than ``schemas/user.py``) purely to break an
import cycle: ``SubjectResponse`` already depends on ``UserRef`` from
``schemas.user``, so ``schemas.user`` cannot in turn import ``schemas.subject``.
``schemas.profile`` sits downstream of both and is imported only by the router.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from app.schemas.subject import SubjectResponse


class ProfileStats(BaseModel):
    """Small, honest counters shown on the profile (no vanity metrics)."""

    public_spaces: int
    shared_documents: int


class PublicProfile(BaseModel):
    """Everything shown at ``/u/:username`` — never includes email/private data."""

    username: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    bio: Optional[str] = None
    github_url: Optional[str] = None
    created_at: datetime
    stats: ProfileStats
    # The user's OWNED public (``is_global``) spaces, computed for the caller
    # (per-caller ``is_subscribed`` etc.), same shape as ``/subjects/public``.
    spaces: list[SubjectResponse]
