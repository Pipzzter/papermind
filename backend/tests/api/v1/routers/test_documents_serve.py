"""PDF exposure hardening: the unauthenticated static mount is gone, and the
authenticated serve endpoint enforces document access.
"""

import pytest
from app.models.document import Document
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from fastapi import status
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def _register_and_token(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _user_id(session, email: str) -> int:
    from sqlalchemy import select

    res = await session.execute(select(User).where(User.email == email))
    return res.scalar_one().id


async def _make_subject_with_doc(session, owner_id: int, tmp_path):
    subject = Subject(name="S", slug="serve-s", owner_id=owner_id, is_global=False)
    session.add(subject)
    await session.commit()
    await session.refresh(subject)

    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake pdf bytes")

    doc = Document(
        subject_id=subject.id,
        filename="doc.pdf",
        file_path=str(pdf),
        total_pages=1,
        owner_id=owner_id,
        is_global=False,
    )
    session.add(doc)
    await session.commit()
    await session.refresh(doc)
    return subject, doc


async def test_static_uploads_mount_is_gone(async_client: AsyncClient):
    # The old world-readable StaticFiles mount must no longer exist: any path
    # under it returns 404 (route not found), unauthenticated.
    resp = await async_client.get("/static/uploads/1/doc.pdf")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


async def test_authenticated_owner_can_serve_pdf(
    async_client: AsyncClient, db_session, tmp_path
):
    token = await _register_and_token(async_client, "owner@serve.com")
    owner_id = await _user_id(db_session, "owner@serve.com")
    _subject, doc = await _make_subject_with_doc(db_session, owner_id, tmp_path)

    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content == b"%PDF-1.4 fake pdf bytes"


async def test_serve_pdf_forbidden_without_access(
    async_client: AsyncClient, db_session, tmp_path
):
    owner_token = await _register_and_token(async_client, "owner2@serve.com")  # noqa: F841
    owner_id = await _user_id(db_session, "owner2@serve.com")
    _subject, doc = await _make_subject_with_doc(db_session, owner_id, tmp_path)

    stranger_token = await _register_and_token(async_client, "stranger@serve.com")
    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={"Authorization": f"Bearer {stranger_token}"},
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_serve_pdf_requires_auth(async_client: AsyncClient):
    resp = await async_client.get("/api/v1/documents/1/file")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_member_can_serve_pdf(
    async_client: AsyncClient, db_session, tmp_path
):
    owner_token = await _register_and_token(async_client, "owner3@serve.com")  # noqa: F841
    owner_id = await _user_id(db_session, "owner3@serve.com")
    subject, doc = await _make_subject_with_doc(db_session, owner_id, tmp_path)

    member_token = await _register_and_token(async_client, "member@serve.com")
    member_id = await _user_id(db_session, "member@serve.com")
    db_session.add(SubjectMember(subject_id=subject.id, user_id=member_id))
    await db_session.commit()

    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert resp.status_code == status.HTTP_200_OK


# --- Multi-format serving (Session 3; DECISIONS D7 / CONTRACTS C5) ----------


async def _make_doc_with_file(
    session, owner_id: int, tmp_path, *, file_type: str, ext: str, content: bytes
):
    subject = Subject(
        name="S", slug=f"serve-{file_type}", owner_id=owner_id, is_global=False
    )
    session.add(subject)
    await session.commit()
    await session.refresh(subject)

    path = tmp_path / f"doc{ext}"
    path.write_bytes(content)

    doc = Document(
        subject_id=subject.id,
        filename=f"doc{ext}",
        file_path=str(path),
        file_type=file_type,
        total_pages=1,
        owner_id=owner_id,
        is_global=False,
    )
    session.add(doc)
    await session.commit()
    await session.refresh(doc)
    return doc


async def test_serve_markdown_media_type(
    async_client: AsyncClient, db_session, tmp_path
):
    token = await _register_and_token(async_client, "md@serve.com")
    owner_id = await _user_id(db_session, "md@serve.com")
    doc = await _make_doc_with_file(
        db_session, owner_id, tmp_path,
        file_type="markdown", ext=".md", content=b"# Title\n\nbody",
    )
    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.headers["content-type"].startswith("text/markdown")
    assert resp.content == b"# Title\n\nbody"


async def test_serve_image_media_type(
    async_client: AsyncClient, db_session, tmp_path
):
    token = await _register_and_token(async_client, "img@serve.com")
    owner_id = await _user_id(db_session, "img@serve.com")
    doc = await _make_doc_with_file(
        db_session, owner_id, tmp_path,
        file_type="image", ext=".webp",
        content=b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 16,
    )
    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_200_OK
    assert resp.headers["content-type"] == "image/webp"


async def test_page_image_400_for_non_pdf(
    async_client: AsyncClient, db_session, tmp_path
):
    token = await _register_and_token(async_client, "txt@serve.com")
    owner_id = await _user_id(db_session, "txt@serve.com")
    doc = await _make_doc_with_file(
        db_session, owner_id, tmp_path,
        file_type="text", ext=".txt", content=b"plain text",
    )
    resp = await async_client.get(
        f"/api/v1/documents/{doc.id}/pages/0/image",
        headers={"Authorization": f"Bearer {token}"},
    )
    # Page images are PDF-only.
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "PDF" in resp.json()["detail"]
