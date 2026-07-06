"""
Page Chat Agent
================
Handles "Ask about this page" mode:
- Sends the current page as an image to Gemini
- Includes text chunks from page N-1 and N+1 as surrounding context
- Answers the user's question about the specific page

Exposes a one-shot ``chat_about_page`` and a streaming ``chat_about_page_stream``
async generator using the same protocol events as the RAG agent.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import AsyncIterator, Optional

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.message import Message
from app.schemas.chat import ChatResponse, PageChatRequest, SourceReference
from app.services.agents.llm_client import GeminiClient
from app.services.ingestion.pdf_renderer import PdfRenderer

logger = logging.getLogger(__name__)

PAGE_PROMPT = """You are a knowledgeable assistant helping a user understand a specific page from their materials.

The user is looking at: {filename}, Page {page_display}

Here is the page image they are viewing (attached).

{neighbor_context}

User's question: {question}

Rules:
- Answer based on what you see in the page image and the surrounding context
- Be clear and educational
- If the page contains formulas, explain them step by step
- Respond in the same language as the user's question
- If you reference content from neighboring pages, mention it"""


@dataclass
class _PreparedPageTurn:
    """State computed before the LLM call for a page-chat turn."""

    conversation: Conversation
    image_part: object
    text_part: object
    source_ref: SourceReference
    first_user_message: str


class PageChatAgent:
    """Handles page-specific questions using vision + neighbor context."""

    def __init__(self, api_key: Optional[str] = None):
        self.renderer = PdfRenderer()
        self.llm = GeminiClient(api_key=api_key)

    async def chat_about_page(
        self,
        session: AsyncSession,
        request: PageChatRequest,
        user_id: Optional[int] = None,
        document: Optional[Document] = None,
    ) -> ChatResponse:
        """
        Answer a question about a specific PDF page.

        Sends: page image + chunks from page N-1 and N+1 + question to Gemini.

        ``document`` may be passed in by the router (which already loaded and
        access-checked it) to avoid a redundant second load.
        """
        prepared = await self._prepare_turn(session, request, user_id, document)

        config = self._page_config()
        response = await asyncio.to_thread(
            self.llm.client.models.generate_content,
            model=self.llm.model,
            contents=[prepared.image_part, prepared.text_part],
            config=config,
        )
        answer = response.text or "I couldn't generate an answer for this page."

        await self._persist_assistant_message(
            session, prepared, content=answer
        )

        return ChatResponse(
            message=answer,
            sources=[prepared.source_ref],
            conversation_id=prepared.conversation.id,
        )

    async def chat_about_page_stream(
        self,
        session: AsyncSession,
        request: PageChatRequest,
        user_id: Optional[int] = None,
        document: Optional[Document] = None,
    ) -> AsyncIterator[dict]:
        """Streaming variant of :meth:`chat_about_page` (same SSE protocol)."""
        prepared = await self._prepare_turn(session, request, user_id, document)

        yield {"event": "meta", "conversation_id": prepared.conversation.id}

        config = self._page_config()
        chunks: list[str] = []
        async for delta in self.llm.generate_content_stream(
            contents=[prepared.image_part, prepared.text_part], config=config
        ):
            if not delta:
                continue
            chunks.append(delta)
            yield {"event": "delta", "text": delta}

        answer = "".join(chunks) or "I couldn't generate an answer for this page."

        await self._persist_assistant_message(session, prepared, content=answer)

        yield {
            "event": "sources",
            "sources": [prepared.source_ref.model_dump()],
        }
        yield {"event": "done"}

    def _page_config(self):
        from google.genai import types

        return types.GenerateContentConfig(max_output_tokens=8192)

    async def _prepare_turn(
        self,
        session: AsyncSession,
        request: PageChatRequest,
        user_id: Optional[int],
        document: Optional[Document],
    ) -> _PreparedPageTurn:
        """Validate, render the page, build the multimodal request + user msg."""
        from google.genai import types

        # 1. Load the document if the router did not hand one in.
        if document is None or document.id != request.document_id:
            doc_result = await session.execute(
                select(Document).where(Document.id == request.document_id)
            )
            document = doc_result.scalar_one_or_none()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")

        # 2. Validate the requested page against the document's page count.
        #    fitz would happily render page -1 (last page) and 500 on an
        #    out-of-range index; reject both with a 422 instead.
        self._validate_page_number(request.page_number, document.total_pages)

        # 3. Render the current page as an image (blocking → thread).
        page_image = await asyncio.to_thread(
            self.renderer.render_page_to_bytes,
            document.file_path,
            request.page_number,
        )

        # 4. Get chunks from neighboring pages (N-1 and N+1)
        neighbor_context = await self._get_neighbor_context(
            session, document.id, request.page_number
        )

        # 5. Get or create conversation (ownership + subject enforced)
        conversation = await self._get_or_create_conversation(
            session, document.subject_id, request.conversation_id, user_id
        )

        # 6. Save user message
        user_msg = Message(
            conversation_id=conversation.id,
            role="user",
            content=(
                f"[Page {request.page_number + 1} of {document.filename}] "
                f"{request.message}"
            ),
        )
        session.add(user_msg)
        await session.flush()

        # 7. Build prompt parts
        neighbor_text = ""
        if neighbor_context:
            neighbor_text = "Context from surrounding pages:\n" + neighbor_context

        prompt_text = PAGE_PROMPT.format(
            filename=document.filename,
            page_display=request.page_number + 1,
            neighbor_context=neighbor_text,
            question=request.message,
        )

        image_part = types.Part.from_bytes(data=page_image, mime_type="image/png")
        text_part = types.Part.from_text(text=prompt_text)

        source_ref = SourceReference(
            document_id=document.id,
            filename=document.filename,
            page_number=request.page_number,
            snippet=f"Page {request.page_number + 1}",
            chunk_id=0,
        )

        return _PreparedPageTurn(
            conversation=conversation,
            image_part=image_part,
            text_part=text_part,
            source_ref=source_ref,
            first_user_message=request.message,
        )

    @staticmethod
    def _validate_page_number(page_number: int, total_pages: int) -> None:
        """Reject out-of-range page indices with 422 (0-based; [0, total))."""
        if page_number < 0 or (total_pages and page_number >= total_pages):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"page_number {page_number} is out of range for a document "
                    f"with {total_pages} page(s)"
                ),
            )

    async def _persist_assistant_message(
        self,
        session: AsyncSession,
        prepared: _PreparedPageTurn,
        *,
        content: str,
    ) -> None:
        assistant_msg = Message(
            conversation_id=prepared.conversation.id,
            role="assistant",
            content=content,
            sources=[prepared.source_ref.model_dump()],
        )
        session.add(assistant_msg)

        if not prepared.conversation.title:
            prepared.conversation.title = prepared.first_user_message[:60]

        await session.commit()

    async def _get_neighbor_context(
        self,
        session: AsyncSession,
        document_id: int,
        page_number: int,
    ) -> str:
        """Fetch text chunks from page N-1 and N+1."""
        neighbor_pages = [page_number - 1, page_number + 1]
        neighbor_pages = [p for p in neighbor_pages if p >= 0]

        if not neighbor_pages:
            return ""

        result = await session.execute(
            select(DocumentChunk)
            .where(
                and_(
                    DocumentChunk.document_id == document_id,
                    DocumentChunk.page_number.in_(neighbor_pages),
                )
            )
            .order_by(DocumentChunk.page_number, DocumentChunk.chunk_index)
        )
        chunks = result.scalars().all()

        if not chunks:
            return ""

        parts = []
        for chunk in chunks:
            prefix = f"[Page {chunk.page_number + 1}]"
            if chunk.section_title:
                prefix += f" {chunk.section_title}:"
            parts.append(f"{prefix} {chunk.content}")

        return "\n".join(parts)

    async def _get_or_create_conversation(
        self,
        session: AsyncSession,
        subject_id: int,
        conversation_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Conversation:
        """Get an owned conversation or create a new one (owned by ``user_id``).

        Same ownership rule as the RAG agent: a supplied ``conversation_id`` must
        belong to ``user_id`` AND ``subject_id`` or we raise 404, so page chat
        cannot be used to write into / read another user's conversation.
        """
        if conversation_id:
            result = await session.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conv = result.scalar_one_or_none()
            if (
                conv is None
                or conv.user_id != user_id
                or conv.subject_id != subject_id
            ):
                raise HTTPException(
                    status_code=404, detail="Conversation not found"
                )
            return conv

        conv = Conversation(subject_id=subject_id, user_id=user_id)
        session.add(conv)
        await session.flush()
        return conv
