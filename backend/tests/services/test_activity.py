"""Tests for the best-effort ``record_activity`` service (CONTRACTS C1/C5).

Exercises the happy path (a row is appended and joins the caller's transaction)
and the best-effort contract (a failing insert — e.g. a dangling ``subject_id``
— is logged and swallowed, never raised, and leaves the session usable).
"""

import logging

import pytest
from sqlalchemy import func, select

from app.models.activity_event import ActivityEvent
from app.models.subject import Subject
from app.models.user import User
from app.services.activity import record_activity

pytestmark = pytest.mark.asyncio


async def _make_user(session, email: str) -> User:
    user = User(email=email, hashed_password="x", full_name="Actor")
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _make_subject(session, owner: User, *, slug: str) -> Subject:
    subject = Subject(name=slug, slug=slug, owner_id=owner.id)
    session.add(subject)
    await session.commit()
    await session.refresh(subject)
    return subject


async def test_record_activity_writes_a_row(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    subject = await _make_subject(db_session, owner, slug="s1")

    await record_activity(
        db_session,
        subject_id=subject.id,
        actor_user_id=owner.id,
        event_type="space_created",
        payload={"from": "test"},
    )
    # record_activity does NOT commit — it joins the caller's transaction.
    await db_session.commit()

    event = (
        await db_session.execute(
            select(ActivityEvent).where(ActivityEvent.subject_id == subject.id)
        )
    ).scalar_one()
    assert event.event_type == "space_created"
    assert event.actor_user_id == owner.id
    assert event.payload == {"from": "test"}
    assert event.created_at is not None


async def test_record_activity_defaults_payload_to_empty_dict(db_session):
    owner = await _make_user(db_session, "owner2@x.com")
    subject = await _make_subject(db_session, owner, slug="s2")

    await record_activity(
        db_session,
        subject_id=subject.id,
        actor_user_id=None,
        event_type="member_left",
    )
    await db_session.commit()

    event = (
        await db_session.execute(
            select(ActivityEvent).where(ActivityEvent.subject_id == subject.id)
        )
    ).scalar_one()
    assert event.payload == {}
    assert event.actor_user_id is None


async def test_record_activity_swallows_bad_subject_id(db_session, caplog):
    # A subject_id with no matching row violates the FK. record_activity must
    # log a warning and swallow the error (best-effort), NOT raise into the
    # caller — and the session must remain usable afterwards.
    with caplog.at_level(logging.WARNING, logger="app.services.activity"):
        await record_activity(
            db_session,
            subject_id=999_999,
            actor_user_id=None,
            event_type="space_created",
        )

    assert any(
        "record_activity failed" in record.message for record in caplog.records
    )

    # The savepoint rollback left the outer transaction intact: this query runs.
    count = (
        await db_session.execute(select(func.count(ActivityEvent.id)))
    ).scalar_one()
    assert count == 0
