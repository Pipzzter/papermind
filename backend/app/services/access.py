"""Access-control helpers for subjects, documents, and per-user AI keys.

These encode the exact rules from the API contract:

- subject_accessible(S, U) := S.is_global OR S.owner_id == U.id
  OR (U.id in subject_members for S)
- document_accessible(D, U) := D.is_global OR D.owner_id == U.id
  OR subject_accessible(D.subject, U)
- members management / document delete := owner only

All "load + check" helpers raise ``HTTPException`` (404/403) so routers stay thin.

The AI-key gate at the bottom is a **delegate**, not a second implementation:
provider selection lives in exactly one place
(``services/agents/providers/orchestrator.py``) so chat, ingestion and study
generation can never disagree about which model runs a request.
"""

import logging

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.folder import Folder
from app.models.subject import Subject
from app.models.subject_member import SubjectMember
from app.models.user import User
from app.services.agents.providers import (
    AI_KEY_REQUIRED_DETAIL,
    BaseLLMClient,
    ResolvedAI,
    client_for_user,
    require_ai_credentials,
)

logger = logging.getLogger(__name__)

#: Legacy name for the "you need a key" 403 detail, kept importable because it
#: predates multi-provider support. The *text* is now provider-neutral (it names
#: both Gemini and OpenAI): a user may hold either key, so the message must not
#: send them to the wrong settings field.
GEMINI_KEY_REQUIRED_DETAIL = AI_KEY_REQUIRED_DETAIL


