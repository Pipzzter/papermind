"""API tests for the documents upload / status / re-ingest endpoints.

These are DB-backed (real Postgres via the shared ``api_client``/``db_session``
fixtures) but never touch Gemini or the real embedder: the ingestion queue is
replaced with a fake that only records enqueued document ids, so uploads are
validated end-to-end without running the background pipeline.
"""

import io
from pathlib import Path

import fitz  # PyMuPDF
import pytest
from app.api.v1.routers import documents as documents_router
from app.core.security import create_access_token, encrypt_secret
from app.models.subject import Subject
from app.models.user import User

# Monotonic counter for unique emails/slugs within a run.
_UNIQ = iter(range(1, 1_000_000))


class _FakeQueue:
    """Stand-in for the ingestion queue: records enqueues, runs nothing."""

    def __init__(self) -> None:
        self.enqueued: list[tuple[int, str | None]] = []
        self.running = True

    async def enqueue(self, document_id: int, api_key=None) -> None:
        self.enqueued.append((document_id, api_key))


def _make_pdf_bytes(pages: int = 1) -> bytes:
    """Return bytes of a minimal valid multi-page PDF (starts with %PDF-)."""
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1}")
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def fake_queue(monkeypatch):
    """Replace the module-level ingestion queue with a recording fake."""
    queue = _FakeQueue()
    monkeypatch.setattr(
        documents_router, "get_ingestion_queue", lambda: queue
    )
    return queue


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    """Point the router's UPLOAD_DIR at a temp dir so tests don't touch static/."""
    d = tmp_path / "uploads"
    d.mkdir()
    monkeypatch.setattr(documents_router, "UPLOAD_DIR", d)
    return d


async def _make_user_and_subject(
    db_session, *, with_key: bool = True, is_admin: bool = False
) -> tuple[User, Subject, dict]:
    """Create a user (optionally with a Gemini key) + owned subject; return auth header."""
    n = next(_UNIQ)
    user = User(
        email=f"u{n}@example.com",
        hashed_password="x",
        full_name="Tester",
    )
    if with_key:
        user.gemini_api_key_encrypted = encrypt_secret("fake-gemini-key")
    db_session.add(user)
    await db_session.flush()
    if is_admin:
        # Simulate the admin flag Session 1 will add; harmless if unmapped.
        try:
            user.is_admin = True
        except Exception:  # pragma: no cover
            pass

    subject = Subject(name="Algorithms", slug=f"algo-{n}", owner_id=user.id)
    db_session.add(subject)
    await db_session.commit()

    token = create_access_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}
    return user, subject, headers


