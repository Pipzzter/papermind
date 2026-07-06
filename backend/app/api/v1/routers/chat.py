"""Chat API router — RAG chat and page-specific chat (all auth-protected)."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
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


@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """
    Send a message and get a RAG-powered response.

    Requires access to the subject AND a per-user Gemini key. Retrieval is
    subject-scoped by default; if ``folder_id`` is provided, it must belong to
    the subject (else 400) and retrieval is restricted to that folder and all
    its subfolders.
    """
    await require_subject_access(session, subject_id=request.subject_id, user=user)
    if request.folder_id is not None:
        await require_folder_in_subject(
            session, folder_id=request.folder_id, subject_id=request.subject_id
        )
    user_api_key = require_user_gemini_key(user)

    agent = RagChatAgent(api_key=user_api_key)
    return await agent.chat(session, request, user_id=user.id)


@router.post("/page", response_model=ChatResponse)
async def chat_about_page(
    request: PageChatRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """
    Ask about a specific PDF page.

    Requires access to the document AND a per-user Gemini key. Sends the page
    image + neighboring page chunks to Gemini.
    """
    await require_document_access(session, request.document_id, user)
    user_api_key = require_user_gemini_key(user)

    agent = PageChatAgent(api_key=user_api_key)
    return await agent.chat_about_page(session, request, user_id=user.id)


async def _load_accessible_conversation(
    session: AsyncSession, conversation_id: int, user
) -> Conversation:
    """Load a conversation (404) and enforce access to its subject (403)."""
    result = await session.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await require_subject_access(
        session, subject_id=conversation.subject_id, user=user
    )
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
    """Get full conversation with all messages (subject access required)."""
    conversation = await _load_accessible_conversation(
        session, conversation_id, user
    )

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


@router.get(
    "/subjects/{subject_id}/conversations",
    response_model=list[ConversationResponse],
)
async def list_conversations(
    subject_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """List conversations for an accessible subject."""
    await require_subject_access(session, subject_id=subject_id, user=user)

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
