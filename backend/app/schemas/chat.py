from typing import Optional

from pydantic import BaseModel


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

