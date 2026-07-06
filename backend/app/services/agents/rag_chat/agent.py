"""
RAG Chat Agent
===============
Main chat agent that uses hybrid retrieval + Gemini LLM to answer questions
about the user's documents with citations.
"""

import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.document_chunk import DocumentChunk
from app.models.message import Message
from app.schemas.chat import ChatRequest, ChatResponse, SourceReference
from app.services.access import collect_folder_subtree_document_ids
from app.services.agents.llm_client import GeminiClient
from app.services.agents.rag_chat.retriever import HybridRetriever

logger = logging.getLogger(__name__)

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


class RagChatAgent:
    """RAG-based chat agent for answering subject-specific questions."""

    def __init__(self, api_key: Optional[str] = None):
        self.retriever = HybridRetriever()
        self.llm = GeminiClient(api_key=api_key)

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
            user_id: ID of the authenticated user (stored on new conversations)

        Returns:
            ChatResponse with answer, sources, and conversation_id
        """
        # 1. Get or create conversation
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
        # If a folder_id is in play, restrict retrieval to documents in that
        # folder's subtree (the folder + all descendant folders). subject_id
        # filtering is kept too (defense in depth). No folder_id => whole subject.
        document_ids: Optional[list[int]] = None
        if request.folder_id is not None:
            document_ids = await collect_folder_subtree_document_ids(
                session,
                subject_id=request.subject_id,
                folder_id=request.folder_id,
            )

        retrieval_results = await self.retriever.search(
            session,
            request.message,
            request.subject_id,
            top_k=5,
            document_ids=document_ids,
        )

        # 4. Fetch full chunk details
        if retrieval_results:
            chunk_ids = [r.chunk_id for r in retrieval_results]
            result = await session.execute(
                select(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids))
            )
            chunks_map = {c.id: c for c in result.scalars().all()}

            # Fetch document filenames
            from app.models.document import Document
            doc_ids = list({c.document_id for c in chunks_map.values()})
            doc_result = await session.execute(
                select(Document).where(Document.id.in_(doc_ids))
            )
            docs_map = {d.id: d for d in doc_result.scalars().all()}

            for r in retrieval_results:
                chunk = chunks_map.get(r.chunk_id)
                if chunk:
                    doc = docs_map.get(chunk.document_id)
                    r.document_id = chunk.document_id
                    r.filename = doc.filename if doc else ""
                    r.page_number = chunk.page_number
                    r.content = chunk.content
                    r.chunk_type = chunk.chunk_type
                    r.section_title = chunk.section_title

        # 5. Build sources context for prompt
        sources_text = ""
        source_refs = []
        for i, r in enumerate(retrieval_results):
            if r.content:
                sources_text += f"[{i + 1}] From: {r.filename}, Page {r.page_number + 1}"
                if r.section_title:
                    sources_text += f" ({r.section_title})"
                sources_text += f"\n{r.content}\n\n"

                source_refs.append(SourceReference(
                    document_id=r.document_id,
                    filename=r.filename,
                    page_number=r.page_number,
                    snippet=r.content[:200],
                    chunk_id=r.chunk_id,
                ))

        # 6. Build conversation history
        history_text = await self._build_history(session, conversation.id, limit=6)

        # 7. Generate response
        prompt = SYSTEM_PROMPT.format(
            sources=sources_text or "No relevant sources found.",
            history=history_text or "No previous messages.",
            question=request.message,
        )

        response = await self.llm.generate(prompt)

        # 8. Save assistant message
        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=response.text,
            sources=[ref.model_dump() for ref in source_refs] if source_refs else None,
        )
        session.add(assistant_message)

        # Update conversation title from first message
        if not conversation.title:
            conversation.title = request.message[:100]

        await session.commit()

        return ChatResponse(
            message=response.text,
            sources=source_refs,
            conversation_id=conversation.id,
        )

    async def _get_or_create_conversation(
        self,
        session: AsyncSession,
        subject_id: int,
        conversation_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Conversation:
        """Get existing conversation or create a new one (owned by user_id)."""
        if conversation_id:
            result = await session.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conversation = result.scalar_one_or_none()
            if conversation:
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

