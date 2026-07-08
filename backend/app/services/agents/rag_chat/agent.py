"""
RAG Chat Agent
===============
Main chat agent that uses hybrid retrieval + Gemini LLM to answer questions
about the user's documents with citations.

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
from app.services.agents.llm_client import GeminiClient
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


class RagChatAgent:
    """RAG-based chat agent for answering subject-specific questions."""

    def __init__(self, api_key: Optional[str] = None):
        self.retriever = HybridRetriever()
        self.llm = GeminiClient(api_key=api_key)
        self.api_key = api_key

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
            prepared.conversation,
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
        """
        prepared = await self._prepare_turn(session, request, user_id)

        yield {
            "event": "meta",
            "conversation_id": prepared.conversation.id,
        }

        chunks: list[str] = []
        async for delta in self.llm.generate_stream(prepared.prompt):
            if not delta:
                continue
            chunks.append(delta)
            yield {"event": "delta", "text": delta}

        answer = "".join(chunks)

        await self._persist_assistant_message(
            session,
            prepared.conversation,
            content=answer,
            source_refs=prepared.source_refs,
            first_user_message=request.message,
        )

        yield {
            "event": "sources",
            "sources": [ref.model_dump() for ref in prepared.source_refs],
        }
        yield {"event": "done"}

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

        # 2. Save user message
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=request.message,
        )
        session.add(user_message)
        await session.flush()

        # 3. Retrieve relevant chunks.
        # Folder scope: if a folder_id is in play, restrict retrieval to documents
        # in that folder's subtree (the folder + all descendant folders). subject_id
        # filtering is kept too (defense in depth). No folder_id => whole subject.
        folder_scope: Optional[list[int]] = None
        if request.folder_id is not None:
            folder_scope = await collect_folder_subtree_document_ids(
                session,
                subject_id=request.subject_id,
                folder_id=request.folder_id,
            )

        # Visibility scope (DECISIONS D2 / CONTRACTS C5): a community member of a
        # PUBLIC space must never retrieve another user's "Only me" (is_global=
        # False) document. `None` = unrestricted (owner/member); else only these
        # ids. Intersect with the folder scope before hitting the retriever.
        subject = await get_subject_or_404(session, subject_id=request.subject_id)
        visible_scope = await visible_document_ids(session, subject, user_id)
        document_ids = _intersect_scopes(folder_scope, visible_scope)

        retrieval_results = await self.retriever.search(
            session,
            request.message,
            request.subject_id,
            top_k=5,
            document_ids=document_ids,
            api_key=self.api_key,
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
        conversation: Conversation,
        *,
        content: str,
        source_refs: list[SourceReference],
        first_user_message: str,
    ) -> None:
        """Save the assistant message + sources and auto-title on first turn."""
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
