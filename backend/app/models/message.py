from datetime import datetime

from app.db.base import Base
from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class Message(Base):
    __tablename__ = "messages"

    id: int = Column(Integer, primary_key=True, index=True)
    conversation_id: int = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role: str = Column(Enum("user", "assistant", name="message_role"), nullable=False)
    content: str = Column(Text, nullable=False)
    sources = Column(JSONB, nullable=True)  # [{document_id, filename, page_number, snippet, chunk_id}]
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation = relationship("Conversation", back_populates="messages")

