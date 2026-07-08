"""Integration tests for the chat router (``/api/v1/chat``).

Runs against the real pgvector test DB. The Gemini LLM and the local embedder
are mocked at their boundaries (``GeminiClient.generate_stream`` /
``generate_content_stream`` and ``HybridRetriever.search``) so no network calls
or model downloads happen. The SSE responses are consumed and parsed in-test.

Focus:
- Conversation-ownership matrix (IDOR): user B may not read / continue / rename
  / delete user A's conversation (all → 404).
- Conversation CRUD + auto-titling on first message.
- Page chat ``page_number`` bounds → 422.
- Streaming endpoint smoke (meta → delta → sources → done).
"""

from __future__ import annotations

import json
from typing import AsyncIterator

import pytest
from fastapi import status
from httpx import AsyncClient

from app.models.conversation import Conversation
from app.models.document import Document
from app.models.message import Message
from app.models.subject import Subject
from app.services.agents.llm_client import GeminiClient
from app.services.agents.rag_chat.retriever import HybridRetriever

pytestmark = pytest.mark.asyncio


# --------------------------------------------------------------------------- #
# Helpers / fixtures
# --------------------------------------------------------------------------- #


async def _register(client: AsyncClient, email: str) -> str:
    """Register a user and return their bearer token."""
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _set_key(client: AsyncClient, token: str) -> None:
    """Give the user a (fake) Gemini key so chat endpoints pass the 403 gate."""
    resp = await client.put(
        "/api/v1/users/me/gemini-key",
        json={"api_key": "sk-fake-key-for-tests"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _make_subject(
    db_session, *, owner_id: int | None, is_global: bool = False, slug: str = "s"
) -> Subject:
    subject = Subject(
        name="Subject", slug=slug, owner_id=owner_id, is_global=is_global
    )
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    return subject


async def _make_conversation(
    db_session, *, user_id: int, subject_id: int, title: str | None = None
) -> Conversation:
    conv = Conversation(user_id=user_id, subject_id=subject_id, title=title)
    db_session.add(conv)
    await db_session.commit()
    await db_session.refresh(conv)
    return conv


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """Parse an SSE payload into a list of (event, json-data) tuples."""
    events: list[tuple[str, dict]] = []
    event_name: str | None = None
    for line in text.splitlines():
        if line.startswith("event:"):
            event_name = line[len("event:"):].strip()
        elif line.startswith("data:"):
            data = line[len("data:"):].strip()
            events.append((event_name or "", json.loads(data)))
            event_name = None
    return events


@pytest.fixture()
def stub_llm_stream(monkeypatch):
    """Stub the LLM streaming methods to yield deterministic deltas."""

    async def _fake_generate_stream(self, prompt, max_tokens=65536) -> AsyncIterator[str]:
        for piece in ["Hello", " ", "world"]:
            yield piece

    async def _fake_content_stream(self, contents, config=None) -> AsyncIterator[str]:
        for piece in ["Page", " answer"]:
            yield piece

    monkeypatch.setattr(GeminiClient, "generate_stream", _fake_generate_stream)
    monkeypatch.setattr(
        GeminiClient, "generate_content_stream", _fake_content_stream
    )


@pytest.fixture()
def stub_retriever(monkeypatch):
    """Stub retrieval so no embedder/model is loaded; returns no sources."""

    async def _fake_search(self, *args, **kwargs):
        return []

    monkeypatch.setattr(HybridRetriever, "search", _fake_search)


# --------------------------------------------------------------------------- #
# Streaming smoke + auto-titling
# --------------------------------------------------------------------------- #


async def test_chat_streams_meta_delta_sources_done(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    token = await _register(async_client, "streamer@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(
        db_session, owner_id=1, slug="stream-subj"
    )

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "What is entropy?", "subject_id": subject.id},
        headers=_auth(token),
    )

    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers.get("x-accel-buffering") == "no"

    events = _parse_sse(resp.text)
    names = [name for name, _ in events]
    # meta first, done last, sources before done, at least one delta.
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "sources" in names
    assert names.count("delta") >= 1

    # deltas concatenate to the stubbed answer.
    text = "".join(d["text"] for n, d in events if n == "delta")
    assert text == "Hello world"

    conv_id = events[0][1]["conversation_id"]
    # The assistant message was persisted and the conversation auto-titled.
    conv = await db_session.get(Conversation, conv_id)
    assert conv is not None
    assert conv.title == "What is entropy?"
    msgs = (
        await db_session.execute(
            Message.__table__.select().where(Message.conversation_id == conv_id)
        )
    ).fetchall()
    roles = {m.role for m in msgs}
    assert roles == {"user", "assistant"}


async def test_chat_requires_gemini_key(async_client, db_session, stub_retriever):
    token = await _register(async_client, "nokey@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="nokey-subj")

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "hi", "subject_id": subject.id},
        headers=_auth(token),
    )
    # No stream opens: a real 403 with JSON body.
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "Gemini" in resp.json()["detail"]


