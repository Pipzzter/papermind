from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.schemas.user import AIProviderName

#: Label for the widest scope — shown on every conversation that was never
#: narrowed, and on every conversation whose folder/document has since been
#: deleted or become invisible to the caller (see ``ConversationScope``).
WHOLE_SPACE_LABEL = "Whole space"


class SourceReference(BaseModel):
    document_id: int
    filename: str
    page_number: int
    snippet: str
    chunk_id: int


class ChatRequest(BaseModel):
    """One RAG chat turn, optionally narrowed to a folder or a single document.

    Scope is expressed exactly like ``ScopeRequest`` in ``schemas/study.py``:
    **flat optional fields plus a validator**, not a nested object, so every
    pre-scope client keeps working unchanged. At most one of ``folder_id`` /
    ``document_id`` may be set (neither = the whole space); setting both is a
    422 rather than a silently-ignored field.

    There is deliberately **no ``page_number`` here**. "This page" is a *vision*
    question and routes to ``POST /chat/page`` (:class:`PageChatRequest`), which
    ships the rendered page image to a multimodal model; this endpoint only ever
    searches text chunks. Four UI scopes, two endpoints — see CONTRACTS C4.
    """

    message: str
    subject_id: int
    folder_id: Optional[int] = None
    document_id: Optional[int] = None
    conversation_id: Optional[int] = None
    # Per-request model override from the picker. ``None`` (the default, and what
    # every pre-picker client sends) means "use my default provider". Naming a
    # provider the caller has no key for is a **422**, never a silent fallback —
    # see ``require_ai_credentials``.
    provider: Optional[AIProviderName] = None

    @model_validator(mode="after")
    def _at_most_one_narrow_scope(self) -> "ChatRequest":
        if self.folder_id is not None and self.document_id is not None:
            raise ValueError(
                "Provide at most one of folder_id or document_id (or neither "
                "for the whole space)."
            )
        return self


class PageChatRequest(BaseModel):
    message: str
    document_id: int
    page_number: int
    conversation_id: Optional[int] = None
    # Same per-request override as ``ChatRequest`` (see above).
    provider: Optional[AIProviderName] = None


class ChatResponse(BaseModel):
    message: str
    sources: list[SourceReference] = []
    conversation_id: int


class ConversationScope(BaseModel):
    """What a conversation was last scoped to, resolved for display (C4).

    Persisted on ``conversations`` (migration ``b8d2e5a1c936``) so reopening a
    chat from the sidebar restores "chat with this document" instead of silently
    widening back to the whole space.

    ``label`` is built **server-side** — the sidebar renders a scope chip per row
    and must not fire a request per row to name it. ``page_number`` is 0-based,
    matching ``PageChatRequest.page_number`` on the wire so a client can re-send
    this object verbatim; the label adds 1 for human display.

    A scope whose folder/document was deleted or is no longer visible to the
    caller degrades to ``kind='subject'`` / ``label='Whole space'``. There is no
    such thing as a broken chip, and no filename leaks out of the history of a
    space the caller has left.
    """

    kind: Literal["subject", "folder", "document", "page"] = "subject"
    folder_id: Optional[int] = None
    document_id: Optional[int] = None
    page_number: Optional[int] = None
    label: str = WHOLE_SPACE_LABEL


def whole_space_scope() -> ConversationScope:
    """The default/degraded scope. A function, not a shared module-level
    instance, so no caller can mutate the fallback for everyone else."""
    return ConversationScope(kind="subject", label=WHOLE_SPACE_LABEL)


class ConversationResponse(BaseModel):
    id: int
    subject_id: int
    title: Optional[str] = None
    created_at: str
    scope: ConversationScope = Field(default_factory=whole_space_scope)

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

    ``scope`` (CONTRACTS C4) lets the sidebar render a scope chip per row. Its
    ``label`` is resolved for the WHOLE page in a fixed number of batched
    queries (see ``_resolve_scopes``), never one lookup per row.
    """

    id: int
    subject_id: int
    subject_name: str
    title: Optional[str] = None
    created_at: str
    updated_at: str
    scope: ConversationScope = Field(default_factory=whole_space_scope)

