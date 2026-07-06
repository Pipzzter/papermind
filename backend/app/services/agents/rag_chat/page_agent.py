"""
Page Chat Agent
================
Handles "Ask about this page" mode:
- Sends the current page as an image to Gemini
- Includes text chunks from page N-1 and N+1 as surrounding context
- Answers the user's question about the specific page
"""

import asyncio
import logging
from typing import Optional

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
    ) -> ChatResponse:
        """
        Answer a question about a specific PDF page.

        Sends: page image + chunks from page N-1 and N+1 + question to Gemini.
        """
        # 1. Get document info
        doc_result = await session.execute(
            select(Document).where(Document.id == request.document_id)
        )
        document = doc_result.scalar_one_or_none()
        if not document:
            raise ValueError(f"Document {request.document_id} not found")

        # 2. Render the current page as image
        page_image = self.renderer.render_page_to_bytes(
            document.file_path, request.page_number
        )

        # 3. Get chunks from neighboring pages (N-1 and N+1)
        neighbor_context = await self._get_neighbor_context(
            session, document.id, request.page_number
        )

        # 4. Get or create conversation
        conversation = await self._get_or_create_conversation(
            session, document.subject_id, request.conversation_id, user_id
        )

        # 5. Save user message
        user_msg = Message(
            conversation_id=conversation.id,
            role="user",
            content=f"[Page {request.page_number + 1} of {document.filename}] {request.message}",
        )
        session.add(user_msg)
        await session.flush()

        # 6. Build prompt
        neighbor_text = ""
        if neighbor_context:
            neighbor_text = "Context from surrounding pages:\n" + neighbor_context

        prompt_text = PAGE_PROMPT.format(
            filename=document.filename,
            page_display=request.page_number + 1,
            neighbor_context=neighbor_text,
            question=request.message,
        )

        # 7. Send multimodal request (image + text) to Gemini
        from google.genai import types

        image_part = types.Part.from_bytes(data=page_image, mime_type="image/png")
        text_part = types.Part.from_text(text=prompt_text)

        config = types.GenerateContentConfig(max_output_tokens=8192)

        response = await asyncio.to_thread(
            self.llm.client.models.generate_content,
            model=self.llm.model,
            contents=[image_part, text_part],
            config=config,
        )

        answer = response.text or "I couldn't generate an answer for this page."

        # 8. Save assistant message
        source_ref = SourceReference(
            document_id=document.id,
            filename=document.filename,
            page_number=request.page_number,
            snippet=f"Page {request.page_number + 1}",
            chunk_id=0,
        )

        assistant_msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
            sources=[source_ref.model_dump()],
        )
        session.add(assistant_msg)

        if not conversation.title:
            conversation.title = request.message[:100]

        await session.commit()

        return ChatResponse(
            message=answer,
            sources=[source_ref],
            conversation_id=conversation.id,
        )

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
        """Get existing conversation or create a new one (owned by user_id)."""
        if conversation_id:
            result = await session.execute(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            conv = result.scalar_one_or_none()
            if conv:
                return conv

        conv = Conversation(subject_id=subject_id, user_id=user_id)
        session.add(conv)
        await session.flush()
        return conv

