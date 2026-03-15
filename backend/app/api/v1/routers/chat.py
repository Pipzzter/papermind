"""Chat API router — RAG chat and page-specific chat."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.conversation import Conversation
from app.models.message import Message
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationResponse,
    MessageResponse,
    PageChatRequest,
)
from app.services.agents.rag_chat.agent import RagChatAgent
from app.services.agents.rag_chat.page_agent import PageChatAgent

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Send a message and get a RAG-powered response.
    Uses hybrid search (vector + BM25) to find relevant chunks.
    """
    agent = RagChatAgent()
    return await agent.chat(session, request)


@router.post("/page", response_model=ChatResponse)
async def chat_about_page(
    request: PageChatRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Ask about a specific PDF page.
    Sends the page image + neighboring page chunks to Gemini.
    """
    agent = PageChatAgent()
    return await agent.chat_about_page(session, request)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: int,
    session: AsyncSession = Depends(get_session),
):
    """Get full conversation with all messages."""
    result = await session.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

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


@router.get("/subjects/{subject_id}/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    subject_id: int,
    session: AsyncSession = Depends(get_session),
):
    """List all conversations for a subject."""
    result = await session.execute(
        select(Conversation)
        .where(Conversation.subject_id == subject_id)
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