async def test_chat_requires_auth(async_client):
    resp = await async_client.post(
        "/api/v1/chat/", json={"message": "hi", "subject_id": 1}
    )
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_chat_retrieval_scopes_docs_by_visibility(
    async_client, db_session, stub_llm_stream, monkeypatch
):
    """Per-doc visibility (D2/C5) reaches the retriever candidate set.

    A community non-member chatting a PUBLIC space retrieves ONLY its shared
    (is_global) documents; the owner's retrieval is unrestricted (``None``).
    """
    from app.models.document import Document, IngestionStatus

    # Owner (registration id=1) with a public space: one shared + one private doc.
    owner_token = await _register(async_client, "own-scope@example.com")
    await _set_key(async_client, owner_token)
    subject = await _make_subject(
        db_session, owner_id=1, is_global=True, slug="scope-subj"
    )
    shared = Document(
        subject_id=subject.id, filename="shared.pdf", file_path="/tmp/s.pdf",
        total_pages=1, owner_id=1, is_global=True, status=IngestionStatus.COMPLETED,
    )
    private = Document(
        subject_id=subject.id, filename="private.pdf", file_path="/tmp/p.pdf",
        total_pages=1, owner_id=1, is_global=False, status=IngestionStatus.COMPLETED,
    )
    db_session.add_all([shared, private])
    await db_session.commit()
    await db_session.refresh(shared)
    await db_session.refresh(private)

    captured: dict = {}

    async def _capture_search(self, session, query, subject_id, *args, **kwargs):
        captured["document_ids"] = kwargs.get("document_ids")
        return []

    monkeypatch.setattr(HybridRetriever, "search", _capture_search)

    # A non-member community user (registration id=2) chats the public space.
    browser_token = await _register(async_client, "browser-scope@example.com")
    await _set_key(async_client, browser_token)
    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "explain", "subject_id": subject.id},
        headers=_auth(browser_token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert captured["document_ids"] == [shared.id]

    # The owner's retrieval is unrestricted (None => the whole subject).
    captured.clear()
    resp2 = await async_client.post(
        "/api/v1/chat/",
        json={"message": "explain", "subject_id": subject.id},
        headers=_auth(owner_token),
    )
    assert resp2.status_code == status.HTTP_200_OK, resp2.text
    assert captured["document_ids"] is None


# --------------------------------------------------------------------------- #
# IDOR — conversation ownership matrix
# --------------------------------------------------------------------------- #


async def test_user_b_cannot_read_user_a_conversation(async_client, db_session):
    token_a = await _register(async_client, "a-read@example.com")
    token_b = await _register(async_client, "b-read@example.com")
    # A owns subject + conversation (user ids: A=1, B=2 by registration order).
    subject = await _make_subject(db_session, owner_id=1, is_global=True, slug="rd")
    conv = await _make_conversation(
        db_session, user_id=1, subject_id=subject.id, title="A secret"
    )

    # Owner reads fine.
    ok = await async_client.get(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token_a)
    )
    assert ok.status_code == status.HTTP_200_OK

    # Non-owner B (even though subject is global/accessible) → 404.
    denied = await async_client.get(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token_b)
    )
    assert denied.status_code == status.HTTP_404_NOT_FOUND


async def test_user_b_cannot_continue_user_a_conversation(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    await _register(async_client, "a-cont@example.com")  # user A = id 1
    token_b = await _register(async_client, "b-cont@example.com")
    await _set_key(async_client, token_b)
    subject = await _make_subject(db_session, owner_id=1, is_global=True, slug="ct")
    conv = await _make_conversation(
        db_session, user_id=1, subject_id=subject.id, title="A secret"
    )

    # B tries to append to A's conversation by passing conversation_id → 404.
    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "exfiltrate",
            "subject_id": subject.id,
            "conversation_id": conv.id,
        },
        headers=_auth(token_b),
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND

    # And A's conversation gained no new messages.
    remaining = (
        await db_session.execute(
            Message.__table__.select().where(Message.conversation_id == conv.id)
        )
    ).fetchall()
    assert remaining == []


async def test_user_b_cannot_rename_or_delete_user_a_conversation(
    async_client, db_session
):
    await _register(async_client, "a-mut@example.com")  # user A = id 1
    token_b = await _register(async_client, "b-mut@example.com")
    subject = await _make_subject(db_session, owner_id=1, is_global=True, slug="mt")
    conv = await _make_conversation(
        db_session, user_id=1, subject_id=subject.id, title="Original"
    )

    rename = await async_client.patch(
        f"/api/v1/chat/conversations/{conv.id}",
        json={"title": "hacked"},
        headers=_auth(token_b),
    )
    assert rename.status_code == status.HTTP_404_NOT_FOUND

    delete = await async_client.delete(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token_b)
    )
    assert delete.status_code == status.HTTP_404_NOT_FOUND

    # Untouched.
    await db_session.refresh(conv)
    assert conv.title == "Original"


