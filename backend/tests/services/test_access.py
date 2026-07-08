"""Access-control matrix for ``app.services.access``.

Exercises the owner / member / non-member / global / admin combinations across
subjects, documents and folders against the real test database, and covers
``ensure_can_set_global`` — which, since the v2 pivot (DECISIONS D2), lets any
owner publish (no longer admin-gated).
"""

import pytest
from app.models.document import Document
from app.models.folder import Folder
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.services import access
from fastapi import HTTPException

pytestmark = pytest.mark.asyncio


async def _make_user(session, email: str, *, is_admin: bool = False) -> User:
    user = User(email=email, hashed_password="x", full_name=None, is_admin=is_admin)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def _make_subject(
    session, owner: User, *, slug: str, is_global: bool = False
) -> Subject:
    subject = Subject(
        name=slug, slug=slug, owner_id=owner.id, is_global=is_global
    )
    session.add(subject)
    await session.commit()
    await session.refresh(subject)
    return subject


async def _add_member(session, subject: Subject, user: User) -> None:
    session.add(SubjectMember(subject_id=subject.id, user_id=user.id))
    await session.commit()


async def _make_document(
    session, subject: Subject, owner: User, *, is_global: bool = False
) -> Document:
    document = Document(
        subject_id=subject.id,
        filename="f.pdf",
        file_path="/tmp/f.pdf",
        total_pages=1,
        owner_id=owner.id,
        is_global=is_global,
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    return document


# --------------------------------------------------------------------------- #
# subject_accessible
# --------------------------------------------------------------------------- #


async def test_subject_accessible_owner(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    subject = await _make_subject(db_session, owner, slug="s-owner")
    assert await access.subject_accessible(db_session, subject, owner) is True


async def test_subject_accessible_member(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    member = await _make_user(db_session, "member@x.com")
    subject = await _make_subject(db_session, owner, slug="s-member")
    await _add_member(db_session, subject, member)
    assert await access.subject_accessible(db_session, subject, member) is True


async def test_subject_not_accessible_to_non_member(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="s-priv")
    assert await access.subject_accessible(db_session, subject, stranger) is False


async def test_global_subject_accessible_to_anyone(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="s-global", is_global=True)
    assert await access.subject_accessible(db_session, subject, stranger) is True


async def test_require_subject_access_denied_raises_403(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="s-403")
    with pytest.raises(HTTPException) as exc:
        await access.require_subject_access(
            db_session, subject_id=subject.id, user=stranger
        )
    assert exc.value.status_code == 403


async def test_require_subject_access_missing_raises_404(db_session):
    user = await _make_user(db_session, "u@x.com")
    with pytest.raises(HTTPException) as exc:
        await access.require_subject_access(db_session, subject_id=999999, user=user)
    assert exc.value.status_code == 404


# --------------------------------------------------------------------------- #
# document_accessible
# --------------------------------------------------------------------------- #


async def test_document_accessible_owner(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    subject = await _make_subject(db_session, owner, slug="d-owner")
    doc = await _make_document(db_session, subject, owner)
    assert await access.document_accessible(db_session, doc, owner) is True


async def test_document_accessible_via_subject_membership(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    member = await _make_user(db_session, "member@x.com")
    subject = await _make_subject(db_session, owner, slug="d-member")
    await _add_member(db_session, subject, member)
    doc = await _make_document(db_session, subject, owner)
    assert await access.document_accessible(db_session, doc, member) is True


async def test_document_not_accessible_to_non_member(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="d-priv")
    doc = await _make_document(db_session, subject, owner)
    assert await access.document_accessible(db_session, doc, stranger) is False


async def test_global_document_accessible_to_anyone(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="d-global")
    doc = await _make_document(db_session, subject, owner, is_global=True)
    assert await access.document_accessible(db_session, doc, stranger) is True


async def test_require_document_access_denied_raises_403(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="d-403")
    doc = await _make_document(db_session, subject, owner)
    with pytest.raises(HTTPException) as exc:
        await access.require_document_access(db_session, doc.id, stranger)
    assert exc.value.status_code == 403


async def test_require_document_owner_non_owner_raises_403(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    member = await _make_user(db_session, "member@x.com")
    subject = await _make_subject(db_session, owner, slug="d-own")
    await _add_member(db_session, subject, member)
    doc = await _make_document(db_session, subject, owner)
    # A member can read but is not the owner -> owner-only action is forbidden.
    with pytest.raises(HTTPException) as exc:
        await access.require_document_owner(db_session, doc.id, member)
    assert exc.value.status_code == 403


# --------------------------------------------------------------------------- #
# visible_document_ids (per-document visibility — DECISIONS D2 / CONTRACTS C5)
# --------------------------------------------------------------------------- #


async def test_visible_document_ids_owner_unrestricted(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    subject = await _make_subject(db_session, owner, slug="vis-owner", is_global=True)
    await _make_document(db_session, subject, owner, is_global=False)
    await _make_document(db_session, subject, owner, is_global=True)
    # None => unrestricted: the owner sees every document.
    assert await access.visible_document_ids(db_session, subject, owner.id) is None


async def test_visible_document_ids_member_unrestricted(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    member = await _make_user(db_session, "member@x.com")
    subject = await _make_subject(db_session, owner, slug="vis-member", is_global=True)
    await _add_member(db_session, subject, member)
    await _make_document(db_session, subject, owner, is_global=False)
    assert await access.visible_document_ids(db_session, subject, member.id) is None


async def test_visible_document_ids_non_member_only_global(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="vis-pub", is_global=True)
    private_doc = await _make_document(db_session, subject, owner, is_global=False)
    shared_doc = await _make_document(db_session, subject, owner, is_global=True)
    # A community browser (non-member) sees ONLY the shared (is_global) doc.
    visible = await access.visible_document_ids(db_session, subject, stranger.id)
    assert visible == [shared_doc.id]
    assert private_doc.id not in visible


# --------------------------------------------------------------------------- #
# folders (access is inherited from the subject)
# --------------------------------------------------------------------------- #


async def test_folder_subject_access_matrix(db_session):
    owner = await _make_user(db_session, "owner@x.com")
    member = await _make_user(db_session, "member@x.com")
    stranger = await _make_user(db_session, "stranger@x.com")
    subject = await _make_subject(db_session, owner, slug="f-sub")
    await _add_member(db_session, subject, member)

    folder = Folder(subject_id=subject.id, name="root", owner_id=owner.id)
    db_session.add(folder)
    await db_session.commit()
    await db_session.refresh(folder)

    # Access to a folder is exactly access to its subject.
    assert await access.subject_accessible(db_session, subject, owner) is True
    assert await access.subject_accessible(db_session, subject, member) is True
    assert await access.subject_accessible(db_session, subject, stranger) is False
    # And the folder truly belongs to that subject.
    assert folder.subject_id == subject.id


# --------------------------------------------------------------------------- #
# ensure_can_set_global (open to any owner since the v2 pivot — DECISIONS D2)
# --------------------------------------------------------------------------- #


async def test_ensure_can_set_global_allows_admin(db_session):
    admin = await _make_user(db_session, "admin@x.com", is_admin=True)
    # Admins retain their powers — publishing is still fine.
    access.ensure_can_set_global(admin, True)


async def test_ensure_can_set_global_allows_non_admin(db_session):
    # v2 reversal: a non-admin owner may now publish their own content. The
    # owner check lives in the callers, so this guard no longer raises.
    plebe = await _make_user(db_session, "plebe@x.com")
    access.ensure_can_set_global(plebe, True)


async def test_ensure_can_set_global_allows_non_admin_when_false(db_session):
    plebe = await _make_user(db_session, "plebe@x.com")
    # Keeping content private is (and always was) allowed.
    access.ensure_can_set_global(plebe, False)


# --------------------------------------------------------------------------- #
# require_user_gemini_key
# --------------------------------------------------------------------------- #


def test_require_user_gemini_key_missing_raises_403():
    # Pure logic — a detached User with no stored key. No DB needed, so nothing
    # is left dirty in a session.
    user = User(email="nokey@x.com", hashed_password="x")
    with pytest.raises(HTTPException) as exc:
        access.require_user_gemini_key(user)
    assert exc.value.status_code == 403


def test_require_user_gemini_key_undecryptable_raises_403():
    # A stored blob that cannot be decrypted must be treated as "no key" (403),
    # never a 500. Detached instance so the session-teardown truncate is unaffected.
    user = User(
        email="badkey@x.com",
        hashed_password="x",
        gemini_api_key_encrypted="not-a-valid-fernet-token",
    )
    with pytest.raises(HTTPException) as exc:
        access.require_user_gemini_key(user)
    assert exc.value.status_code == 403
