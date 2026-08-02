"""Document attribution (``uploaded_by``) + upload/delete activity (CONTRACTS C4/C5).

Includes the key regression: a **non-owner member** uploading a document sets
``documents.owner_id`` to the UPLOADER (the member), so their ``uploaded_by``
chip is the member — not the space owner (DECISIONS D5).
"""

import io

import fitz  # PyMuPDF
import pytest
from app.api.v1.routers import documents as documents_router
from app.core.security import create_access_token, encrypt_secret
from app.models.activity_event import ActivityEvent
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from sqlalchemy import select

pytestmark = pytest.mark.asyncio

_UNIQ = iter(range(1, 1_000_000))


class _FakeQueue:
    def __init__(self) -> None:
        self.enqueued: list[tuple[int, str | None]] = []
        self.enqueued_providers: list[str | None] = []

    async def enqueue(self, document_id: int, api_key=None, provider=None) -> None:
        self.enqueued.append((document_id, api_key))
        self.enqueued_providers.append(provider)


def _pdf_bytes() -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "hi")
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def fake_queue(monkeypatch):
    queue = _FakeQueue()
    monkeypatch.setattr(documents_router, "get_ingestion_queue", lambda: queue)
    return queue


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    d = tmp_path / "uploads"
    d.mkdir()
    monkeypatch.setattr(documents_router, "UPLOAD_DIR", d)
    return d


async def _make_user(db_session, *, username: str | None = None, with_key: bool = True) -> User:
    n = next(_UNIQ)
    user = User(
        email=f"doc{n}@example.com",
        hashed_password="x",
        full_name=f"User {n}",
        username=username,
    )
    if with_key:
        user.gemini_api_key_encrypted = encrypt_secret("fake-key")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


def _headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


async def _upload(api_client, subject_id, headers, filename="lecture.pdf"):
    files = {"file": (filename, io.BytesIO(_pdf_bytes()), "application/pdf")}
    return await api_client.post(
        f"/api/v1/subjects/{subject_id}/documents", files=files, headers=headers
    )


async def test_member_upload_sets_owner_id_to_uploader(
    api_client, db_session, fake_queue, upload_dir
):
    """Regression: a non-owner MEMBER upload is attributed to the member."""
    owner = await _make_user(db_session, username="space-owner")
    member = await _make_user(db_session, username="the-member")
    subject = Subject(name="S", slug="s-attr", owner_id=owner.id, is_global=False)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    # Grant the member explicit access.
    db_session.add(SubjectMember(subject_id=subject.id, user_id=member.id))
    await db_session.commit()

    resp = await _upload(api_client, subject.id, _headers(member))
    assert resp.status_code == 202, resp.text
    body = resp.json()
    # owner_id is the UPLOADER (member), not the space owner.
    assert body["owner_id"] == member.id
    assert body["uploaded_by"]["id"] == member.id
    assert body["uploaded_by"]["username"] == "the-member"
    assert "email" not in body["uploaded_by"]

    # And the list endpoint attributes it to the member too (single joined query).
    listed = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=_headers(member)
    )
    assert listed.status_code == 200
    docs = listed.json()["documents"]
    assert len(docs) == 1
    assert docs[0]["uploaded_by"]["id"] == member.id
    assert docs[0]["uploaded_by"]["username"] == "the-member"


async def test_upload_records_document_uploaded_activity(
    api_client, db_session, fake_queue, upload_dir
):
    owner = await _make_user(db_session, username="up-owner")
    subject = Subject(name="S", slug="s-upl", owner_id=owner.id, is_global=False)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)

    resp = await _upload(api_client, subject.id, _headers(owner), filename="notes.pdf")
    assert resp.status_code == 202
    doc_id = resp.json()["id"]

    events = (
        await db_session.execute(
            select(ActivityEvent).where(ActivityEvent.subject_id == subject.id)
        )
    ).scalars().all()
    uploaded = [e for e in events if e.event_type == "document_uploaded"]
    assert len(uploaded) == 1
    assert uploaded[0].payload == {"document_id": doc_id, "filename": "notes.pdf"}
    assert uploaded[0].actor_user_id == owner.id


async def test_delete_records_document_deleted_activity(
    api_client, db_session, fake_queue, upload_dir
):
    owner = await _make_user(db_session, username="del-owner")
    subject = Subject(name="S", slug="s-del", owner_id=owner.id, is_global=False)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)

    up = await _upload(api_client, subject.id, _headers(owner), filename="gone.pdf")
    doc_id = up.json()["id"]

    dele = await api_client.delete(
        f"/api/v1/documents/{doc_id}", headers=_headers(owner)
    )
    assert dele.status_code == 204

    events = (
        await db_session.execute(
            select(ActivityEvent).where(
                ActivityEvent.subject_id == subject.id,
                ActivityEvent.event_type == "document_deleted",
            )
        )
    ).scalars().all()
    assert len(events) == 1
    assert events[0].payload == {"filename": "gone.pdf"}


async def test_list_uploaded_by_null_when_owner_deleted(
    api_client, db_session, fake_queue, upload_dir
):
    """A document whose owner row is gone renders uploaded_by=null ("Unknown")."""
    from app.models.document import Document

    viewer = await _make_user(db_session, username="viewer-x")
    subject = Subject(name="S", slug="s-orphan", owner_id=viewer.id, is_global=True)
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    # A document with a NULL owner_id (simulating ON DELETE SET NULL).
    db_session.add(
        Document(
            subject_id=subject.id,
            filename="orphan.pdf",
            file_path="/t/orphan.pdf",
            total_pages=1,
            owner_id=None,
            is_global=True,
        )
    )
    await db_session.commit()

    listed = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=_headers(viewer)
    )
    assert listed.status_code == 200
    assert listed.json()["documents"][0]["uploaded_by"] is None