async def test_conversation_wrong_subject_is_404(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    """A conversation id from another subject must not attach to this subject."""
    token = await _register(async_client, "cross@example.com")
    await _set_key(async_client, token)
    subj1 = await _make_subject(db_session, owner_id=1, slug="x1")
    subj2 = await _make_subject(db_session, owner_id=1, slug="x2")
    conv = await _make_conversation(db_session, user_id=1, subject_id=subj1.id)

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "hi",
            "subject_id": subj2.id,  # mismatched subject
            "conversation_id": conv.id,
        },
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# --------------------------------------------------------------------------- #
# Conversation CRUD + listing privacy
# --------------------------------------------------------------------------- #


async def test_list_conversations_only_returns_own(async_client, db_session):
    token_a = await _register(async_client, "a-list@example.com")
    token_b = await _register(async_client, "b-list@example.com")
    subject = await _make_subject(db_session, owner_id=1, is_global=True, slug="ls")
    await _make_conversation(db_session, user_id=1, subject_id=subject.id, title="A1")
    await _make_conversation(db_session, user_id=2, subject_id=subject.id, title="B1")

    resp_a = await async_client.get(
        f"/api/v1/chat/subjects/{subject.id}/conversations", headers=_auth(token_a)
    )
    assert resp_a.status_code == status.HTTP_200_OK
    titles_a = {c["title"] for c in resp_a.json()}
    assert titles_a == {"A1"}

    resp_b = await async_client.get(
        f"/api/v1/chat/subjects/{subject.id}/conversations", headers=_auth(token_b)
    )
    titles_b = {c["title"] for c in resp_b.json()}
    assert titles_b == {"B1"}


async def test_rename_and_delete_conversation(async_client, db_session):
    token = await _register(async_client, "crud@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="cr")
    conv = await _make_conversation(
        db_session, user_id=1, subject_id=subject.id, title="Before"
    )

    rename = await async_client.patch(
        f"/api/v1/chat/conversations/{conv.id}",
        json={"title": "After"},
        headers=_auth(token),
    )
    assert rename.status_code == status.HTTP_200_OK
    assert rename.json()["title"] == "After"

    delete = await async_client.delete(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token)
    )
    assert delete.status_code == status.HTTP_204_NO_CONTENT

    gone = await async_client.get(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token)
    )
    assert gone.status_code == status.HTTP_404_NOT_FOUND


async def test_rename_rejects_empty_title(async_client, db_session):
    token = await _register(async_client, "empty@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="et")
    conv = await _make_conversation(db_session, user_id=1, subject_id=subject.id)

    resp = await async_client.patch(
        f"/api/v1/chat/conversations/{conv.id}",
        json={"title": ""},
        headers=_auth(token),
    )
    assert resp.status_code == 422


# --------------------------------------------------------------------------- #
# Page chat — page_number bounds
# --------------------------------------------------------------------------- #


async def _make_document(db_session, *, subject_id, owner_id, total_pages=3) -> Document:
    doc = Document(
        subject_id=subject_id,
        filename="doc.pdf",
        file_path="/nonexistent/doc.pdf",
        total_pages=total_pages,
        owner_id=owner_id,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    return doc


@pytest.mark.parametrize("bad_page", [-1, 3, 99])
async def test_page_chat_out_of_range_page_is_422(
    async_client, db_session, stub_llm_stream, bad_page
):
    token = await _register(async_client, f"page{bad_page}@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug=f"pg{bad_page}")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1, total_pages=3
    )

    resp = await async_client.post(
        "/api/v1/chat/page",
        json={
            "message": "what is this?",
            "document_id": doc.id,
            "page_number": bad_page,
        },
        headers=_auth(token),
    )
    assert resp.status_code == 422


async def test_page_chat_streams_answer(
    async_client, db_session, stub_llm_stream, monkeypatch
):
    """Valid page renders (renderer stubbed) and streams a page answer."""
    token = await _register(async_client, "pageok@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="pgok")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1, total_pages=3
    )

    # Stub the PDF render so no file I/O happens.
    from app.services.ingestion.pdf_renderer import PdfRenderer

    monkeypatch.setattr(
        PdfRenderer, "render_page_to_bytes", lambda self, path, page: b"\x89PNG"
    )

    resp = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "explain", "document_id": doc.id, "page_number": 0},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    events = _parse_sse(resp.text)
    names = [n for n, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    text = "".join(d["text"] for n, d in events if n == "delta")
    assert text == "Page answer"