@pytest.mark.asyncio
async def test_upload_returns_202_pending_with_uuid_storage(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    pdf = _make_pdf_bytes(pages=2)
    files = {"file": ("lecture notes.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 202
    body = resp.json()
    # Display filename preserved; status pending; page_count known.
    assert body["filename"] == "lecture notes.pdf"
    assert body["status"] == "pending"
    assert body["total_pages"] == 2
    assert body["page_count"] == 2
    assert body["pages_processed"] == 0

    # The document was enqueued exactly once with the user's decrypted key.
    assert len(fake_queue.enqueued) == 1
    assert fake_queue.enqueued[0][0] == body["id"]
    assert fake_queue.enqueued[0][1] == "fake-gemini-key"

    # Stored file exists under a uuid name (NOT the client filename) ending .pdf.
    stored = list((upload_dir / str(subject.id)).glob("*.pdf"))
    assert len(stored) == 1
    assert stored[0].name != "lecture notes.pdf"
    assert stored[0].stem != "lecture notes"


@pytest.mark.asyncio
async def test_upload_path_traversal_filename_neutralized(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": (r"..\..\evil.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 202
    # No file escaped the subject dir; exactly one uuid file lives inside it.
    subject_dir = upload_dir / str(subject.id)
    stored = list(subject_dir.glob("*.pdf"))
    assert len(stored) == 1
    # Nothing was written outside the uploads root.
    assert Path(stored[0]).resolve().is_relative_to(upload_dir.resolve())
    # No literal "evil.pdf" anywhere under the uploads root.
    assert not any(p.name == "evil.pdf" for p in upload_dir.rglob("*"))


@pytest.mark.asyncio
async def test_upload_non_pdf_magic_bytes_rejected_422(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    # .pdf extension but not PDF content.
    files = {"file": ("fake.pdf", io.BytesIO(b"GIF89a not a pdf"), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 422
    assert fake_queue.enqueued == []
    # No orphan file left behind.
    subject_dir = upload_dir / str(subject.id)
    assert list(subject_dir.glob("*.pdf")) == []


@pytest.mark.asyncio
async def test_upload_oversize_rejected_413(
    api_client, db_session, fake_queue, upload_dir, monkeypatch
):
    _, subject, headers = await _make_user_and_subject(db_session)

    # Shrink the limit so a small PDF trips it (avoids building a 50MB file).
    from app.api.v1.routers import documents as docs

    real_get_settings = docs.get_settings

    class _Settings:
        max_upload_size_mb = 0  # 0 MB -> anything non-empty is too big
        max_pdf_pages = 300

    monkeypatch.setattr(docs, "get_settings", lambda: _Settings())

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": ("big.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 413
    assert fake_queue.enqueued == []
    assert list((upload_dir / str(subject.id)).glob("*.pdf")) == []
    # sanity: restore not needed (monkeypatch auto-reverts), but reference it
    assert real_get_settings is not None


@pytest.mark.asyncio
async def test_upload_too_many_pages_rejected_413(
    api_client, db_session, fake_queue, upload_dir, monkeypatch
):
    _, subject, headers = await _make_user_and_subject(db_session)

    from app.api.v1.routers import documents as docs

    class _Settings:
        max_upload_size_mb = 50
        max_pdf_pages = 1

    monkeypatch.setattr(docs, "get_settings", lambda: _Settings())

    pdf = _make_pdf_bytes(pages=3)
    files = {"file": ("many.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 413
    assert fake_queue.enqueued == []
    # PDF was opened then rejected: no orphan file remains.
    assert list((upload_dir / str(subject.id)).glob("*.pdf")) == []


@pytest.mark.asyncio
async def test_upload_duplicate_display_names_coexist(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    pdf = _make_pdf_bytes(pages=1)
    for _ in range(2):
        files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
        resp = await api_client.post(
            f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
        )
        assert resp.status_code == 202

    # Two distinct uuid files on disk, no collision, both enqueued.
    stored = list((upload_dir / str(subject.id)).glob("*.pdf"))
    assert len(stored) == 2
    assert stored[0].name != stored[1].name
    assert len(fake_queue.enqueued) == 2


@pytest.mark.asyncio
async def test_upload_without_gemini_key_403(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session, with_key=False)

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 403
    assert fake_queue.enqueued == []


@pytest.mark.asyncio
async def test_upload_is_global_allowed_for_non_admin_owner(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents",
        files=files,
        data={"is_global": "true"},
        headers=headers,
    )

    # v2 pivot (DECISIONS D2): any owner may publish their own document —
    # ensure_can_set_global no longer gates on admin. (Session 3 later refines
    # this so is_global is only honored inside a public space.)
    assert resp.status_code == 202, resp.text
    assert resp.json()["is_global"] is True
    assert len(fake_queue.enqueued) == 1


@pytest.mark.asyncio
async def test_status_endpoint_reflects_document_state(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    pdf = _make_pdf_bytes(pages=2)
    files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
    up = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )
    doc_id = up.json()["id"]

    resp = await api_client.get(
        f"/api/v1/documents/{doc_id}/status", headers=headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["document_id"] == doc_id
    assert body["status"] == "pending"
    assert body["page_count"] == 2
    assert body["pages_processed"] == 0
    assert body["total_chunks"] == 0


@pytest.mark.asyncio
async def test_reingest_409_while_processing(
    api_client, db_session, fake_queue, upload_dir
):
    from app.models.document import Document, IngestionStatus

    user, subject, headers = await _make_user_and_subject(db_session)
    doc = Document(
        subject_id=subject.id,
        filename="n.pdf",
        file_path="/tmp/n.pdf",
        total_pages=1,
        page_count=1,
        owner_id=user.id,
        status=IngestionStatus.PROCESSING,
    )
    db_session.add(doc)
    await db_session.commit()

    resp = await api_client.post(
        f"/api/v1/documents/{doc.id}/reingest", headers=headers
    )
    assert resp.status_code == 409
    assert fake_queue.enqueued == []


@pytest.mark.asyncio
async def test_reingest_resets_and_reenqueues_when_completed(
    api_client, db_session, fake_queue, upload_dir
):
    from app.models.document import Document, IngestionStatus
    from app.models.document_chunk import DocumentChunk
    from sqlalchemy import func, select

    user, subject, headers = await _make_user_and_subject(db_session)
    doc = Document(
        subject_id=subject.id,
        filename="n.pdf",
        file_path="/tmp/n.pdf",
        total_pages=1,
        page_count=1,
        pages_processed=1,
        owner_id=user.id,
        status=IngestionStatus.COMPLETED,
        error_message="old warning",
    )
    db_session.add(doc)
    await db_session.flush()
    db_session.add(
        DocumentChunk(
            document_id=doc.id,
            page_number=0,
            chunk_index=0,
            content="stale chunk",
            keywords=[],
        )
    )
    await db_session.commit()

    resp = await api_client.post(
        f"/api/v1/documents/{doc.id}/reingest", headers=headers
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "pending"
    assert body["pages_processed"] == 0
    assert body["error_message"] is None

    # Old chunks were deleted and the doc re-enqueued.
    count = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id
            )
        )
    ).scalar()
    assert count == 0
    assert fake_queue.enqueued == [(doc.id, "fake-gemini-key")]


@pytest.mark.asyncio
async def test_reingest_non_owner_forbidden(
    api_client, db_session, fake_queue, upload_dir
):
    from app.models.document import Document, IngestionStatus

    owner, subject, _ = await _make_user_and_subject(db_session)
    # A different, non-admin user with their own key.
    other = User(
        email="other@example.com",
        hashed_password="x",
        gemini_api_key_encrypted=encrypt_secret("k"),
    )
    db_session.add(other)
    await db_session.flush()
    doc = Document(
        subject_id=subject.id,
        filename="n.pdf",
        file_path="/tmp/n.pdf",
        total_pages=1,
        owner_id=owner.id,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add(doc)
    await db_session.commit()

    other_headers = {"Authorization": f"Bearer {create_access_token(other.id)}"}
    resp = await api_client.post(
        f"/api/v1/documents/{doc.id}/reingest", headers=other_headers
    )
    assert resp.status_code == 403
    assert fake_queue.enqueued == []
