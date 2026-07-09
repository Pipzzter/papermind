"""Best-effort recording of space activity events (DECISIONS D5, CONTRACTS C1/C5).

``record_activity`` appends an :class:`~app.models.activity_event.ActivityEvent`
row for a space-scoped mutation (create/rename/publish, upload/delete, member
join/leave/remove). It is deliberately **best-effort**:

- It **never raises** into the caller — a failure to record activity must never
  fail the underlying mutation (a rename that succeeds must not 500 because the
  feed insert hit a snag). Its own exceptions are caught and logged.
- It **does not commit** — it joins the caller's transaction, so the event is
  persisted (or rolled back) together with the mutation when the caller commits.

The insert runs inside a SAVEPOINT (``begin_nested``) so that if it fails (e.g.
an integrity error), only the savepoint is rolled back; the caller's outer
transaction — and its already-applied mutation — survives.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity_event import ActivityEvent

logger = logging.getLogger(__name__)


async def record_activity(
    session: AsyncSession,
    *,
    subject_id: int,
    actor_user_id: int | None,
    event_type: str,
    payload: dict | None = None,
) -> None:
    """Append an activity event for ``subject_id`` — best-effort, never raises.

    Args:
        session: The caller's active session (the event joins its transaction;
            this function does NOT commit).
        subject_id: The space the event belongs to.
        actor_user_id: The user who performed the action, or ``None`` for
            system/unknown actors.
        event_type: One of :data:`ActivityEvent.TYPES` (not enforced here so the
            registry can grow without a code change; unknown types render
            generically in the feed).
        payload: Event-specific JSON blob (keys per CONTRACTS C5); defaults to
            an empty dict.
    """
    try:
        async with session.begin_nested():
            session.add(
                ActivityEvent(
                    subject_id=subject_id,
                    actor_user_id=actor_user_id,
                    event_type=event_type,
                    payload=payload or {},
                )
            )
            await session.flush()
    except Exception:  # noqa: BLE001 — best-effort: swallow and log everything.
        logger.warning(
            "record_activity failed (subject_id=%s, event_type=%r); "
            "the mutation is unaffected.",
            subject_id,
            event_type,
            exc_info=True,
        )
