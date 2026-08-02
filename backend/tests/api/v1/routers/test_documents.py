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
    """Stand-in for the ingestion queue: records enqueues, runs nothing.

    ``provider`` rides along with the key so a queued job ingests with the same
    model the uploader picked, long after their request has finished.
    """

    def __init__(self) -> None:
        self.enqueued: list[tuple[int, str | None]] = []
        self.enqueued_providers: list[str | None] = []
        self.running = True

    async def enqueue(self, document_id: int, api_key=None, provider=None) -> None:
        self.enqueued.append((document_id, api_key))
        self.enqueued_providers.append(provider)


def _make_pdf_bytes(pages: int = 1) -> bytes:
    """Return bytes of a minimal valid multi-page PDF (starts with %PDF-)."""
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1}")
    data = doc.tobytes()
    doc.close()
    return data


# Minimal byte payloads carrying each format's real magic header. Upload
# validation only inspects the magic (or UTF-8 decodability for text/markdown);
# the ingestion pipeline is stubbed via ``fake_queue``, so these need not be
# fully valid images — just correctly-tagged.
_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
_JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
_WEBP_BYTES = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 64
_MD_BYTES = b"# Heading\n\nSome **markdown** body text.\n"
_TXT_BYTES = b"Plain text body.\n\nSecond paragraph.\n"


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
    db_session,
    *,
    with_key: bool = True,
    is_admin: bool = False,
    subject_global: bool = False,
) -> tuple[User, Subject, dict]:
    """Create a user (optionally with a Gemini key) + owned subject; return auth header.

    ``subject_global`` makes the owned space public — needed to exercise the
    per-document visibility rule (is_global is only honored in a public space).
    """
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

    subject = Subject(
        name="Algorithms", slug=f"algo-{n}", owner_id=user.id, is_global=subject_global
    )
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
async def test_upload_is_global_honored_in_public_space(
    api_client, db_session, fake_queue, upload_dir
):
    # v2 pivot (DECISIONS D2): any owner may publish their own document —
    # ensure_can_set_global no longer gates on admin — AND is_global is honored
    # because the parent space is PUBLIC.
    _, subject, headers = await _make_user_and_subject(db_session, subject_global=True)

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents",
        files=files,
        data={"is_global": "true"},
        headers=headers,
    )

    assert resp.status_code == 202, resp.text
    assert resp.json()["is_global"] is True
    assert len(fake_queue.enqueued) == 1


@pytest.mark.asyncio
async def test_upload_is_global_forced_false_in_private_space(
    api_client, db_session, fake_queue, upload_dir
):
    # Per-document visibility (DECISIONS D2): in a PRIVATE space every document is
    # private, so an is_global=true request is silently forced to False.
    _, subject, headers = await _make_user_and_subject(db_session, subject_global=False)

    pdf = _make_pdf_bytes(pages=1)
    files = {"file": ("notes.pdf", io.BytesIO(pdf), "application/pdf")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents",
        files=files,
        data={"is_global": "true"},
        headers=headers,
    )

    assert resp.status_code == 202, resp.text
    assert resp.json()["is_global"] is False
    assert len(fake_queue.enqueued) == 1


