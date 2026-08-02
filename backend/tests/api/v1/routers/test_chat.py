"""Integration tests for the chat router (``/api/v1/chat``).

Runs against the real pgvector test DB. The Gemini LLM and the local embedder
are mocked at their boundaries (``GeminiClient.generate_stream`` /
``generate_content_stream`` and ``HybridRetriever.search``) so no network calls
or model downloads happen. The SSE responses are consumed and parsed in-test.

Focus:
- Conversation-ownership matrix (IDOR): user B may not read / continue / rename
  / delete user A's conversation (all → 404).
- Conversation CRUD + auto-titling on first message.
- Page chat ``page_number`` bounds → 422, PDF-only → 422, per-doc visibility → 404.
- Streaming endpoint smoke (meta → delta → sources → done).
- Retrieval scope (report #10 / CONTRACTS C4): folder + document scopes reach the
  retriever's candidate set, are intersected with visibility, and are persisted
  on the conversation so reopening it restores the scope.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import AsyncIterator

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import event

from app.models.conversation import Conversation
from app.models.document import Document, FileType, IngestionStatus
from app.models.folder import Folder
from app.models.message import Message
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.schemas.chat import ChatRequest
from app.services.agents.llm_client import GeminiClient, OpenAIClient
from app.services.agents.rag_chat.agent import RagChatAgent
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
    """Stub the LLM streaming methods to yield deterministic deltas.

    Patched on BOTH concrete providers rather than on ``BaseLLMClient``: each
    subclass overrides these methods, so stubbing the base class would be
    silently ignored and the test would hit the network.
    """

    async def _fake_generate_stream(self, prompt, max_tokens=65536) -> AsyncIterator[str]:
        for piece in ["Hello", " ", "world"]:
            yield piece

    async def _fake_content_stream(
        self, contents, *, max_tokens=8192
    ) -> AsyncIterator[str]:
        for piece in ["Page", " answer"]:
            yield piece

    for client_cls in (GeminiClient, OpenAIClient):
        monkeypatch.setattr(client_cls, "generate_stream", _fake_generate_stream)
        monkeypatch.setattr(
            client_cls, "generate_content_stream", _fake_content_stream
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


async def _make_document(
    db_session,
    *,
    subject_id,
    owner_id,
    total_pages=3,
    filename="doc.pdf",
    file_type=FileType.PDF,
    is_global=False,
    folder_id=None,
) -> Document:
    doc = Document(
        subject_id=subject_id,
        folder_id=folder_id,
        filename=filename,
        file_path=f"/nonexistent/{filename}",
        file_type=file_type,
        total_pages=total_pages,
        owner_id=owner_id,
        is_global=is_global,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    return doc


async def _make_folder(
    db_session, *, subject_id, name, owner_id=1, parent_id=None
) -> Folder:
    folder = Folder(
        subject_id=subject_id, name=name, owner_id=owner_id, parent_id=parent_id
    )
    db_session.add(folder)
    await db_session.commit()
    await db_session.refresh(folder)
    return folder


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


# --------------------------------------------------------------------------- #
# Global conversation list — GET /chat/conversations (Session 4 / CONTRACTS C6)
# --------------------------------------------------------------------------- #


async def _add_message(
    db_session, *, conversation_id: int, role: str, content: str, created_at
) -> Message:
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        created_at=created_at,
    )
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)
    return msg


async def test_list_all_conversations_requires_auth(async_client):
    resp = await async_client.get("/api/v1/chat/conversations")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_list_all_conversations_owner_scoped_and_ordered(
    async_client, db_session
):
    """Caller's conversations across ALL spaces, newest-activity-first (C6).

    Ordering is by derived ``updated_at`` = max(message time) coalesced to the
    conversation's own ``created_at``. Another user's conversation must never
    appear. ``subject_name`` is joined per row.
    """
    token_a = await _register(async_client, "a-global@example.com")  # id 1
    await _register(async_client, "b-global@example.com")  # id 2

    subj1 = await _make_subject(db_session, owner_id=1, slug="g1")
    subj2 = await _make_subject(db_session, owner_id=1, slug="g2")

    t_old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    t_mid = datetime(2020, 6, 1, tzinfo=timezone.utc)
    t_new = datetime(2021, 1, 1, tzinfo=timezone.utc)

    # C1 in subj1: activity is an OLD message (older than its own created_at).
    c1 = Conversation(user_id=1, subject_id=subj1.id, title="C1")
    # C3 in subj1: NO messages -> updated_at falls back to created_at (t_mid).
    c3 = Conversation(
        user_id=1, subject_id=subj1.id, title="C3 empty", created_at=t_mid
    )
    # C2 in subj2: activity is a NEW message -> should sort first.
    c2 = Conversation(user_id=1, subject_id=subj2.id, title="C2")
    # Another user's conversation in the same (accessible) space — must be hidden.
    c_other = Conversation(user_id=2, subject_id=subj1.id, title="B secret")
    db_session.add_all([c1, c2, c3, c_other])
    await db_session.commit()
    for c in (c1, c2, c3, c_other):
        await db_session.refresh(c)

    await _add_message(
        db_session, conversation_id=c1.id, role="user", content="q1", created_at=t_old
    )
    await _add_message(
        db_session, conversation_id=c2.id, role="user", content="q2", created_at=t_new
    )

    resp = await async_client.get(
        "/api/v1/chat/conversations", headers=_auth(token_a)
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    rows = resp.json()

    # Owner-scoped: B's conversation is absent.
    titles = [r["title"] for r in rows]
    assert "B secret" not in titles
    assert len(rows) == 3

    # Newest-activity-first: C2 (2021) > C3 (2020-06, from created_at) > C1 (2020).
    assert [r["id"] for r in rows] == [c2.id, c3.id, c1.id]

    # subject_name joined per row.
    by_id = {r["id"]: r for r in rows}
    assert by_id[c1.id]["subject_name"] == subj1.name
    assert by_id[c2.id]["subject_name"] == subj2.name

    # updated_at derivation: C1 uses the message time (not its own created_at);
    # C3 (no messages) falls back to its created_at.
    assert datetime.fromisoformat(by_id[c1.id]["updated_at"]) == t_old
    assert datetime.fromisoformat(by_id[c3.id]["updated_at"]) == t_mid


# --------------------------------------------------------------------------- #
# Persistence fix — user turn committed early, partial answer saved on interrupt
# (Session 4 / DECISIONS D6 / CONTRACTS C6)
# --------------------------------------------------------------------------- #


async def test_user_turn_and_partial_answer_survive_stream_error(
    async_client, db_session, stub_retriever, monkeypatch
):
    """A mid-stream LLM failure still leaves the user turn + partial reply saved.

    The router turns the failure into a terminal `error` frame; the user message
    (committed before streaming) and whatever assistant text streamed must be
    retrievable via GET /chat/conversations/{id}.
    """

    async def _boom_after_partial(self, prompt, max_tokens=65536):
        yield "Partial "
        yield "answer"
        raise RuntimeError("gemini exploded mid-stream")

    monkeypatch.setattr(GeminiClient, "generate_stream", _boom_after_partial)

    token = await _register(async_client, "persist-err@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="perr")

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "What is X?", "subject_id": subject.id},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    events = _parse_sse(resp.text)
    names = [n for n, _ in events]
    assert names[0] == "meta"
    assert "error" in names  # failure surfaced as a terminal error frame
    conv_id = events[0][1]["conversation_id"]

    # Fetch the conversation back: user turn + partial assistant reply persisted.
    detail = await async_client.get(
        f"/api/v1/chat/conversations/{conv_id}", headers=_auth(token)
    )
    assert detail.status_code == status.HTTP_200_OK
    msgs = detail.json()["messages"]
    by_role = {m["role"]: m["content"] for m in msgs}
    assert by_role.get("user") == "What is X?"
    assert by_role.get("assistant") == "Partial answer"


async def test_partial_answer_persisted_on_abort(db_session, monkeypatch):
    """Aborting the stream (client disconnect / aclose) keeps the partial answer.

    Drives the agent generator directly: consume ``meta`` + one ``delta`` then
    ``aclose()`` it (mirrors the client dropping mid-stream). The user turn AND
    the streamed-so-far assistant text must be committed.
    """
    from app.models.user import User

    user = User(email="abort@example.com", hashed_password="x", full_name="A")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    subject = await _make_subject(db_session, owner_id=user.id, slug="abort")

    async def _slow_stream(self, prompt, max_tokens=65536):
        yield "Hello"
        yield " there"  # never reached — we abort after the first delta
        yield " world"

    async def _no_sources(self, *args, **kwargs):
        return []

    monkeypatch.setattr(GeminiClient, "generate_stream", _slow_stream)
    monkeypatch.setattr(HybridRetriever, "search", _no_sources)

    agent = RagChatAgent(GeminiClient(api_key="sk-fake"))
    gen = agent.chat_stream(
        db_session,
        ChatRequest(message="Explain abort", subject_id=subject.id),
        user_id=user.id,
    )
    first = await gen.__anext__()
    assert first["event"] == "meta"
    conv_id = first["conversation_id"]
    delta = await gen.__anext__()
    assert delta == {"event": "delta", "text": "Hello"}

    # Client drops: closing the generator raises GeneratorExit inside it, which
    # persists the partial answer before unwinding.
    await gen.aclose()

    rows = (
        await db_session.execute(
            Message.__table__.select()
            .where(Message.conversation_id == conv_id)
            .order_by(Message.created_at)
        )
    ).fetchall()
    by_role = {m.role: m.content for m in rows}
    assert by_role.get("user") == "Explain abort"
    assert by_role.get("assistant") == "Hello"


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


# --------------------------------------------------------------------------- #
# Retrieval scope — folder / document (report #10, CONTRACTS C4)
#
# Template: ``test_chat_retrieval_scopes_docs_by_visibility`` above. The retriever
# is monkeypatched and we assert on the ``document_ids`` candidate set it is
# handed, which is the single place every scope rule converges.
# --------------------------------------------------------------------------- #


@pytest.fixture()
def capture_search(monkeypatch):
    """Capture the ``document_ids`` candidate set handed to the retriever."""
    captured: dict = {}

    async def _capture(self, session, query, subject_id, *args, **kwargs):
        captured["document_ids"] = kwargs.get("document_ids")
        return []

    monkeypatch.setattr(HybridRetriever, "search", _capture)
    return captured


async def test_document_scope_passes_exactly_that_document(
    async_client, db_session, stub_llm_stream, capture_search
):
    """``document_id`` narrows retrieval to that one document and nothing else."""
    token = await _register(async_client, "docscope@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="docscope")
    wanted = await _make_document(
        db_session, subject_id=subject.id, owner_id=1, filename="wanted.pdf"
    )
    await _make_document(
        db_session, subject_id=subject.id, owner_id=1, filename="other.pdf"
    )

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "explain",
            "subject_id": subject.id,
            "document_id": wanted.id,
        },
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert capture_search["document_ids"] == [wanted.id]


async def test_folder_scope_passes_the_whole_subtree(
    async_client, db_session, stub_llm_stream, capture_search
):
    """``folder_id`` narrows to the folder AND its descendants — not the root."""
    token = await _register(async_client, "folderscope@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="folderscope")

    parent = await _make_folder(db_session, subject_id=subject.id, name="Unit 1")
    child = await _make_folder(
        db_session, subject_id=subject.id, name="Week 2", parent_id=parent.id
    )
    in_parent = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="p.pdf", folder_id=parent.id,
    )
    in_child = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="c.pdf", folder_id=child.id,
    )
    # At the space root — outside the subtree, must NOT be retrievable.
    await _make_document(
        db_session, subject_id=subject.id, owner_id=1, filename="root.pdf"
    )

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "explain",
            "subject_id": subject.id,
            "folder_id": parent.id,
        },
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert sorted(capture_search["document_ids"]) == sorted(
        [in_parent.id, in_child.id]
    )


async def test_document_scope_is_intersected_with_visibility(
    async_client, db_session, stub_llm_stream, capture_search
):
    """Naming a hidden document by id yields an EMPTY candidate set, not its text.

    A non-member browsing a PUBLIC space may reach the chat endpoint, and the
    document really is in the space — so the request is well-formed. The defence
    is the intersection with ``visible_document_ids``, which reduces the scope to
    ``[]``. Asserting the *actual* downstream behaviour: the turn still succeeds
    (200) and simply answers with no sources.
    """
    await _register(async_client, "owner-vis@example.com")  # user 1
    subject = await _make_subject(
        db_session, owner_id=1, is_global=True, slug="visscope"
    )
    hidden = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="hidden.pdf", is_global=False,
    )

    browser_token = await _register(async_client, "browser-vis@example.com")
    await _set_key(async_client, browser_token)

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "read me the secret",
            "subject_id": subject.id,
            "document_id": hidden.id,
        },
        headers=_auth(browser_token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    assert capture_search["document_ids"] == []

    events = _parse_sse(resp.text)
    sources = [data for name, data in events if name == "sources"]
    assert sources == [[]]  # answered, with nothing cited
    assert [n for n, _ in events][-1] == "done"


async def test_both_folder_and_document_scope_is_422(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    """At most ONE narrowing field (schema validator, mirrors ScopeRequest)."""
    token = await _register(async_client, "bothscope@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="bothscope")
    folder = await _make_folder(db_session, subject_id=subject.id, name="F")
    doc = await _make_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "explain",
            "subject_id": subject.id,
            "folder_id": folder.id,
            "document_id": doc.id,
        },
        headers=_auth(token),
    )
    assert resp.status_code == 422


async def test_document_scope_from_another_space_is_400(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    token = await _register(async_client, "crossdoc@example.com")
    await _set_key(async_client, token)
    subj1 = await _make_subject(db_session, owner_id=1, slug="cd1")
    subj2 = await _make_subject(db_session, owner_id=1, slug="cd2")
    doc = await _make_document(db_session, subject_id=subj2.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "hi", "subject_id": subj1.id, "document_id": doc.id},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert "does not belong" in resp.json()["detail"]


async def test_unknown_document_scope_is_404(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    token = await _register(async_client, "nodoc@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="nodoc")

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "hi", "subject_id": subject.id, "document_id": 987654},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# --------------------------------------------------------------------------- #
# Persisted conversation scope — round-trip + degradation (CONTRACTS C4)
# --------------------------------------------------------------------------- #


async def test_scope_round_trips_onto_the_conversation(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    """POST a document-scoped turn, GET it back, and the scope chip is there."""
    token = await _register(async_client, "roundtrip@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="rtrip")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1, filename="thermo.pdf"
    )

    resp = await async_client.post(
        "/api/v1/chat/",
        json={
            "message": "what is enthalpy?",
            "subject_id": subject.id,
            "document_id": doc.id,
        },
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    conv_id = _parse_sse(resp.text)[0][1]["conversation_id"]

    detail = await async_client.get(
        f"/api/v1/chat/conversations/{conv_id}", headers=_auth(token)
    )
    assert detail.status_code == status.HTTP_200_OK, detail.text
    scope = detail.json()["conversation"]["scope"]
    assert scope["kind"] == "document"
    assert scope["document_id"] == doc.id
    assert scope["label"] == "thermo.pdf"
    assert scope["folder_id"] is None


async def test_last_turn_wins_widening_back_to_the_whole_space(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    """Narrow to a document, then widen: the remembered scope really widens."""
    token = await _register(async_client, "lastturn@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="lastturn")
    doc = await _make_document(db_session, subject_id=subject.id, owner_id=1)

    first = await async_client.post(
        "/api/v1/chat/",
        json={"message": "q1", "subject_id": subject.id, "document_id": doc.id},
        headers=_auth(token),
    )
    conv_id = _parse_sse(first.text)[0][1]["conversation_id"]

    second = await async_client.post(
        "/api/v1/chat/",
        json={"message": "q2", "subject_id": subject.id, "conversation_id": conv_id},
        headers=_auth(token),
    )
    assert second.status_code == status.HTTP_200_OK, second.text

    detail = await async_client.get(
        f"/api/v1/chat/conversations/{conv_id}", headers=_auth(token)
    )
    scope = detail.json()["conversation"]["scope"]
    assert scope["kind"] == "subject"
    assert scope["label"] == "Whole space"
    # The stale id is cleared, not just shadowed by the kind.
    assert scope["document_id"] is None


async def test_deleted_scope_target_degrades_to_whole_space(
    async_client, db_session, stub_llm_stream, stub_retriever
):
    """Deleting the document must not delete — or break — the chat about it."""
    token = await _register(async_client, "degraded@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="degraded")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1, filename="doomed.pdf"
    )

    resp = await async_client.post(
        "/api/v1/chat/",
        json={"message": "q", "subject_id": subject.id, "document_id": doc.id},
        headers=_auth(token),
    )
    conv_id = _parse_sse(resp.text)[0][1]["conversation_id"]

    # ON DELETE SET NULL: the conversation survives, its FK nulls out.
    await db_session.delete(await db_session.get(Document, doc.id))
    await db_session.commit()

    detail = await async_client.get(
        f"/api/v1/chat/conversations/{conv_id}", headers=_auth(token)
    )
    assert detail.status_code == status.HTTP_200_OK, detail.text
    scope = detail.json()["conversation"]["scope"]
    assert scope == {
        "kind": "subject",
        "folder_id": None,
        "document_id": None,
        "page_number": None,
        "label": "Whole space",
    }


async def test_scope_label_hides_a_document_the_caller_can_no_longer_see(
    async_client, db_session
):
    """A user who left a space must not read hidden filenames out of history.

    Simulates "was a member, chatted a private document, then left": the scope
    columns still point at the document, but the caller is now an outsider to
    that (public) space, so the chip degrades instead of leaking ``secret.pdf``.
    """
    await _register(async_client, "sp-owner@example.com")  # user 1 owns the space
    token_b = await _register(async_client, "sp-leaver@example.com")  # user 2
    subject = await _make_subject(
        db_session, owner_id=1, is_global=True, slug="leaver"
    )
    secret = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="secret.pdf", is_global=False,
    )
    conv = await _make_conversation(
        db_session, user_id=2, subject_id=subject.id, title="old chat"
    )
    conv.set_scope("document", document_id=secret.id)
    await db_session.commit()

    # While still a member, the chip names the file.
    db_session.add(SubjectMember(subject_id=subject.id, user_id=2))
    await db_session.commit()
    as_member = await async_client.get(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token_b)
    )
    assert as_member.json()["conversation"]["scope"]["label"] == "secret.pdf"

    # After leaving, it degrades — the filename is gone from the response.
    await db_session.delete(await db_session.get(SubjectMember, (subject.id, 2)))
    await db_session.commit()
    after_leaving = await async_client.get(
        f"/api/v1/chat/conversations/{conv.id}", headers=_auth(token_b)
    )
    body = after_leaving.json()
    assert body["conversation"]["scope"]["kind"] == "subject"
    assert body["conversation"]["scope"]["label"] == "Whole space"
    assert "secret.pdf" not in after_leaving.text


# --------------------------------------------------------------------------- #
# The conversation LIST must label scopes WITHOUT an N+1
# --------------------------------------------------------------------------- #


@contextmanager
def _count_queries(engine):
    """Count SQL statements executed on ``engine`` inside the block."""
    counter = {"n": 0}

    def _on_execute(conn, cursor, statement, parameters, context, executemany):
        counter["n"] += 1

    event.listen(engine.sync_engine, "before_cursor_execute", _on_execute)
    try:
        yield counter
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _on_execute)


async def test_conversation_list_labels_scopes_without_an_n_plus_1(
    async_client, db_session, db_engine
):
    """Correct labels for every scope kind, in a query count independent of rows.

    Six conversations (two each of folder / document / page scope, all with
    DIFFERENT targets) are listed twice: once capped at the newest three, once at
    all six. The statement count must be IDENTICAL — that, and not a hand-picked
    magic number, is what proves the labels are batch-resolved.
    """
    token = await _register(async_client, "nplus1@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="nplus1")

    folders = [
        await _make_folder(db_session, subject_id=subject.id, name=f"Unit {i}")
        for i in (1, 2)
    ]
    docs = [
        await _make_document(
            db_session, subject_id=subject.id, owner_id=1, filename=f"d{i}.pdf"
        )
        for i in (1, 2)
    ]
    pages = [
        await _make_document(
            db_session, subject_id=subject.id, owner_id=1, filename=f"p{i}.pdf"
        )
        for i in (1, 2)
    ]

    # Created oldest-first; the list is newest-id-first, so limit=3 slices off
    # exactly one conversation of each scope kind.
    specs = [
        ("folder", {"folder_id": folders[0].id}),
        ("document", {"document_id": docs[0].id}),
        ("page", {"document_id": pages[0].id, "page_number": 6}),
        ("folder", {"folder_id": folders[1].id}),
        ("document", {"document_id": docs[1].id}),
        ("page", {"document_id": pages[1].id, "page_number": 0}),
    ]
    for kind, kwargs in specs:
        conv = await _make_conversation(
            db_session, user_id=1, subject_id=subject.id, title=f"{kind} chat"
        )
        conv.set_scope(kind, **kwargs)
    await db_session.commit()

    with _count_queries(db_engine) as small:
        resp_small = await async_client.get(
            "/api/v1/chat/conversations?limit=3", headers=_auth(token)
        )
    with _count_queries(db_engine) as large:
        resp_large = await async_client.get(
            "/api/v1/chat/conversations?limit=6", headers=_auth(token)
        )

    assert resp_small.status_code == status.HTTP_200_OK, resp_small.text
    assert resp_large.status_code == status.HTTP_200_OK, resp_large.text
    assert len(resp_small.json()) == 3
    assert len(resp_large.json()) == 6

    # Doubling the rows (and the distinct scope targets) costs zero extra queries.
    assert small["n"] == large["n"], (
        f"scope labelling is O(rows): {small['n']} queries for 3 conversations "
        f"vs {large['n']} for 6"
    )

    rows = resp_large.json()
    labels = sorted(row["scope"]["label"] for row in rows)
    assert labels == sorted(
        ["Unit 1", "Unit 2", "d1.pdf", "d2.pdf", "p1.pdf · p.7", "p2.pdf · p.1"]
    )
    kinds = sorted(row["scope"]["kind"] for row in rows)
    assert kinds == ["document", "document", "folder", "folder", "page", "page"]


# --------------------------------------------------------------------------- #
# Page chat — PDF-only (422) and per-document visibility (404)
# --------------------------------------------------------------------------- #


async def test_page_chat_on_a_non_pdf_is_422(
    async_client, db_session, stub_llm_stream
):
    """A markdown/text/image document has no pages to render.

    ``total_pages`` is 0 for these, which is FALSY — so the page-number bound
    check alone let page 0 through to ``PdfRenderer``.
    """
    token = await _register(async_client, "nonpdf@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="nonpdf")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="notes.md", file_type=FileType.MARKDOWN, total_pages=0,
    )

    resp = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "explain", "document_id": doc.id, "page_number": 0},
        headers=_auth(token),
    )
    assert resp.status_code == 422
    assert "PDF" in resp.json()["detail"]


async def test_page_chat_on_a_hidden_document_in_a_public_space_is_404(
    async_client, db_session, stub_llm_stream, monkeypatch
):
    """The inherited W0-B fix: page chat used the permissive document guard.

    ``require_document_access`` is satisfied by ``subject_accessible`` alone, so
    a non-member of a PUBLIC space could page-chat an ``is_global=False``
    document by naming its id — reading private material one rendered page at a
    time. ``require_document_fetch_access`` layers per-document visibility on top
    and returns 404 (hidden, not merely forbidden).
    """
    from app.services.ingestion.pdf_renderer import PdfRenderer

    # If the guard ever regresses, this stub keeps the test a clean 200-vs-404
    # assertion instead of an incidental file-not-found error.
    monkeypatch.setattr(
        PdfRenderer, "render_page_to_bytes", lambda self, path, page: b"\x89PNG"
    )

    owner_token = await _register(async_client, "pv-owner@example.com")  # user 1
    await _set_key(async_client, owner_token)
    subject = await _make_subject(
        db_session, owner_id=1, is_global=True, slug="pagevis"
    )
    hidden = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="hidden.pdf", is_global=False,
    )
    shared = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="shared.pdf", is_global=True,
    )

    browser_token = await _register(async_client, "pv-browser@example.com")
    await _set_key(async_client, browser_token)

    denied = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "read it", "document_id": hidden.id, "page_number": 0},
        headers=_auth(browser_token),
    )
    assert denied.status_code == status.HTTP_404_NOT_FOUND

    # The shared document in the same space is still reachable by that browser,
    # so the 404 above is the visibility rule and not a blanket denial.
    allowed = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "read it", "document_id": shared.id, "page_number": 0},
        headers=_auth(browser_token),
    )
    assert allowed.status_code == status.HTTP_200_OK, allowed.text

    # And the owner still reaches their own hidden document.
    as_owner = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "read it", "document_id": hidden.id, "page_number": 0},
        headers=_auth(owner_token),
    )
    assert as_owner.status_code == status.HTTP_200_OK, as_owner.text


async def test_page_chat_persists_a_page_scope(
    async_client, db_session, stub_llm_stream, monkeypatch
):
    """A page turn remembers ``kind='page'`` with a 0-based, re-sendable index."""
    from app.services.ingestion.pdf_renderer import PdfRenderer

    monkeypatch.setattr(
        PdfRenderer, "render_page_to_bytes", lambda self, path, page: b"\x89PNG"
    )

    token = await _register(async_client, "pagescope@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="pagescope")
    doc = await _make_document(
        db_session, subject_id=subject.id, owner_id=1,
        filename="atlas.pdf", total_pages=10,
    )

    resp = await async_client.post(
        "/api/v1/chat/page",
        json={"message": "explain", "document_id": doc.id, "page_number": 6},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text
    conv_id = _parse_sse(resp.text)[0][1]["conversation_id"]

    detail = await async_client.get(
        f"/api/v1/chat/conversations/{conv_id}", headers=_auth(token)
    )
    scope = detail.json()["conversation"]["scope"]
    assert scope["kind"] == "page"
    assert scope["document_id"] == doc.id
    # 0-based on the wire (re-sendable to POST /chat/page), 1-based in the label.
    assert scope["page_number"] == 6
    assert scope["label"] == "atlas.pdf · p.7"


# --------------------------------------------------------------------------- #
# Retriever: an EMPTY document scope must never widen to the whole subject
# --------------------------------------------------------------------------- #


class _FakeResult:
    @staticmethod
    def fetchall():
        return []


class _CapturingSession:
    """Records the SQL text + bind params of each ``execute`` call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, clause, params=None):
        self.calls.append((str(clause), params or {}))
        return _FakeResult()


