"""Invite-link lifecycle tests (DECISIONS D3, CONTRACTS C2).

Postgres-backed (``async_client`` + ``db_session`` share one session). Covers
minting (owner-only, URL shape), listing (active-only), revocation, the public
optional-auth preview, and the accept flow — idempotency for owner/existing
members, the ``member_joined`` activity row, and the **atomic max-uses guard**
(a capped link's second accept is 410, with no double count).
"""

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from app.models.activity_event import ActivityEvent
from app.models.subject import Subject
from app.models.subject_invite import SubjectInvite
from app.models.subject_member import SubjectMember
from app.models.user import User
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import func, select

pytestmark = pytest.mark.asyncio


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


async def _register_and_token(
    client: AsyncClient, email: str, username: str | None = None
) -> str:
    body: dict = {"email": email, "password": "secretpw", "full_name": "T"}
    if username is not None:
        body["username"] = username
    resp = await client.post("/api/v1/auth/register", json=body)
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _user_id(session, email: str) -> int:
    res = await session.execute(select(User).where(User.email == email))
    return res.scalar_one().id


async def _make_subject(
    session, owner_id: int, *, slug: str, name: str = "Space", is_global: bool = False
) -> Subject:
    subject = Subject(name=name, slug=slug, owner_id=owner_id, is_global=is_global)
    session.add(subject)
    await session.commit()
    await session.refresh(subject)
    return subject


async def _make_invite(
    session,
    *,
    subject_id: int,
    created_by: int | None,
    token: str | None = None,
    expires_at: datetime | None = None,
    max_uses: int | None = None,
    use_count: int = 0,
    revoked_at: datetime | None = None,
) -> SubjectInvite:
    """Fabricate an invite row directly so tests can pin expiry/uses/revocation."""
    invite = SubjectInvite(
        subject_id=subject_id,
        token=token or secrets.token_urlsafe(24),
        created_by_user_id=created_by,
        expires_at=expires_at,
        max_uses=max_uses,
        use_count=use_count,
        revoked_at=revoked_at,
    )
    session.add(invite)
    await session.commit()
    await session.refresh(invite)
    return invite


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --------------------------------------------------------------------------- #
# Mint (POST /subjects/{id}/invites)
# --------------------------------------------------------------------------- #


