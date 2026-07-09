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
subject access, no Gemini key, unknown/again-not-owned conversation, bad page
number) are raised as ordinary HTTP errors (404/403/422) with a JSON body — the
stream never opens in that case, because the router primes the generator up to
the ``meta`` event before returning ``StreamingResponse``.

Anti-buffering headers (``Cache-Control: no-cache``, ``X-Accel-Buffering: no``)
are set so reverse proxies (nginx) don't withhold chunks.
"""

import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import StreamingResponse

from app.api.deps import CurrentUser
from app.core.ratelimit import CHAT_RATE_LIMIT, limiter
from app.db.session import get_session
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.subject import Subject
from app.schemas.chat import (
    ChatRequest,
    ConversationDetailResponse,
    ConversationResponse,
    ConversationSummary,
    ConversationUpdate,
    MessageResponse,
    PageChatRequest,
)
from app.services.access import (
    require_document_access,
    require_folder_in_subject,
    require_subject_access,
    require_user_gemini_key,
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

    Requires access to the subject AND a per-user Gemini key. Retrieval is
    subject-scoped by default; if ``folder_id`` is provided, it must belong to
    the subject (else 400) and retrieval is restricted to that folder and all
    its subfolders. See the module docstring for the SSE event protocol.

    ``request`` is required by slowapi to key the per-IP chat limit; the message
    payload is ``body``.
    """
    await require_subject_access(session, subject_id=body.subject_id, user=user)
    if body.folder_id is not None:
        await require_folder_in_subject(
            session, folder_id=body.folder_id, subject_id=body.subject_id
        )
    user_api_key = require_user_gemini_key(user)

    agent = RagChatAgent(api_key=user_api_key)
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

    Requires access to the document AND a per-user Gemini key. Sends the page
    image + neighboring page chunks to Gemini. The document is loaded and
    access-checked once here and passed to the agent. ``page_number`` must be a
    valid 0-based index for the document (else 422).

    ``request`` is required by slowapi to key the per-IP chat limit; the message
    payload is ``body``.
    """
    document = await require_document_access(session, body.document_id, user)
    user_api_key = require_user_gemini_key(user)

    agent = PageChatAgent(api_key=user_api_key)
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

    return [
        ConversationSummary(
            id=conversation.id,
            subject_id=conversation.subject_id,
            subject_name=subject_name,
            title=conversation.title,
            created_at=str(conversation.created_at),
            updated_at=str(updated_at_value),
        )
        for conversation, subject_name, updated_at_value in result.all()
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
    """Get one of the caller's own conversations with all its messages."""
    conversation = await _load_owned_conversation(session, conversation_id, user)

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
    return ConversationResponse(
        id=conversation.id,
        subject_id=conversation.subject_id,
        title=conversation.title,
        created_at=str(conversation.created_at),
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

    return [
        ConversationResponse(
            id=c.id,
            subject_id=c.subject_id,
            title=c.title,
            created_at=str(c.created_at),
        )
        for c in conversations
    ]