# --- Multi-format upload (DECISIONS D7 / CONTRACTS C5) ----------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "filename,content,expected_type,expected_ext",
    [
        ("notes.md", _MD_BYTES, "markdown", ".md"),
        ("notes.markdown", _MD_BYTES, "markdown", ".markdown"),
        ("notes.txt", _TXT_BYTES, "text", ".txt"),
        ("scan.png", _PNG_BYTES, "image", ".png"),
        ("scan.jpg", _JPEG_BYTES, "image", ".jpg"),
        ("scan.jpeg", _JPEG_BYTES, "image", ".jpeg"),
        ("scan.webp", _WEBP_BYTES, "image", ".webp"),
    ],
)
async def test_upload_accepts_each_format(
    api_client,
    db_session,
    fake_queue,
    upload_dir,
    filename,
    content,
    expected_type,
    expected_ext,
):
    _, subject, headers = await _make_user_and_subject(db_session)

    files = {"file": (filename, io.BytesIO(content), "application/octet-stream")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["file_type"] == expected_type
    assert body["filename"] == filename
    # Non-PDF formats are a single unit (no PyMuPDF probe).
    assert body["total_pages"] == 1
    assert body["page_count"] == 1
    assert body["status"] == "pending"
    assert len(fake_queue.enqueued) == 1

    # Stored under a uuid name preserving the REAL extension (not the client name).
    stored = list((upload_dir / str(subject.id)).glob(f"*{expected_ext}"))
    assert len(stored) == 1
    assert stored[0].name != filename


@pytest.mark.asyncio
async def test_upload_unsupported_extension_rejected_400(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    files = {"file": ("malware.exe", io.BytesIO(b"MZ\x00\x00"), "application/octet-stream")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 400
    assert fake_queue.enqueued == []
    # Nothing written to disk.
    assert list((upload_dir / str(subject.id)).glob("*")) == [] or not (
        upload_dir / str(subject.id)
    ).exists()


@pytest.mark.asyncio
async def test_upload_image_bad_magic_rejected_422(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    # .png extension but the bytes are not a PNG (wrong magic).
    files = {"file": ("fake.png", io.BytesIO(b"GIF89a not a png"), "image/png")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 422
    assert fake_queue.enqueued == []
    assert list((upload_dir / str(subject.id)).glob("*.png")) == []


@pytest.mark.asyncio
async def test_upload_text_invalid_utf8_rejected_422(
    api_client, db_session, fake_queue, upload_dir
):
    _, subject, headers = await _make_user_and_subject(db_session)

    # A .txt whose bytes are not valid UTF-8 (0xFF is never a valid start byte).
    files = {"file": ("bad.txt", io.BytesIO(b"ok then \xff\xfe broken"), "text/plain")}
    resp = await api_client.post(
        f"/api/v1/subjects/{subject.id}/documents", files=files, headers=headers
    )

    assert resp.status_code == 422
    assert fake_queue.enqueued == []
    assert list((upload_dir / str(subject.id)).glob("*.txt")) == []


@pytest.mark.asyncio
async def test_list_documents_per_doc_visibility_in_public_space(
    api_client, db_session, fake_queue, upload_dir
):
    """List filters "Only me" docs for non-members of a public space (D2/C5)."""
    from app.models.document import Document, IngestionStatus
    from app.models.subject_member import SubjectMember

    owner, subject, owner_headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    shared = Document(
        subject_id=subject.id, filename="shared.pdf", file_path="/tmp/s.pdf",
        total_pages=1, owner_id=owner.id, is_global=True,
        status=IngestionStatus.COMPLETED,
    )
    private = Document(
        subject_id=subject.id, filename="private.pdf", file_path="/tmp/p.pdf",
        total_pages=1, owner_id=owner.id, is_global=False,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add_all([shared, private])
    await db_session.commit()
    await db_session.refresh(shared)
    await db_session.refresh(private)

    # Owner sees BOTH documents.
    r = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=owner_headers
    )
    assert r.status_code == 200
    assert {d["id"] for d in r.json()["documents"]} == {shared.id, private.id}

    # A non-member community user sees ONLY the shared doc.
    n = next(_UNIQ)
    stranger = User(email=f"stranger{n}@example.com", hashed_password="x")
    db_session.add(stranger)
    await db_session.commit()
    stranger_headers = {
        "Authorization": f"Bearer {create_access_token(stranger.id)}"
    }
    r2 = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=stranger_headers
    )
    assert r2.status_code == 200
    assert {d["id"] for d in r2.json()["documents"]} == {shared.id}

    # An explicit member sees BOTH again.
    member = User(email=f"member{n}@example.com", hashed_password="x")
    db_session.add(member)
    await db_session.flush()
    db_session.add(SubjectMember(subject_id=subject.id, user_id=member.id))
    await db_session.commit()
    member_headers = {"Authorization": f"Bearer {create_access_token(member.id)}"}
    r3 = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=member_headers
    )
    assert r3.status_code == 200
    assert {d["id"] for d in r3.json()["documents"]} == {shared.id, private.id}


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


# --- PATCH /documents/{id}: folder + visibility (CONTRACTS C2) --------------


async def _make_doc(
    db_session, subject, owner, *, is_global: bool = False, folder_id: int | None = None
):
    """Insert a completed document directly (no upload round-trip needed here)."""
    from app.models.document import Document, IngestionStatus

    doc = Document(
        subject_id=subject.id,
        folder_id=folder_id,
        filename="doc.pdf",
        file_path="/tmp/doc.pdf",
        total_pages=1,
        page_count=1,
        owner_id=owner.id,
        is_global=is_global,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    return doc


async def _make_folder(db_session, subject, owner, name="F"):
    from app.models.folder import Folder

    folder = Folder(subject_id=subject.id, name=name, owner_id=owner.id)
    db_session.add(folder)
    await db_session.commit()
    await db_session.refresh(folder)
    return folder


async def _make_member(db_session, subject, *, join: bool = True):
    """A second user, optionally an explicit member of ``subject``."""
    from app.models.subject_member import SubjectMember

    n = next(_UNIQ)
    other = User(email=f"other{n}@example.com", hashed_password="x")
    db_session.add(other)
    await db_session.flush()
    if join:
        db_session.add(SubjectMember(subject_id=subject.id, user_id=other.id))
    await db_session.commit()
    await db_session.refresh(other)
    headers = {"Authorization": f"Bearer {create_access_token(other.id)}"}
    return other, headers


@pytest.mark.asyncio
async def test_patch_is_global_only_leaves_folder_untouched(
    api_client, db_session, fake_queue, upload_dir
):
    """Sending only ``is_global`` must not disturb the document's filing."""
    owner, subject, headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    folder = await _make_folder(db_session, subject, owner)
    doc = await _make_doc(db_session, subject, owner, folder_id=folder.id)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": True}, headers=headers
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_global"] is True
    # The regression that matters: folder_id was absent, so it must survive.
    assert body["folder_id"] == folder.id


@pytest.mark.asyncio
async def test_patch_explicit_null_folder_moves_to_root_and_keeps_visibility(
    api_client, db_session, fake_queue, upload_dir
):
    """``{"folder_id": null}`` means root — the absent-vs-null guard, other way."""
    owner, subject, headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    folder = await _make_folder(db_session, subject, owner)
    doc = await _make_doc(
        db_session, subject, owner, folder_id=folder.id, is_global=True
    )

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"folder_id": None}, headers=headers
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["folder_id"] is None
    # is_global was absent from the body, so it must be left alone.
    assert body["is_global"] is True


@pytest.mark.asyncio
async def test_patch_empty_body_changes_nothing(
    api_client, db_session, fake_queue, upload_dir
):
    owner, subject, headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    folder = await _make_folder(db_session, subject, owner)
    doc = await _make_doc(
        db_session, subject, owner, folder_id=folder.id, is_global=True
    )

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={}, headers=headers
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["folder_id"] == folder.id
    assert resp.json()["is_global"] is True


@pytest.mark.asyncio
async def test_patch_moves_into_folder_and_rejects_foreign_folder(
    api_client, db_session, fake_queue, upload_dir
):
    owner, subject, headers = await _make_user_and_subject(db_session)
    folder = await _make_folder(db_session, subject, owner)
    doc = await _make_doc(db_session, subject, owner)

    moved = await api_client.patch(
        f"/api/v1/documents/{doc.id}",
        json={"folder_id": folder.id},
        headers=headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["folder_id"] == folder.id

    # A folder from a different space is a 400, not a cross-space move.
    n = next(_UNIQ)
    other_subject = Subject(name="Other", slug=f"other-{n}", owner_id=owner.id)
    db_session.add(other_subject)
    await db_session.commit()
    await db_session.refresh(other_subject)
    foreign = await _make_folder(db_session, other_subject, owner, name="Foreign")

    bad = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"folder_id": foreign.id}, headers=headers
    )
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_patch_is_global_true_in_private_space_400(
    api_client, db_session, fake_queue, upload_dir
):
    """Unlike upload, PATCH refuses rather than silently coercing (C2)."""
    owner, subject, headers = await _make_user_and_subject(
        db_session, subject_global=False
    )
    doc = await _make_doc(db_session, subject, owner)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": True}, headers=headers
    )

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Visibility only applies in public spaces."
    # Unchanged in the DB.
    await db_session.refresh(doc)
    assert doc.is_global is False


@pytest.mark.asyncio
async def test_patch_is_global_false_in_private_space_allowed(
    api_client, db_session, fake_queue, upload_dir
):
    """Setting the flag to its inert value is a harmless no-op, not a 400."""
    owner, subject, headers = await _make_user_and_subject(
        db_session, subject_global=False
    )
    doc = await _make_doc(db_session, subject, owner)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": False}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_global"] is False


