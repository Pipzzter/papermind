from datetime import datetime

from app.db.base import Base
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func


class Conversation(Base):
    __tablename__ = "conversations"

    id: int = Column(Integer, primary_key=True, index=True)
    user_id: int = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    subject_id: int = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: str = Column(String(512), nullable=True)
    created_at: datetime = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # --- Retrieval scope of the LAST turn (CONTRACTS C4) ---------------------
    # Migration ``b8d2e5a1c936``. Without these, scope lived only in a frontend
    # ref: reload the page or reopen a conversation from the sidebar and "chat
    # with this document" silently widened back to the whole space, which is
    # what made the feature feel broken.
    #
    # All nullable, no server default: a conversation predating the migration
    # has ``scope_kind IS NULL``, which reads as 'subject' (the whole space).
    #
    # Both FKs are ON DELETE SET NULL, never CASCADE — deleting a document must
    # not delete the conversation *about* that document. The chat survives and
    # degrades to whole-space (see ``_resolve_scopes`` in the chat router).
    scope_kind: str | None = Column(String(16), nullable=True)
    scope_folder_id: int | None = Column(
        Integer, ForeignKey("folders.id", ondelete="SET NULL"), nullable=True
    )
    scope_document_id: int | None = Column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    # 0-based, matching ``PageChatRequest.page_number`` on the wire; the label
    # rendered for humans adds 1.
    scope_page_number: int | None = Column(Integer, nullable=True)

    user = relationship("User")
    subject = relationship("Subject", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at")

    def set_scope(
        self,
        kind: str,
        *,
        folder_id: int | None = None,
        document_id: int | None = None,
        page_number: int | None = None,
    ) -> None:
        """Record the scope of the turn just answered — **last turn wins**.

        Every field is assigned (not merged) so narrowing to a document and then
        widening back to the whole space really clears ``scope_document_id``
        instead of leaving a stale id behind a ``kind='subject'``.

        Shared by both agents (RAG and page chat) so the two can never disagree
        about how a scope is written.
        """
        self.scope_kind = kind
        self.scope_folder_id = folder_id
        self.scope_document_id = document_id
        self.scope_page_number = page_number