async def is_subject_member(
    session: AsyncSession, subject_id: int, user_id: int
) -> bool:
    """Return True if ``user_id`` is an explicit member of ``subject_id``."""
    result = await session.execute(
        select(SubjectMember.user_id).where(
            SubjectMember.subject_id == subject_id,
            SubjectMember.user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


async def subject_accessible(
    session: AsyncSession, subject: Subject, user: User
) -> bool:
    """subject_accessible(S, U): global OR owned OR a member."""
    if subject.is_global:
        return True
    if subject.owner_id == user.id:
        return True
    return await is_subject_member(session, subject.id, user.id)


async def document_accessible(
    session: AsyncSession, document: Document, user: User
) -> bool:
    """document_accessible(D, U): global OR owned OR its subject is accessible."""
    if document.is_global:
        return True
    if document.owner_id == user.id:
        return True
    subject = document.subject
    if subject is None:
        result = await session.execute(
            select(Subject).where(Subject.id == document.subject_id)
        )
        subject = result.scalar_one_or_none()
    if subject is None:
        return False
    return await subject_accessible(session, subject, user)


async def visible_document_ids(
    session: AsyncSession, subject: Subject, user_id: int | None
) -> list[int] | None:
    """Per-document visibility for a space (DECISIONS D2 / CONTRACTS C5 / C2).

    Returns the ids of documents in ``subject`` that ``user_id`` may see, OR
    ``None`` as a sentinel meaning "no restriction — every document is visible"
    (so callers can skip filtering / pass ``None`` straight to the retriever,
    which reads ``None`` as "whole subject").

    Rule:
    - The space **owner** and any explicit **member** see ALL documents -> ``None``.
    - Anyone else (a community browser of a *public* space; a private space is
      never reachable by a non-member) sees only ``is_global=True`` documents ->
      an explicit id list (possibly empty).

    **What "hidden" actually means.** ``is_global=False`` hides a document from
    **non-members of a public space and from nobody else**. It is NOT "only me":
    the owner and every member — including anyone who joins later — sees it, and
    in a *private* space the flag is inert because everyone who can reach the
    space is already owner-or-member. Any UI that renders this flag as "Private"
    or "Only me" is lying to the user; the frozen wording is "Members only" vs
    "Visible to visitors" (CONTRACTS C2). Leaving a space does **not** withdraw
    the documents you uploaded into it — they stay, and stay visible to the
    owner and remaining members.

    Visibility is editable after upload (``PATCH /documents/{id}``, C2) by the
    **document owner or the space owner** — see
    :func:`ensure_can_edit_document_visibility`. It is therefore not safe to
    cache a document's visibility across requests.

    This is applied in ``list_documents`` (the requester's listing), in the RAG
    retriever's candidate set (``agent.py`` intersects it with any folder scope
    before calling ``HybridRetriever.search``), in study-scope resolution
    (``services/study/scope.py`` — otherwise a non-member could generate a guide
    out of material they may not read) and in the direct-fetch guard
    :func:`require_document_fetch_access` (raw bytes, page images, ingestion
    status). ``document_accessible`` keeps its separate, deliberately laxer
    by-id rule, which is exactly why those four call sites layer this on top.

    Takes ``user_id`` (not a full ``User``) because the RAG agent only carries
    the id; the owner/membership checks need nothing more. ``None`` user_id is
    treated as a non-member (defensive; requests always carry a real user).
    """
    if user_id is not None and subject.owner_id == user_id:
        return None
    if user_id is not None and await is_subject_member(session, subject.id, user_id):
        return None
    rows = await session.execute(
        select(Document.id).where(
            Document.subject_id == subject.id,
            Document.is_global.is_(True),
        )
    )
    return [row[0] for row in rows.all()]


async def get_subject_or_404(
    session: AsyncSession, *, subject_id: int | None = None, slug: str | None = None
) -> Subject:
    """Load a subject by id or slug, raising 404 if it does not exist."""
    stmt = select(Subject)
    if subject_id is not None:
        stmt = stmt.where(Subject.id == subject_id)
    elif slug is not None:
        stmt = stmt.where(Subject.slug == slug)
    else:  # pragma: no cover - defensive
        raise ValueError("get_subject_or_404 requires subject_id or slug")

    result = await session.execute(stmt)
    subject = result.scalar_one_or_none()
    if subject is None:
        raise HTTPException(status_code=404, detail="Space not found")
    return subject


async def require_subject_access(
    session: AsyncSession, *, subject_id: int | None = None, slug: str | None = None,
    user: User,
) -> Subject:
    """Load a subject (404 if missing) and enforce access (403 if denied)."""
    subject = await get_subject_or_404(session, subject_id=subject_id, slug=slug)
    if not await subject_accessible(session, subject, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this space",
        )
    return subject


async def require_subject_owner(
    session: AsyncSession, subject_id: int, user: User
) -> Subject:
    """Load a subject (404 if missing) and require the caller is its owner."""
    subject = await get_subject_or_404(session, subject_id=subject_id)
    if subject.owner_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the space owner can perform this action",
        )
    return subject


async def get_document_or_404(
    session: AsyncSession, document_id: int
) -> Document:
    """Load a document by id, raising 404 if it does not exist."""
    result = await session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


async def require_document_access(
    session: AsyncSession, document_id: int, user: User
) -> Document:
    """Load a document (404 if missing) and enforce read access (403 if denied)."""
    document = await get_document_or_404(session, document_id)
    if not await document_accessible(session, document, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this document",
        )
    return document


async def require_document_fetch_access(
    session: AsyncSession, document_id: int, user: User
) -> Document:
    """Load a document for RAW-BYTE / page-image serving, enforcing per-doc visibility.

    Stricter than ``require_document_access``: inside a *public* space a
    non-owner/non-member may fetch ONLY a ``is_global`` ("Shared") document's
    bytes — an "Only me" (``is_global=False``) document returns **404** (hidden,
    not merely forbidden) even though its parent space is world-readable.

    This closes the direct-fetch IDOR residual documented in CONTRACTS C5:
    ``document_accessible`` deliberately allows ANY document in a public space
    by id (its ``subject_accessible`` fallback is satisfied by
    ``subject.is_global``), so the serving endpoints layer ``visible_document_ids``
    on top — the same rule already enforced in listing (``list_documents``) and
    RAG retrieval — so a community browser can never pull another user's private
    material by guessing its id.

    Order matters: ``require_document_access`` runs first (so a truly private
    space still 403s and an unknown id still 404s), then the visibility filter is
    applied. Owners and explicit members are unrestricted
    (``visible_document_ids`` returns its ``None`` sentinel). 404 (not 403) hides
    the very existence of the private document from a non-member.
    """
    document = await require_document_access(session, document_id, user)
    subject = await get_subject_or_404(session, subject_id=document.subject_id)
    allowed = await visible_document_ids(session, subject, user.id)
    if allowed is not None and document.id not in set(allowed):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    return document


async def require_document_owner(
    session: AsyncSession, document_id: int, user: User
) -> Document:
    """Load a document (404 if missing) and require the caller is its owner."""
    document = await get_document_or_404(session, document_id)
    if document.owner_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the document owner can delete it",
        )
    return document


def ensure_can_edit_document_visibility(
    document: Document, subject: Subject, user: User
) -> None:
    """Require the caller may flip ``document.is_global`` (else 403) — CONTRACTS C2.

    Deliberately wider than :func:`require_document_owner`, which is
    document-owner-only: a **space owner** curating their own public space is a
    legitimate actor here. They already control the space's own publish flag and
    can delete the whole space, so letting them decide whether a member's upload
    is visible to visitors grants no new reach — while forbidding it would make
    a public space impossible to moderate.

    Deliberately *narrower* than read access: any member can read the document,
    but a member republishing someone else's upload to the whole internet is a
    disclosure they never consented to. Hence exactly two actors, never "any
    member" and never "any admin" (site admins moderate by deleting, not by
    publishing on a user's behalf).

    Synchronous — the caller has already loaded both rows, so this needs no
    session and stays trivially unit-testable.
    """
    if user.id in (document.owner_id, subject.owner_id):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only the document owner or the space owner can change its visibility",
    )


