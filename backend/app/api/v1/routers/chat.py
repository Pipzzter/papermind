"""Chat API router — RAG chat and page-specific chat (all auth-protected).

Streaming protocol (Server-Sent Events)
========================================
``POST /chat/`` and ``POST /chat/page`` return ``text/event-stream`` responses.
Each SSE message is ``event: <name>\\n`` followed by one ``data: <json>\\n`` line
and a blank line. The event sequence for a successful turn is:

1. ``event: meta``    — ``{"conversation_id": <int>}`` (sent first, exactly once)
2. ``event: delta``   — ``{"text": "<chunk>"}`` (zero or more, as tokens arrive)
3. ``event: sources`` — ``[ {document_id, filename, page_number, snippet,
                            chunk_id}, ... ]`` (sent once, after generation)
4. ``event: done``    — ``{}`` (terminal marker)

If generation fails *after* streaming has begun, a terminal
``event: error`` — ``{"detail": "<message>"}`` is emitted instead of
``sources``/``done``. Failures that occur *before* the first byte (missing
subject access, no AI key at all (403), a requested provider the caller has no
key for (422), unknown/not-owned conversation, bad page number) are raised as
ordinary HTTP errors (404/403/422) with a JSON body — the
stream never opens in that case, because the router primes the generator up to
the ``meta`` event before returning ``StreamingResponse``.

Anti-buffering headers (``Cache-Control: no-cache``, ``X-Accel-Buffering: no``)
are set so reverse proxies (nginx) don't withhold chunks.
"""

import json
import logging
from typing import AsyncIterator, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import StreamingResponse

from app.api.deps import CurrentUser
from app.core.ratelimit import CHAT_RATE_LIMIT, limiter
from app.db.session import get_session
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.folder import Folder
from app.models.message import Message
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.schemas.chat import (
    ChatRequest,
    ConversationDetailResponse,
    ConversationResponse,
    ConversationScope,
    ConversationSummary,
    ConversationUpdate,
    MessageResponse,
    PageChatRequest,
    whole_space_scope,
)
from app.services.access import (
    require_document_fetch_access,
    require_folder_in_subject,
    require_subject_access,
    require_user_ai_client,
)
from app.services.agents.rag_chat.agent import RagChatAgent
from app.services.agents.rag_chat.page_agent import PageChatAgent

logger = logging.getLogger(__name__)
router = APIRouter()

