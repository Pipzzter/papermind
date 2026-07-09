"""Activity-feed + member-summary response schemas (CONTRACTS C5 / C3).

``ActivityEventResponse`` is one row of a space's activity feed
(``GET /subjects/{id}/activity``); ``MemberSummary`` backs the member
avatar-stack (``GET /subjects/{id}/members/summary``). Both surface only the
shared, email-free ``UserRef`` shape (DECISIONS D5). Event-type strings and
per-type payload keys are defined by the registry in
``app.models.activity_event.ActivityEvent.TYPES`` / CONTRACTS C5; the feed renders
unknown types generically, so this schema keeps ``payload`` an open dict and does
not enum-constrain ``event_type``.
"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.user import UserRef


class ActivityEventResponse(BaseModel):
    """A single space-scoped activity event, newest-first in the feed."""

    id: int
    event_type: str
    # The user who performed the action, or null for a deleted/system actor
    # (rendered as "Unknown"). For member add/remove the *subject* of the event
    # is carried in ``payload.user`` (a UserRef-shaped dict) — see CONTRACTS C5.
    actor: UserRef | None = None
    payload: dict = Field(default_factory=dict)
    created_at: datetime


class MemberSummary(BaseModel):
    """Member avatar-stack data for a space (owner first, then up to 11 members).

    ``count`` is the total number of people with access (owner + all members),
    so the UI can render "+N" beyond the avatars it shows.
    """

    count: int
    members: list[UserRef]
