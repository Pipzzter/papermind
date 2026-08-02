"""
RAG Chat Agent
===============
Main chat agent that uses hybrid retrieval + an LLM to answer questions about the
user's documents with citations.

The agent is **provider-agnostic**: it is handed a ready
:class:`~app.services.agents.providers.BaseLLMClient` (the router resolves which
provider and key to use via the orchestrator) and only ever calls the neutral
``generate`` / ``generate_stream`` surface. Retrieval needs no key at all —
embeddings always run on the server's OpenAI key so every vector in the index
stays comparable.

Supports both a one-shot ``chat`` (returns a complete :class:`ChatResponse`) and
a streaming ``chat_stream`` async generator that yields text deltas and then the
resolved sources, persisting the assistant message on completion exactly like the
non-streaming path.
"""

import logging
from dataclasses import dataclass
from typing import AsyncIterator, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.message import Message
from app.schemas.chat import ChatRequest, ChatResponse, SourceReference
from app.services.access import (
    collect_folder_subtree_document_ids,
    get_subject_or_404,
    visible_document_ids,
)
from app.services.agents.providers import BaseLLMClient
from app.services.agents.rag_chat.retriever import HybridRetriever, RetrievalResult

logger = logging.getLogger(__name__)


def _intersect_scopes(
    a: Optional[list[int]], b: Optional[list[int]]
) -> Optional[list[int]]:
    """Combine two optional document-id scopes into the retriever's candidate set.

    ``None`` means "unrestricted". The retriever reads ``None`` as "whole
    subject" and an empty list as "nothing in scope", so:
    - both ``None``          -> ``None`` (whole subject)
    - one ``None``, one list -> the list
    - both lists             -> their intersection (possibly empty ``[]``)
    """
    if a is None:
        return b
    if b is None:
        return a
    allowed = set(b)
    return [doc_id for doc_id in a if doc_id in allowed]

SYSTEM_PROMPT = """You are a knowledgeable assistant. Answer the user's question using ONLY the provided source materials.

Rules:
- Base your answer strictly on the provided sources
- Cite sources using [1], [2], etc. notation matching the source numbers below
- If the sources don't contain enough information, say so honestly
- Respond in the same language as the user's question
- Be clear and educational in your explanations
- For formulas, use LaTeX notation when appropriate

Sources:
{sources}

Conversation history:
{history}

User's question: {question}"""


@dataclass
class _PreparedTurn:
    """Everything computed before the LLM call for a single chat turn.

    Shared by the streaming and non-streaming paths so retrieval, source
    resolution, prompt construction and the persisted user message happen
    identically regardless of transport.
    """

    conversation: Conversation
    prompt: str
    source_refs: list[SourceReference]
    #: Scope of THIS turn, written onto the conversation in the same commit as
    #: the answer (CONTRACTS C4). ``'subject'`` when neither narrow field is set.
    scope_kind: str = "subject"
    scope_folder_id: Optional[int] = None
    scope_document_id: Optional[int] = None