# Headers that keep intermediaries (nginx, etc.) from buffering the SSE stream.
_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def _sse(event: str, data) -> str:
    """Serialise one SSE message: ``event:`` + a single JSON ``data:`` line."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _event_to_sse(ev: dict) -> str:
    """Serialise one agent event dict to an SSE wire frame."""
    name = ev["event"]
    if name == "meta":
        return _sse("meta", {"conversation_id": ev["conversation_id"]})
    if name == "delta":
        return _sse("delta", {"text": ev["text"]})
    if name == "sources":
        return _sse("sources", ev["sources"])
    if name == "done":
        return _sse("done", {})
    return _sse(name, ev.get("data", {}))


async def _require_document_in_subject(
    session: AsyncSession, *, document_id: int, subject_id: int
) -> Document:
    """Load a document and require it belong to ``subject_id``.

    404 if it does not exist, 400 if it lives in another space — the same codes
    ``study.py::_validate_scope`` returns for the identical check, so the two
    scope surfaces stay indistinguishable to the frontend.

    This is a *coherence* check, not the permission check: subject access is
    already enforced by the caller, and per-document visibility is applied later
    by intersecting with ``visible_document_ids`` in the agent.
    """
    document = (
        await session.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.subject_id != subject_id:
        raise HTTPException(
            status_code=400, detail="Document does not belong to this space"
        )
    return document


async def _resolve_scopes(
    session: AsyncSession,
    conversations: Sequence[Conversation],
    user,
) -> dict[int, ConversationScope]:
    """Resolve a display scope per conversation in a FIXED number of queries.

    This powers the global sidebar (``GET /chat/conversations``), which is
    exactly where an N+1 hurts most — so it must not be O(rows). At most four
    batched selects run regardless of how many conversations are on the page:
    the referenced folders, the referenced documents, the spaces those documents
    live in, and the caller's memberships in those spaces. Everything else is a
    dict lookup.

    Visibility is re-derived here rather than calling ``visible_document_ids``
    per conversation: that helper reduces to "is the caller the owner of, or a
    member of, this space" plus the document's own ``is_global`` flag, and both
    halves answer for every row at once.

    Degradation is deliberate and total. A scope whose target was deleted (the
    FKs are ``ON DELETE SET NULL``), was moved to another space, or is no longer
    visible to the caller reads back as ``kind='subject'`` /
    ``label='Whole space'``. Never a dangling chip — and never a filename read
    out of the history of a space the caller has since left.
    """
    folder_ids = {
        c.scope_folder_id
        for c in conversations
        if c.scope_kind == "folder" and c.scope_folder_id is not None
    }
    document_ids = {
        c.scope_document_id
        for c in conversations
        if c.scope_kind in ("document", "page") and c.scope_document_id is not None
    }

    folders: dict[int, Folder] = {}
    if folder_ids:
        rows = await session.execute(select(Folder).where(Folder.id.in_(folder_ids)))
        folders = {f.id: f for f in rows.scalars().all()}

    documents: dict[int, Document] = {}
    if document_ids:
        rows = await session.execute(
            select(Document).where(Document.id.in_(document_ids))
        )
        documents = {d.id: d for d in rows.scalars().all()}

    # Two more selects answer visibility for every referenced space at once.
    subject_ids = {d.subject_id for d in documents.values()} | {
        f.subject_id for f in folders.values()
    }
    public: set[int] = set()
    unrestricted: set[int] = set()  # owner or explicit member -> sees every doc
    if subject_ids:
        subject_rows = await session.execute(
            select(Subject.id, Subject.owner_id, Subject.is_global).where(
                Subject.id.in_(subject_ids)
            )
        )
        for subject_id, owner_id, is_global in subject_rows.all():
            if is_global:
                public.add(subject_id)
            if owner_id == user.id:
                unrestricted.add(subject_id)
        member_rows = await session.execute(
            select(SubjectMember.subject_id).where(
                SubjectMember.subject_id.in_(subject_ids),
                SubjectMember.user_id == user.id,
            )
        )
        unrestricted.update(row[0] for row in member_rows.all())

    return {
        c.id: _scope_for(c, folders, documents, public, unrestricted)
        for c in conversations
    }


def _scope_for(
    conversation: Conversation,
    folders: dict[int, Folder],
    documents: dict[int, Document],
    public: set[int],
    unrestricted: set[int],
) -> ConversationScope:
    """Build one conversation's scope from the pre-loaded lookup dicts.

    Pure and total: every path that cannot produce a trustworthy chip falls
    through to ``whole_space_scope()``. The target must still live in the
    conversation's own space, so a folder/document moved elsewhere degrades too.
    """
    kind = conversation.scope_kind

    if kind == "folder":
        folder = folders.get(conversation.scope_folder_id)
        if (
            folder is not None
            and folder.subject_id == conversation.subject_id
            and (folder.subject_id in unrestricted or folder.subject_id in public)
        ):
            return ConversationScope(
                kind="folder", folder_id=folder.id, label=folder.name
            )

    elif kind in ("document", "page"):
        document = documents.get(conversation.scope_document_id)
        visible = (
            document is not None
            and document.subject_id == conversation.subject_id
            and (document.subject_id in unrestricted or document.is_global)
        )
        if visible:
            if kind == "document":
                return ConversationScope(
                    kind="document",
                    document_id=document.id,
                    label=document.filename,
                )
            # ``scope_page_number`` is 0-based on the wire; humans count from 1.
            page_number = conversation.scope_page_number or 0
            return ConversationScope(
                kind="page",
                document_id=document.id,
                page_number=page_number,
                label=f"{document.filename} · p.{page_number + 1}",
            )

    return whole_space_scope()


async def _primed_stream(events: AsyncIterator[dict]) -> AsyncIterator[str]:
    """Prime the agent generator up to ``meta`` so pre-stream errors raise HTTP.

    Retrieval, ownership and validation all run before the first (``meta``) agent
    event is produced. By awaiting that first event *inside the endpoint* — on
    the RAW agent generator, before any error-swallowing wrapper — those failures
    (missing subject access, no key, not-owned/again conversation, bad page)
    propagate as ordinary HTTP responses (404/403/422); the stream never opens.

    Once ``meta`` is in hand we return a body generator that yields it and then
    continues draining the agent, converting any *mid-stream* failure into a
    terminal ``event: error`` frame instead of tearing the connection down.
    """
    first = await events.__anext__()  # may raise HTTPException (stream not open yet)
    first_frame = _event_to_sse(first)

    async def _gen() -> AsyncIterator[str]:
        yield first_frame
        try:
            async for ev in events:
                yield _event_to_sse(ev)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the client
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            logger.exception("Chat stream failed mid-flight")
            yield _sse("error", {"detail": detail})

    return _gen()


@router.post("/")
@limiter.limit(CHAT_RATE_LIMIT)
async def chat(
    request: Request,
    body: ChatRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """
    Send a message and stream a RAG-powered response as Server-Sent Events.

    Requires access to the subject AND a usable AI key. See the module docstring
    for the SSE event protocol.

    Retrieval scope (CONTRACTS C4) — at most one narrowing field, else 422 from
    the schema:
    - neither          -> the whole space
    - ``folder_id``    -> that folder and all its subfolders; **400** if the
      folder belongs to another space
    - ``document_id``  -> that one document; **404** if it does not exist,
      **400** if it belongs to another space (same codes as
      ``study.py::_validate_scope``, which the frontend already relies on)

    Passing a document id is NOT a way to read one: the scope is intersected
    with ``visible_document_ids`` in the agent, so naming a hidden document
    yields an empty candidate set, not its contents.

    "This page" is deliberately not expressible here — it routes to
    ``POST /chat/page``, which sends the rendered page to a vision model.

    ``body.provider`` optionally overrides which model answers this one turn; it
    is a 422 when the caller has no key for it (never a silent fallback to the
    other model). Omitted -> their default provider.

    ``request`` is required by slowapi to key the per-IP chat limit; the message
    payload is ``body``.
    """
    await require_subject_access(session, subject_id=body.subject_id, user=user)
    if body.folder_id is not None:
        await require_folder_in_subject(
            session, folder_id=body.folder_id, subject_id=body.subject_id
        )
    if body.document_id is not None:
        await _require_document_in_subject(
            session, document_id=body.document_id, subject_id=body.subject_id
        )
    client = require_user_ai_client(user, body.provider)

    agent = RagChatAgent(client)
    events = agent.chat_stream(session, body, user_id=user.id)
    stream = await _primed_stream(events)
    return StreamingResponse(
        stream, media_type="text/event-stream", headers=_SSE_HEADERS
    )


@router.post("/page")
@limiter.limit(CHAT_RATE_LIMIT)
async def chat_about_page(
    request: Request,
    body: PageChatRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """
    Ask about a specific PDF page; response is streamed as SSE.

    Requires access to the document AND a usable AI key. Sends the page image +
    neighboring page chunks to the resolved multimodal model. The document is
    loaded and access-checked once here and passed to the agent. ``page_number``
    must be a valid 0-based index for the document (else 422), and the document
    must be a PDF — page chat renders a page, so a markdown/text/image document
    is a 422 rather than a renderer crash.

    The guard is ``require_document_fetch_access``, NOT ``require_document_access``:
    the latter's ``subject_accessible`` fallback is satisfied by a public space,
    so a non-member could page-chat an ``is_global=False`` document just by
    naming its id — reading private material one page at a time. The stricter
    guard layers ``visible_document_ids`` on top and returns 404, matching the
    raw-bytes and page-image routes in ``documents.py``.

    ``body.provider`` optionally overrides the model for this turn (422 if the
    caller holds no key for it).

    ``request`` is required by slowapi to key the per-IP chat limit; the message
    payload is ``body``.
    """
    document = await require_document_fetch_access(session, body.document_id, user)
    client = require_user_ai_client(user, body.provider)

    agent = PageChatAgent(client)
    events = agent.chat_about_page_stream(
        session, body, user_id=user.id, document=document
    )
    stream = await _primed_stream(events)
    return StreamingResponse(
        stream, media_type="text/event-stream", headers=_SSE_HEADERS
    )


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_all_conversations(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=100, ge=1, le=500),
):
    """List the caller's conversations across ALL spaces (CONTRACTS C6).

    Powers the ChatGPT-style global sidebar: owner-scoped, ordered by latest
    activity (newest first). ``updated_at`` is derived per row from the latest
    message time via a correlated subquery — ``coalesce``d to the conversation's
    own ``created_at`` for an empty (no-message-yet) conversation — so no
    ``updated_at`` column / migration is needed. ``subject_name`` is joined in so
    each row can show a space subtitle in one request.

    ``scope`` (CONTRACTS C4) is resolved for the whole page by ``_resolve_scopes``
    in a fixed number of batched queries — the sidebar renders a scope chip per
    row, and naming those chips one lookup at a time is precisely the N+1 this
    endpoint must not have.
    """
    last_message_at = (
        select(func.max(Message.created_at))
        .where(Message.conversation_id == Conversation.id)
        .correlate(Conversation)
        .scalar_subquery()
    )
    updated_at = func.coalesce(last_message_at, Conversation.created_at)

    result = await session.execute(
        select(Conversation, Subject.name, updated_at.label("updated_at"))
        .join(Subject, Subject.id == Conversation.subject_id)
        .where(Conversation.user_id == user.id)
        .order_by(updated_at.desc(), Conversation.id.desc())
        .limit(limit)
    )

    rows = result.all()
    scopes = await _resolve_scopes(session, [row[0] for row in rows], user)

    return [
        ConversationSummary(
            id=conversation.id,
            subject_id=conversation.subject_id,
            subject_name=subject_name,
            title=conversation.title,
            created_at=str(conversation.created_at),
            updated_at=str(updated_at_value),
            scope=scopes[conversation.id],
        )
        for conversation, subject_name, updated_at_value in rows
    ]


async def _load_owned_conversation(
    session: AsyncSession, conversation_id: int, user
) -> Conversation:
    """Load a conversation owned by ``user`` or raise 404.

    Conversations are **private**: only their owner may read, rename or delete
    them. A missing id and a conversation owned by someone else both return 404
    (indistinguishable), so members of a shared/global subject cannot enumerate
    or read each other's chats.
    """
    result = await session.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
async def get_conversation(
    conversation_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get one of the caller's own conversations with all its messages.

    ``conversation.scope`` is what the LAST turn was scoped to, so reopening a
    chat restores "chat with this document" instead of silently widening back to
    the whole space (CONTRACTS C4).
    """
    conversation = await _load_owned_conversation(session, conversation_id, user)
    scopes = await _resolve_scopes(session, [conversation], user)

    messages_result = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    messages = messages_result.scalars().all()

    return ConversationDetailResponse(
        conversation=ConversationResponse(
            id=conversation.id,
            subject_id=conversation.subject_id,
            title=conversation.title,
            created_at=str(conversation.created_at),
            scope=scopes[conversation.id],
        ),
        messages=[
            MessageResponse(
                id=msg.id,
                role=msg.role,
                content=msg.content,
                sources=msg.sources,
                created_at=str(msg.created_at),
            )
            for msg in messages
        ],
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
)
async def rename_conversation(
    conversation_id: int,
    body: ConversationUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Rename one of the caller's own conversations (owner-only)."""
    conversation = await _load_owned_conversation(session, conversation_id, user)
    conversation.title = body.title
    await session.commit()
    await session.refresh(conversation)
    scopes = await _resolve_scopes(session, [conversation], user)
    return ConversationResponse(
        id=conversation.id,
        subject_id=conversation.subject_id,
        title=conversation.title,
        created_at=str(conversation.created_at),
        scope=scopes[conversation.id],
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conversation(
    conversation_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete one of the caller's own conversations (owner-only, 204).

    Cascade deletes its messages (``Message.conversation`` FK ``ON DELETE
    CASCADE`` / ORM ``delete-orphan``).
    """
    conversation = await _load_owned_conversation(session, conversation_id, user)
    await session.delete(conversation)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/subjects/{subject_id}/conversations",
    response_model=list[ConversationResponse],
)
async def list_conversations(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List the caller's own conversations for an accessible subject.

    Requires subject access (404/403 if the subject is missing/forbidden), then
    returns only conversations owned by the caller — never other members'.
    """
    await require_subject_access(session, subject_id=subject_id, user=user)

    result = await session.execute(
        select(Conversation)
        .where(
            Conversation.subject_id == subject_id,
            Conversation.user_id == user.id,
        )
        .order_by(Conversation.created_at.desc())
        .limit(50)
    )
    conversations = result.scalars().all()
    scopes = await _resolve_scopes(session, conversations, user)

    return [
        ConversationResponse(
            id=c.id,
            subject_id=c.subject_id,
            title=c.title,
            created_at=str(c.created_at),
            scope=scopes[c.id],
        )
        for c in conversations
    ]