@pytest.mark.parametrize("method", ["_vector_search", "_bm25_search"])
async def test_empty_document_scope_still_filters(method):
    """``[]`` means "nothing in scope", NOT "no filter".

    Both low-level searches used to test ``if document_ids:`` — an empty list is
    falsy, so the WHERE clause was dropped and the search silently widened to the
    whole subject. ``search()`` short-circuits ``[]`` before reaching them, which
    is the only reason it was not exploitable; these call the private methods
    directly so the guarantee holds even if that short-circuit is ever removed.
    """
    retriever = HybridRetriever()
    session = _CapturingSession()

    if method == "_vector_search":
        await retriever._vector_search(session, [0.0, 1.0], 7, 20, [])
    else:
        await retriever._bm25_search(session, "query", 7, 20, [])

    sql, params = session.calls[0]
    assert "d.id = ANY(:document_ids)" in sql
    assert params["document_ids"] == []


@pytest.mark.parametrize("method", ["_vector_search", "_bm25_search"])
async def test_none_document_scope_applies_no_filter(method):
    """``None`` is still the "whole subject" sentinel — the other half of the rule."""
    retriever = HybridRetriever()
    session = _CapturingSession()

    if method == "_vector_search":
        await retriever._vector_search(session, [0.0, 1.0], 7, 20, None)
    else:
        await retriever._bm25_search(session, "query", 7, 20, None)

    sql, params = session.calls[0]
    assert "d.id = ANY(:document_ids)" not in sql
    assert "document_ids" not in params