async def test_owner_mints_link_201_and_url_shape(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "mint-owner@inv.com", "prof")
    owner_id = await _user_id(db_session, "mint-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="bio")

    resp = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites",
        json={"expires_in_days": 7, "max_uses": 5},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    body = resp.json()
    assert body["token"]
    assert body["url"].endswith(f"/join/{body['token']}")
    assert "/join/" in body["url"]
    assert body["use_count"] == 0
    assert body["max_uses"] == 5
    assert body["expires_at"] is not None
    assert body["revoked_at"] is None
    assert body["is_active"] is True


async def test_mint_defaults_and_never_expiry(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "mint2@inv.com")
    owner_id = await _user_id(db_session, "mint2@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="phys")

    # expires_in_days=null → never expires; max_uses omitted → unlimited.
    resp = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites",
        json={"expires_in_days": None},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    body = resp.json()
    assert body["expires_at"] is None
    assert body["max_uses"] is None
    assert body["is_active"] is True


async def test_non_owner_mint_forbidden(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "own@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "own@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="chem")

    stranger = await _register_and_token(async_client, "stranger@inv.com")
    resp = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites",
        json={},
        headers=_auth(stranger),
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_mint_requires_auth(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "own2@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "own2@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="hist")
    resp = await async_client.post(f"/api/v1/subjects/{subject.id}/invites", json={})
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_mint_validation_bounds(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "bounds@inv.com")
    owner_id = await _user_id(db_session, "bounds@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="bounds")
    # max_uses below the ge=1 floor is rejected by the schema.
    resp = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites",
        json={"max_uses": 0},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


# --------------------------------------------------------------------------- #
# List (GET /subjects/{id}/invites) — active only, newest first
# --------------------------------------------------------------------------- #


async def test_list_omits_revoked_expired_exhausted(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "list-owner@inv.com")
    owner_id = await _user_id(db_session, "list-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="list")

    past = datetime.now(timezone.utc) - timedelta(days=1)
    active = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="tok-active"
    )
    await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="tok-revoked",
        revoked_at=datetime.now(timezone.utc),
    )
    await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="tok-expired",
        expires_at=past,
    )
    await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="tok-exhausted",
        max_uses=1, use_count=1,
    )

    resp = await async_client.get(
        f"/api/v1/subjects/{subject.id}/invites", headers=_auth(token)
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    tokens = [i["token"] for i in resp.json()]
    assert tokens == [active.token]


async def test_list_newest_first(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "order-owner@inv.com")
    owner_id = await _user_id(db_session, "order-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="order")
    # Mint two via the API so created_at ordering is real.
    a = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites", json={}, headers=_auth(token)
    )
    b = await async_client.post(
        f"/api/v1/subjects/{subject.id}/invites", json={}, headers=_auth(token)
    )
    resp = await async_client.get(
        f"/api/v1/subjects/{subject.id}/invites", headers=_auth(token)
    )
    ids = [i["id"] for i in resp.json()]
    # Newest (highest id / latest created) first.
    assert ids[0] == max(a.json()["id"], b.json()["id"])
    assert set(ids) == {a.json()["id"], b.json()["id"]}


async def test_list_non_owner_forbidden(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "lo@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "lo@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="lo")
    stranger = await _register_and_token(async_client, "ls@inv.com")
    resp = await async_client.get(
        f"/api/v1/subjects/{subject.id}/invites", headers=_auth(stranger)
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


# --------------------------------------------------------------------------- #
# Revoke (DELETE /subjects/{id}/invites/{invite_id})
# --------------------------------------------------------------------------- #


async def test_revoke_then_preview_reports_revoked(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "rev-owner@inv.com")
    owner_id = await _user_id(db_session, "rev-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="rev")
    invite = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id
    )

    resp = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/invites/{invite.id}", headers=_auth(token)
    )
    assert resp.status_code == status.HTTP_204_NO_CONTENT

    # Public preview now reports the link as invalid with reason "revoked".
    prev = await async_client.get(f"/api/v1/invites/{invite.token}")
    assert prev.status_code == status.HTTP_200_OK, prev.text
    assert prev.json()["valid"] is False
    assert prev.json()["reason"] == "revoked"


async def test_revoke_is_idempotent(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "rev2-owner@inv.com")
    owner_id = await _user_id(db_session, "rev2-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="rev2")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)
    first = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/invites/{invite.id}", headers=_auth(token)
    )
    second = await async_client.delete(
        f"/api/v1/subjects/{subject.id}/invites/{invite.id}", headers=_auth(token)
    )
    assert first.status_code == status.HTTP_204_NO_CONTENT
    assert second.status_code == status.HTTP_204_NO_CONTENT


async def test_revoke_other_subjects_invite_404(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "rev3-owner@inv.com")
    owner_id = await _user_id(db_session, "rev3-owner@inv.com")
    subject_a = await _make_subject(db_session, owner_id, slug="rev3a")
    subject_b = await _make_subject(db_session, owner_id, slug="rev3b")
    invite_b = await _make_invite(db_session, subject_id=subject_b.id, created_by=owner_id)

    # Try to revoke B's invite via A's path → 404 (id belongs to another subject).
    resp = await async_client.delete(
        f"/api/v1/subjects/{subject_a.id}/invites/{invite_b.id}", headers=_auth(token)
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# --------------------------------------------------------------------------- #
# Preview (GET /invites/{token}) — public, optional auth
# --------------------------------------------------------------------------- #


async def test_unknown_token_preview_404(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/invites/does-not-exist")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_unknown_token_accept_404(async_client: AsyncClient, db_session):
    token = await _register_and_token(async_client, "unk@inv.com")
    resp = await async_client.post(
        "/api/v1/invites/does-not-exist/accept", headers=_auth(token)
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_guest_preview_works_and_not_member(async_client: AsyncClient, db_session):
    # Register the owner (with a handle) but preview as a guest (no auth header).
    await _register_and_token(async_client, "gp-owner@inv.com", "owner-h")
    owner_id = await _user_id(db_session, "gp-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="guestprev", name="Guest Space")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    # NO auth header — a guest can preview.
    resp = await async_client.get(f"/api/v1/invites/{invite.token}")
    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["subject_name"] == "Guest Space"
    assert body["valid"] is True
    assert body["reason"] is None
    assert body["already_member"] is False
    assert body["member_count"] == 0
    # owner UserRef carries the handle, never an email.
    assert body["owner"]["username"] == "owner-h"
    assert "email" not in body["owner"]


async def test_preview_already_member_true_for_owner_and_member(
    async_client: AsyncClient, db_session
):
    owner_token = await _register_and_token(async_client, "pm-owner@inv.com", "pm-owner")
    owner_id = await _user_id(db_session, "pm-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="pm")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    # Owner previewing their own link → already_member true.
    owner_prev = await async_client.get(
        f"/api/v1/invites/{invite.token}", headers=_auth(owner_token)
    )
    assert owner_prev.json()["already_member"] is True

    # An explicit member → already_member true.
    member_token = await _register_and_token(async_client, "pm-member@inv.com")
    member_id = await _user_id(db_session, "pm-member@inv.com")
    db_session.add(SubjectMember(subject_id=subject.id, user_id=member_id))
    await db_session.commit()
    member_prev = await async_client.get(
        f"/api/v1/invites/{invite.token}", headers=_auth(member_token)
    )
    assert member_prev.json()["already_member"] is True


async def test_preview_expired_and_exhausted_reasons(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "reason-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "reason-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="reasons")
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    expired = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="r-exp", expires_at=past
    )
    exhausted = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, token="r-exh",
        max_uses=2, use_count=2,
    )
    exp = await async_client.get(f"/api/v1/invites/{expired.token}")
    exh = await async_client.get(f"/api/v1/invites/{exhausted.token}")
    assert exp.json()["reason"] == "expired"
    assert exp.json()["valid"] is False
    assert exh.json()["reason"] == "exhausted"
    assert exh.json()["valid"] is False


# --------------------------------------------------------------------------- #
# Accept (POST /invites/{token}/accept)
# --------------------------------------------------------------------------- #


async def test_accept_fresh_user_joins_and_records_activity(
    async_client: AsyncClient, db_session
):
    owner_token = await _register_and_token(async_client, "acc-owner@inv.com", "acc-owner")  # noqa: F841
    owner_id = await _user_id(db_session, "acc-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="accept", name="Accept Space")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    joiner_token = await _register_and_token(async_client, "joiner@inv.com")
    joiner_id = await _user_id(db_session, "joiner@inv.com")

    resp = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    body = resp.json()
    assert body["already_member"] is False
    assert body["subject_id"] == subject.id
    assert body["slug"] == "accept"
    assert body["name"] == "Accept Space"
    assert body["owner_username"] == "acc-owner"

    # Member row exists.
    member = await db_session.execute(
        select(SubjectMember).where(
            SubjectMember.subject_id == subject.id,
            SubjectMember.user_id == joiner_id,
        )
    )
    assert member.scalar_one_or_none() is not None

    # use_count incremented to 1.
    await db_session.refresh(invite)
    assert invite.use_count == 1

    # A member_joined activity row was written with via=invite.
    events = (
        await db_session.execute(
            select(ActivityEvent).where(ActivityEvent.subject_id == subject.id)
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].event_type == "member_joined"
    assert events[0].actor_user_id == joiner_id
    assert events[0].payload == {"via": "invite"}


async def test_accept_twice_is_idempotent_no_double_count(
    async_client: AsyncClient, db_session
):
    owner_token = await _register_and_token(async_client, "idem-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "idem-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="idem")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    joiner_token = await _register_and_token(async_client, "idem-joiner@inv.com")

    first = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    second = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    assert first.status_code == status.HTTP_200_OK
    assert first.json()["already_member"] is False
    assert second.status_code == status.HTTP_200_OK
    assert second.json()["already_member"] is True

    # Still exactly one use, one member, one activity row.
    await db_session.refresh(invite)
    assert invite.use_count == 1
    member_count = (
        await db_session.execute(
            select(func.count(SubjectMember.user_id)).where(
                SubjectMember.subject_id == subject.id
            )
        )
    ).scalar()
    assert member_count == 1
    events = (
        await db_session.execute(
            select(func.count(ActivityEvent.id)).where(
                ActivityEvent.subject_id == subject.id
            )
        )
    ).scalar()
    assert events == 1


async def test_owner_accepting_own_link_already_member(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "self-owner@inv.com", "self")
    owner_id = await _user_id(db_session, "self-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="self")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    resp = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(owner_token)
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.json()["already_member"] is True

    # No membership row created for the owner, no use consumed, no activity.
    await db_session.refresh(invite)
    assert invite.use_count == 0
    member = await db_session.execute(
        select(SubjectMember).where(
            SubjectMember.subject_id == subject.id,
            SubjectMember.user_id == owner_id,
        )
    )
    assert member.scalar_one_or_none() is None
    events = (
        await db_session.execute(
            select(func.count(ActivityEvent.id)).where(
                ActivityEvent.subject_id == subject.id
            )
        )
    ).scalar()
    assert events == 0


async def test_max_uses_one_second_accept_410(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "cap-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "cap-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="cap")
    invite = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, max_uses=1
    )

    first_token = await _register_and_token(async_client, "cap-first@inv.com")
    second_token = await _register_and_token(async_client, "cap-second@inv.com")

    first = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(first_token)
    )
    assert first.status_code == status.HTTP_200_OK, first.text
    assert first.json()["already_member"] is False

    # The cap is now reached: a DIFFERENT user's accept is 410 (atomic guard).
    second = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(second_token)
    )
    assert second.status_code == status.HTTP_410_GONE
    assert second.json()["detail"] == "This invite link is no longer active"

    # No extra use consumed beyond the cap; only one member joined.
    await db_session.refresh(invite)
    assert invite.use_count == 1
    member_count = (
        await db_session.execute(
            select(func.count(SubjectMember.user_id)).where(
                SubjectMember.subject_id == subject.id
            )
        )
    ).scalar()
    assert member_count == 1


async def test_expired_link_accept_410(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "exp-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "exp-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="exp")
    past = datetime.now(timezone.utc) - timedelta(days=2)
    invite = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id, expires_at=past
    )
    joiner_token = await _register_and_token(async_client, "exp-joiner@inv.com")
    resp = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    assert resp.status_code == status.HTTP_410_GONE


async def test_revoked_link_accept_410(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "revacc-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "revacc-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="revacc")
    invite = await _make_invite(
        db_session, subject_id=subject.id, created_by=owner_id,
        revoked_at=datetime.now(timezone.utc),
    )
    joiner_token = await _register_and_token(async_client, "revacc-joiner@inv.com")
    resp = await async_client.post(
        f"/api/v1/invites/{invite.token}/accept", headers=_auth(joiner_token)
    )
    assert resp.status_code == status.HTTP_410_GONE


async def test_accept_requires_auth(async_client: AsyncClient, db_session):
    owner_token = await _register_and_token(async_client, "aa-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "aa-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="aa")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)
    # No Authorization header → 401 (accept is authed, unlike preview).
    resp = await async_client.post(f"/api/v1/invites/{invite.token}/accept")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_second_user_can_join_uncapped_link(async_client: AsyncClient, db_session):
    """An uncapped link admits multiple distinct users; use_count tracks accepts."""
    owner_token = await _register_and_token(async_client, "multi-owner@inv.com")  # noqa: F841
    owner_id = await _user_id(db_session, "multi-owner@inv.com")
    subject = await _make_subject(db_session, owner_id, slug="multi")
    invite = await _make_invite(db_session, subject_id=subject.id, created_by=owner_id)

    for i in range(2):
        t = await _register_and_token(async_client, f"multi-{i}@inv.com")
        r = await async_client.post(
            f"/api/v1/invites/{invite.token}/accept", headers=_auth(t)
        )
        assert r.status_code == status.HTTP_200_OK, r.text

    await db_session.refresh(invite)
    assert invite.use_count == 2
    member_count = (
        await db_session.execute(
            select(func.count(SubjectMember.user_id)).where(
                SubjectMember.subject_id == subject.id
            )
        )
    ).scalar()
    assert member_count == 2