async def require_folder_in_subject(
    session: AsyncSession, *, folder_id: int, subject_id: int
) -> Folder:
    """Load a folder and require it belong to ``subject_id`` (else 400).

    Used to scope chat retrieval to a folder: a folder from a different subject
    (or a non-existent folder id) is rejected so callers cannot read across
    subject boundaries via the ``folder_id`` parameter.
    """
    result = await session.execute(select(Folder).where(Folder.id == folder_id))
    folder = result.scalar_one_or_none()
    if folder is None or folder.subject_id != subject_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Folder does not belong to this space",
        )
    return folder


async def collect_folder_subtree_document_ids(
    session: AsyncSession, *, subject_id: int, folder_id: int
) -> list[int]:
    """Return ids of documents in ``folder_id`` plus all descendant folders.

    Loads every (id, parent_id) folder pair in the subject and BFS-walks the
    tree in memory from ``folder_id`` (a single query regardless of depth),
    yielding the inclusive set of folder ids ({folder_id} ∪ all descendants).
    Then selects ``Document.id`` for documents whose ``folder_id`` is in that
    set. Documents at the subject root (``folder_id IS NULL``) are excluded.

    The returned list may be empty (folder exists but contains no documents in
    its subtree); callers should treat an empty list as "no context".
    """
    rows = (
        await session.execute(
            select(Folder.id, Folder.parent_id).where(
                Folder.subject_id == subject_id
            )
        )
    ).all()

    # Build parent -> children adjacency within this subject, then BFS.
    children: dict[int | None, list[int]] = {}
    for fid, pid in rows:
        children.setdefault(pid, []).append(fid)

    subtree: set[int] = {folder_id}
    queue = list(children.get(folder_id, []))
    while queue:
        current = queue.pop()
        if current in subtree:
            continue
        subtree.add(current)
        queue.extend(children.get(current, []))

    doc_rows = (
        await session.execute(
            select(Document.id).where(
                Document.subject_id == subject_id,
                Document.folder_id.in_(subtree),
            )
        )
    ).all()
    return [row[0] for row in doc_rows]


def require_user_ai_credentials(
    user: User, requested: object = None
) -> ResolvedAI:
    """Resolve the provider + decrypted key for one AI request, or raise.

    Replaces the Gemini-only ``require_user_gemini_key``: a user may now hold a
    Gemini key, an OpenAI key, or both, and may override the choice per request
    (the model picker sends ``provider``). The rules live in the orchestrator —
    this is a thin delegate so every router shares one gate:

    - ``requested`` names a provider the user has no key for -> **422**. It is
      deliberately NOT a silent fallback: answering with the other model after
      the user explicitly picked one is worse than failing loudly.
    - no usable key for any provider -> **403** with
      :data:`AI_KEY_REQUIRED_DETAIL`. "Usable" excludes a stored key that no
      longer decrypts (rotated ``ENCRYPTION_KEY``), so the user is prompted to
      re-enter it rather than seeing a 500.

    Note this gate guards *generation* only. Embeddings always run on the
    server's OpenAI key, so ingestion's vector step is unaffected by it.
    """
    return require_ai_credentials(user, requested)


def require_user_ai_client(
    user: User, requested: object = None
) -> BaseLLMClient:
    """Same gate as :func:`require_user_ai_credentials`, returning a ready client.

    For call sites that hand a :class:`BaseLLMClient` straight to an agent
    (chat, page chat, short-answer grading) instead of forwarding a raw key to a
    background worker.
    """
    return client_for_user(user, requested)


def ensure_can_set_global(user: User, is_global: bool) -> None:
    """Guard for publishing content to the community (``is_global=True``).

    As of the v2 pivot (DECISIONS D2), **any authenticated user may publish their
    own space or document to the community** — the old admin-only gate blocked
    the entire sharing premise and has been removed. Ownership is still enforced,
    but by the *callers*: ``create_subject`` sets ``owner_id`` to the creator,
    ``update_subject`` runs ``require_subject_owner`` first, and Session 3's
    upload endpoint checks upload access before honoring an ``is_global`` flag.
    So there is nothing left to reject here; the function **remains a deliberate
    no-op** (keeping its call sites and signature stable) and is the single,
    documented place to reintroduce moderation/rate-limits on publishing later.
    Do not mistake it for the per-document visibility gate: that is
    :func:`ensure_can_edit_document_visibility`, which really does reject, and
    which C2's ``PATCH /documents/{id}`` runs *in addition* to this hook.

    ``user`` and ``is_global`` are accepted unchanged for call-site compatibility.
    """
    # Intentional no-op: publishing is open to all owners (see docstring).
    _ = (user, is_global)