class RagChatAgent:
    """RAG-based chat agent for answering subject-specific questions.

    ``client`` is whatever provider the caller resolved for this request; the
    agent never constructs one itself, so provider selection lives in exactly one
    place (the orchestrator) instead of being re-decided per feature.
    """

    def __init__(self, client: BaseLLMClient):
        self.retriever = HybridRetriever()
        self.llm = client

    async def chat(
        self,
        session: AsyncSession,
        request: ChatRequest,
        user_id: Optional[int] = None,
    ) -> ChatResponse:
        """
        Process a chat message: retrieve context → build prompt → generate answer.

        Args:
            session: Database session
            request: Chat request with message, subject_id, optional conversation_id
            user_id: ID of the authenticated user (owns new conversations; an
                existing ``conversation_id`` must belong to this user AND this
                subject, else 404).

        Returns:
            ChatResponse with answer, sources, and conversation_id
        """
        prepared = await self._prepare_turn(session, request, user_id)

        response = await self.llm.generate(prepared.prompt)

        await self._persist_assistant_message(
            session,
            prepared,
            content=response.text,
            source_refs=prepared.source_refs,
            first_user_message=request.message,
        )

        return ChatResponse(
            message=response.text,
            sources=prepared.source_refs,
            conversation_id=prepared.conversation.id,
        )

    async def chat_stream(
        self,
        session: AsyncSession,
        request: ChatRequest,
        user_id: Optional[int] = None,
    ) -> AsyncIterator[dict]:
        """Streaming variant of :meth:`chat`.

        Yields protocol events as dicts for the router to serialise as SSE:
        ``{"event": "meta", ...}`` first (conversation + message ids), then one
        ``{"event": "delta", "text": ...}`` per chunk, then
        ``{"event": "sources", "sources": [...]}``, then ``{"event": "done"}``.
        The assistant message + sources are persisted once streaming completes.

        Ownership/access failures (raised inside :meth:`_prepare_turn`) propagate
        to the caller *before* any event is yielded, so the router can still turn
        them into a normal HTTP error response.

        Persistence (DECISIONS D6 / CONTRACTS C6): the user message is already
        committed by :meth:`_prepare_turn`. If the client aborts (``GeneratorExit``
        when the stream is ``aclose``d) or the LLM errors mid-stream, whatever text
        streamed so far is persisted before the failure propagates, so stopping or
        a network blip never loses the answer. The SSE protocol is unchanged.
        """
        prepared = await self._prepare_turn(session, request, user_id)

        yield {
            "event": "meta",
            "conversation_id": prepared.conversation.id,
        }

        chunks: list[str] = []
        try:
            async for delta in self.llm.generate_stream(prepared.prompt):
                if not delta:
                    continue
                chunks.append(delta)
                yield {"event": "delta", "text": delta}
        except BaseException:
            # Abort (GeneratorExit/CancelledError from the client dropping) OR a
            # mid-stream LLM failure: save the partial answer, then let it
            # propagate. For an Exception the router emits a terminal `error`
            # frame; for a GeneratorExit/CancelledError the closed stream just
            # unwinds. Either way the turn (and its partial reply) survives.
            await self._persist_partial_answer(session, prepared, chunks)
            raise

        answer = "".join(chunks)

        await self._persist_assistant_message(
            session,
            prepared,
            content=answer,
            source_refs=prepared.source_refs,
            first_user_message=request.message,
        )

        yield {
            "event": "sources",
            "sources": [ref.model_dump() for ref in prepared.source_refs],
        }
        yield {"event": "done"}

    async def _persist_partial_answer(
        self,
        session: AsyncSession,
        prepared: _PreparedTurn,
        chunks: list[str],
    ) -> None:
        """Best-effort persist of a partial assistant reply on abort/stream-error.

        Called from :meth:`chat_stream`'s failure/abort branch. No-op when nothing
        streamed yet (the user turn is already durable from ``_prepare_turn``) —
        which is also why a turn that produced NO text never moves the
        conversation's remembered scope: the write lives in
        ``_persist_assistant_message``, which this returns before reaching.
        Swallows its own errors so it never masks the original failure that is
        being propagated. The streaming loop performs no DB writes, so at the
        point of interruption the session is clean (the user turn was already
        committed) and the partial reply commits directly — no rollback needed
        (a rollback would expire the loaded conversation and break the insert).
        """
        partial = "".join(chunks)
        if not partial:
            return
        try:
            await self._persist_assistant_message(
                session,
                prepared,
                content=partial,
                source_refs=[],
                first_user_message=prepared.conversation.title or "",
            )
        except Exception:  # noqa: BLE001 - never mask the original interruption
            logger.exception("Failed to persist partial assistant message")

    async def _prepare_turn(
        self,
        session: AsyncSession,
        request: ChatRequest,
        user_id: Optional[int],
    ) -> _PreparedTurn:
        """Resolve conversation, save user message, retrieve, build the prompt."""
        # 1. Get or create conversation (ownership + subject enforced).
        conversation = await self._get_or_create_conversation(
            session, request.subject_id, request.conversation_id, user_id
        )

        # 2. Save user message — COMMIT it (and a brand-new conversation) right
        # away, before any streaming. Previously the whole turn was only flushed
        # and committed together with the assistant reply, so a client disconnect
        # or an LLM error mid-stream rolled the user turn (and a fresh
        # conversation) back out of existence. Committing here means the user's
        # message is durable the instant it's sent (DECISIONS D6 / CONTRACTS C6).
        # Auto-title a new conversation from this first message so it shows a
        # meaningful title in the global sidebar even if no answer ever arrives.
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message,
        )
        session.add(user_message)
        if not conversation.title:
            conversation.title = request.message[:60]
        await session.commit()

        # 3. Retrieve relevant chunks.
        # Narrow scope (CONTRACTS C4). The schema guarantees at most one of
        # document_id / folder_id is set, and the router has already validated
        # that whichever it is belongs to this subject:
        #   - document_id -> exactly that one document
        #   - folder_id   -> that folder's subtree (the folder + all descendants)
        #   - neither     -> None, the whole subject
        # subject_id filtering is kept either way (defense in depth).
        narrow_scope: Optional[list[int]] = None
        scope_kind = "subject"
        if request.document_id is not None:
            narrow_scope = [request.document_id]
            scope_kind = "document"
        elif request.folder_id is not None:
            narrow_scope = await collect_folder_subtree_document_ids(
                session,
                subject_id=request.subject_id,
                folder_id=request.folder_id,
            )
            scope_kind = "folder"

        # Visibility scope (DECISIONS D2 / CONTRACTS C5): a community member of a
        # PUBLIC space must never retrieve another user's "Only me" (is_global=
        # False) document. `None` = unrestricted (owner/member); else only these
        # ids. Intersect with the narrow scope before hitting the retriever, so
        # naming a hidden document by id yields an EMPTY candidate set rather
        # than access to it.
        subject = await get_subject_or_404(session, subject_id=request.subject_id)
        visible_scope = await visible_document_ids(session, subject, user_id)
        document_ids = _intersect_scopes(narrow_scope, visible_scope)

        retrieval_results = await self.retriever.search(
            session,
            request.message,
            request.subject_id,
            top_k=5,
            document_ids=document_ids,
        )

        # 4. Hydrate the retrieved chunks with real chunk + document data.
        retrieval_results = await self._hydrate_results(session, retrieval_results)

        # 5. Build sources context for prompt
        sources_text = ""
        source_refs: list[SourceReference] = []
        for i, r in enumerate(retrieval_results):
            if not r.content:
                continue
            sources_text += f"[{i + 1}] From: {r.filename}, Page {r.page_number + 1}"
            if r.section_title:
                sources_text += f" ({r.section_title})"
            sources_text += f"\n{r.content}\n\n"

            source_refs.append(
                SourceReference(
                    document_id=r.document_id,
                    filename=r.filename,
                    page_number=r.page_number,
                    snippet=r.content[:200],
                    chunk_id=r.chunk_id,
                )
            )

        # 6. Build conversation history
        history_text = await self._build_history(session, conversation.id, limit=6)

        # 7. Build prompt
        prompt = SYSTEM_PROMPT.format(
            sources=sources_text or "No relevant sources found.",
            history=history_text or "No previous messages.",
            question=request.message,
        )

        return _PreparedTurn(
            conversation=conversation,
            prompt=prompt,
            source_refs=source_refs,
            scope_kind=scope_kind,
            scope_folder_id=request.folder_id,
            scope_document_id=request.document_id,
        )

    async def _hydrate_results(
        self,
        session: AsyncSession,
        results: list[RetrievalResult],
    ) -> list[RetrievalResult]:
        """Replace placeholder retrieval rows with real chunk + document data.

        The retriever returns lightweight rows carrying only ``chunk_id`` (RRF
        works on ids alone). Here we load the actual chunks and their documents
        in two batched queries and build fully-populated ``RetrievalResult``
        objects. Chunks that were deleted between the retrieval query and this
        lookup are silently dropped (rather than surfacing as empty ``[0, ""]``
        sources).
        """
        if not results:
            return []

        chunk_ids = [r.chunk_id for r in results]
        chunk_rows = await session.execute(
            select(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids))
        )
        chunks_map = {c.id: c for c in chunk_rows.scalars().all()}

        doc_ids = list({c.document_id for c in chunks_map.values()})
        docs_map: dict[int, Document] = {}
        if doc_ids:
            doc_rows = await session.execute(
                select(Document).where(Document.id.in_(doc_ids))
            )
            docs_map = {d.id: d for d in doc_rows.scalars().all()}

        hydrated: list[RetrievalResult] = []
        for r in results:
            chunk = chunks_map.get(r.chunk_id)
            if chunk is None:
                # Chunk vanished between queries — drop it rather than emit a
                # placeholder with document_id=0 / empty filename.
                continue
            doc = docs_map.get(chunk.document_id)
            hydrated.append(
                RetrievalResult(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    filename=doc.filename if doc else "",
                    page_number=chunk.page_number,
                    content=chunk.content,
                    chunk_type=chunk.chunk_type,
                    section_title=chunk.section_title,
                    score=r.score,
                )
            )
        return hydrated

    async def _persist_assistant_message(
        self,
        session: AsyncSession,
        prepared: _PreparedTurn,
        *,
        content: str,
        source_refs: list[SourceReference],
        first_user_message: str,
    ) -> None:
        """Save the assistant message + sources, auto-title, and record the scope.

        The scope columns are written HERE — in the same commit as the answer,
        not alongside the earlier user-message commit in ``_prepare_turn`` — so a
        turn that produced no text at all leaves the conversation's remembered
        scope untouched. Last turn wins (CONTRACTS C4).
        """
        conversation = prepared.conversation
        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=content,
            sources=[ref.model_dump() for ref in source_refs] if source_refs else None,
        )
        session.add(assistant_message)

        # Auto-title from the first user message (first ~60 chars).
        if not conversation.title:
            conversation.title = first_user_message[:60]

        conversation.set_scope(
            prepared.scope_kind,
            folder_id=prepared.scope_folder_id,
            document_id=prepared.scope_document_id,
        )

        await session.commit()

    async def _get_or_create_conversation(
        self,
        session: AsyncSession,
        subject_id: int,
        conversation_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Conversation:
        """Get an owned conversation or create a new one (owned by ``user_id``).

        Security: when ``conversation_id`` is supplied it must reference a
        conversation that (a) belongs to ``user_id`` and (b) belongs to
        ``subject_id``. Any mismatch raises 404 (indistinguishable from
        "not found") so a user cannot append to, or exfiltrate the history of,
        another user's conversation — nor move one across subjects.
        """
        if conversation_id:
            result = await session.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conversation = result.scalar_one_or_none()
            if (
                conversation is None
                or conversation.user_id != user_id
                or conversation.subject_id != subject_id
            ):
                raise HTTPException(
                    status_code=404, detail="Conversation not found"
                )
            return conversation

        conversation = Conversation(subject_id=subject_id, user_id=user_id)
        session.add(conversation)
        await session.flush()
        return conversation

    async def _build_history(
        self,
        session: AsyncSession,
        conversation_id: int,
        limit: int = 6,
    ) -> str:
        """Build conversation history string from recent messages."""
        result = await session.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = list(reversed(result.scalars().all()))

        if not messages:
            return ""

        history_parts = []
        for msg in messages[:-1]:  # Exclude the current user message
            role = "User" if msg.role == "user" else "Assistant"
            history_parts.append(f"{role}: {msg.content}")

        return "\n".join(history_parts)
