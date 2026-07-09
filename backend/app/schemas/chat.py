from typing import Optional

from pydantic import BaseModel, Field


class SourceReference(BaseModel):
    document_id: int
    filename: str
    page_number: int
    snippet: str
    chunk_id: int


class ChatRequest(BaseModel):
    message: str
    subject_id: int
    folder_id: Optional[int] = None
    conversation_id: Optional[int] = None


class PageChatRequest(BaseModel):
    message: str
    document_id: int
    page_number: int
    conversation_id: Optional[int] = None


class ChatResponse(BaseModel):
    message: str
    sources: list[SourceReference] = []
    conversation_id: int


class ConversationResponse(BaseModel):
    id: int
    subject_id: int
    title: Optional[str] = None
    created_at: str

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    id: int
    role: str
    content: str
    sources: Optional[list[SourceReference]] = None
    created_at: str

    model_config = {"from_attributes": True}


class ConversationDetailResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[MessageResponse]


class ConversationUpdate(BaseModel):
    """Body for renaming a conversation (PATCH /chat/conversations/{id})."""

    title: str = Field(min_length=1, max_length=512)


class ConversationSummary(BaseModel):
    """One row of the caller's global conversation list (Session 4; CONTRACTS C6).

    Returned by ``GET /chat/conversations`` — the caller's conversations across
    ALL spaces, newest-activity-first. ``subject_name`` lets the ChatGPT-style
    left sidebar show a space-name subtitle without a second request.
    ``updated_at`` is *derived* from the latest message time (or the
    conversation's own ``created_at`` when it has no messages yet) — computed in
    the listing query, NOT a stored column (no migration).
    """

    id: int
    subject_id: int
    subject_name: str
    title: Optional[str] = None
    created_at: str
    updated_at: str