@pytest.mark.asyncio
async def test_space_owner_may_flip_a_members_document(
    api_client, db_session, fake_queue, upload_dir
):
    """Curating your own public space is legitimate — space owner is allowed."""
    owner, subject, owner_headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    member, _ = await _make_member(db_session, subject)
    doc = await _make_doc(db_session, subject, member, is_global=True)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": False}, headers=owner_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_global"] is False


@pytest.mark.asyncio
async def test_unrelated_member_may_not_flip_visibility_403(
    api_client, db_session, fake_queue, upload_dir
):
    """A member can READ the doc but must not republish someone else's upload."""
    owner, subject, _ = await _make_user_and_subject(db_session, subject_global=True)
    doc = await _make_doc(db_session, subject, owner, is_global=False)
    _, member_headers = await _make_member(db_session, subject)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": True}, headers=member_headers
    )
    assert resp.status_code == 403
    await db_session.refresh(doc)
    assert doc.is_global is False


@pytest.mark.asyncio
async def test_member_may_still_move_a_document_between_folders(
    api_client, db_session, fake_queue, upload_dir
):
    """The 403 above is scoped to visibility — filing keeps its old permission."""
    owner, subject, _ = await _make_user_and_subject(db_session, subject_global=True)
    folder = await _make_folder(db_session, subject, owner)
    doc = await _make_doc(db_session, subject, owner)
    _, member_headers = await _make_member(db_session, subject)

    resp = await api_client.patch(
        f"/api/v1/documents/{doc.id}",
        json={"folder_id": folder.id},
        headers=member_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["folder_id"] == folder.id


@pytest.mark.asyncio
async def test_flipping_to_members_only_hides_doc_from_non_member(
    api_client, db_session, fake_queue, upload_dir
):
    """End-to-end: the flag actually changes what a public-space visitor sees."""
    owner, subject, owner_headers = await _make_user_and_subject(
        db_session, subject_global=True
    )
    doc = await _make_doc(db_session, subject, owner, is_global=True)

    n = next(_UNIQ)
    stranger = User(email=f"visitor{n}@example.com", hashed_password="x")
    db_session.add(stranger)
    await db_session.commit()
    stranger_headers = {"Authorization": f"Bearer {create_access_token(stranger.id)}"}

    # While shared: visible in the listing and its status is readable.
    listed = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=stranger_headers
    )
    assert doc.id in {d["id"] for d in listed.json()["documents"]}
    assert (
        await api_client.get(
            f"/api/v1/documents/{doc.id}/status", headers=stranger_headers
        )
    ).status_code == 200

    flip = await api_client.patch(
        f"/api/v1/documents/{doc.id}", json={"is_global": False}, headers=owner_headers
    )
    assert flip.status_code == 200, flip.text

    # Now gone from the listing...
    listed2 = await api_client.get(
        f"/api/v1/subjects/{subject.id}/documents", headers=stranger_headers
    )
    assert doc.id not in {d["id"] for d in listed2.json()["documents"]}

    # ...and the status endpoint 404s rather than leaking the filename.
    status_resp = await api_client.get(
        f"/api/v1/documents/{doc.id}/status", headers=stranger_headers
    )
    assert status_resp.status_code == 404


@pytest.mark.asyncio
async def test_status_endpoint_404s_for_non_member_on_hidden_doc(
    api_client, db_session, fake_queue, upload_dir
):
    """Leak (c): /status carried filename + page count under the loose guard."""
    owner, subject, _ = await _make_user_and_subject(db_session, subject_global=True)
    hidden = await _make_doc(db_session, subject, owner, is_global=False)

    n = next(_UNIQ)
    stranger = User(email=f"peeker{n}@example.com", hashed_password="x")
    db_session.add(stranger)
    await db_session.commit()
    stranger_headers = {"Authorization": f"Bearer {create_access_token(stranger.id)}"}

    resp = await api_client.get(
        f"/api/v1/documents/{hidden.id}/status", headers=stranger_headers
    )
    assert resp.status_code == 404
    assert "doc.pdf" not in resp.text

    # A member of the same space still gets 200 — the guard is not a blanket lock.
    _, member_headers = await _make_member(db_session, subject)
    ok = await api_client.get(
        f"/api/v1/documents/{hidden.id}/status", headers=member_headers
    )
    assert ok.status_code == 200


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
