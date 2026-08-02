"""Resolve a study *scope* to a set of chunks, and sample them for generation.

A scope is one of:
- **subject** — all completed documents in the subject;
- **folder** — the folder plus every descendant folder (recursive), completed
  documents only;
- **document** — a single completed document.

``resolve_scope_document_ids`` turns a scope into the list of *document ids* in
scope (completed only). ``load_scope_chunks`` then loads those documents' chunks
ordered by (document_id, page_number, chunk_index) so summaries respect reading
order. ``sample_chunks_spread`` picks a bounded subset that is **spread across
pages and documents** rather than just taking the first N — critical so a quiz /
deck built from a 200-page book doesn't only cover chapter 1.

Only chunks from ``completed`` documents are ever returned (a half-ingested
document has no usable chunks). Coarse access control — "may this user open
this space at all" — is the *caller's* job; these helpers assume the
subject/document/folder was already authorized. **Per-document** visibility is
not, and is enforced here: see ``resolve_scope_document_ids``.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, IngestionStatus
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.services.access import (
    collect_folder_subtree_document_ids,
    visible_document_ids,
)


@dataclass(frozen=True)
class ScopeChunk:
    """A minimal chunk record used by generation prompts."""

    chunk_id: int
    document_id: int
    filename: str
    page_number: int
    chunk_index: int
    section_title: str | None
    content: str


async def resolve_scope_document_ids(
    session: AsyncSession,
    *,
    subject_id: int,
    user_id: int | None,
    document_id: int | None = None,
    folder_id: int | None = None,
) -> list[int]:
    """Return the ids of **completed**, **visible** documents in the requested scope.

    Exactly the document (if ``document_id``), the folder subtree (if
    ``folder_id``), or the whole subject (neither) — always filtered to
    ``status == 'completed'``. An empty list means "nothing generatable in
    scope" and the caller should surface a friendly error rather than calling
    the LLM with no context.

    ``user_id`` is the person the artifact is being generated **for** (study
    artifacts are private to their creator, so that is the only viewer that
    matters). The resolved ids are intersected with
    :func:`~app.services.access.visible_document_ids`, which returns ``None``
    for "unrestricted" — so an owner or member is unaffected and pays no extra
    filtering, while a non-member browsing a *public* space can no longer
    launder another user's "Members only" material through a generated guide,
    quiz or deck. Space access itself is still the caller's check; this only
    narrows *which documents inside it* feed the LLM.

    It is keyword-**required** rather than defaulted: an accidentally omitted
    viewer would silently reopen that hole, so every call site has to say who it
    is generating for. Pass ``None`` only for a genuinely trusted/system context
    that intends no filtering at all (nothing does today).
    """
    stmt = select(Document.id).where(
        Document.subject_id == subject_id,
        Document.status == IngestionStatus.COMPLETED,
    )

    if document_id is not None:
        stmt = stmt.where(Document.id == document_id)
    elif folder_id is not None:
        subtree_ids = await collect_folder_subtree_document_ids(
            session, subject_id=subject_id, folder_id=folder_id
        )
        if not subtree_ids:
            return []
        stmt = stmt.where(Document.id.in_(subtree_ids))

    if user_id is not None:
        subject = (
            await session.execute(
                select(Subject).where(Subject.id == subject_id)
            )
        ).scalar_one_or_none()
        if subject is None:
            # The space vanished mid-generation; nothing is in scope. Returning
            # [] (not raising) keeps this usable from the background worker,
            # which turns an empty scope into a friendly "failed" artifact.
            return []
        allowed = await visible_document_ids(session, subject, user_id)
        if allowed is not None:
            # ``None`` is the unrestricted sentinel (owner/member); a list — even
            # an empty one — is a real restriction and must be applied.
            if not allowed:
                return []
            stmt = stmt.where(Document.id.in_(allowed))

    rows = (await session.execute(stmt)).all()
    return [row[0] for row in rows]


async def load_scope_chunks(
    session: AsyncSession,
    document_ids: list[int],
    *,
    limit: int | None = None,
) -> list[ScopeChunk]:
    """Load chunks for ``document_ids`` in reading order (doc, page, chunk).

    Returns ``[]`` for an empty ``document_ids`` without touching the DB.
    ``limit`` caps the number of rows fetched (safety valve for huge scopes);
    ``None`` means no cap.
    """
    if not document_ids:
        return []

    stmt = (
        select(
            DocumentChunk.id,
            DocumentChunk.document_id,
            Document.filename,
            DocumentChunk.page_number,
            DocumentChunk.chunk_index,
            DocumentChunk.section_title,
            DocumentChunk.content,
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(DocumentChunk.document_id.in_(document_ids))
        .order_by(
            DocumentChunk.document_id,
            DocumentChunk.page_number,
            DocumentChunk.chunk_index,
        )
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    rows = (await session.execute(stmt)).all()
    return [
        ScopeChunk(
            chunk_id=r[0],
            document_id=r[1],
            filename=r[2],
            page_number=r[3],
            chunk_index=r[4],
            section_title=r[5],
            content=r[6],
        )
        for r in rows
    ]


def sample_chunks_spread(
    chunks: list[ScopeChunk], max_chunks: int
) -> list[ScopeChunk]:
    """Pick up to ``max_chunks`` chunks spread across documents and pages.

    Strategy: round-robin across documents (so every document contributes),
    and *within* a document take an evenly-spaced stride across that document's
    chunks (so we don't cluster on the first pages). Deterministic — no RNG —
    so tests are stable and a re-generation over the same corpus is comparable.

    - ``max_chunks <= 0`` returns ``[]``.
    - If there are fewer chunks than ``max_chunks``, all are returned (in
      reading order).
    - The result preserves reading order (sorted by doc, page, chunk_index) so
      downstream prompts still read coherently.
    """
    if max_chunks <= 0 or not chunks:
        return []
    if len(chunks) <= max_chunks:
        # Already ordered by the loader; return a stable copy.
        return list(chunks)

    # Group chunks by document, preserving the loader's reading order.
    by_doc: dict[int, list[ScopeChunk]] = {}
    for ch in chunks:
        by_doc.setdefault(ch.document_id, []).append(ch)

    doc_ids = list(by_doc.keys())
    n_docs = len(doc_ids)

    # Target per-document quota (spread the budget across documents). Documents
    # with fewer chunks than their quota give the surplus back to the pool,
    # which the round-robin below redistributes.
    base_quota = max(1, max_chunks // n_docs)

    # For each document, take an evenly-spaced stride of up to `quota` chunks.
    picked_per_doc: dict[int, list[ScopeChunk]] = {}
    for doc_id in doc_ids:
        doc_chunks = by_doc[doc_id]
        quota = min(base_quota, len(doc_chunks))
        picked_per_doc[doc_id] = _evenly_spaced(doc_chunks, quota)

    selected: dict[int, ScopeChunk] = {}
    for lst in picked_per_doc.values():
        for ch in lst:
            selected[ch.chunk_id] = ch

    # Round-robin top-up across documents until we hit max_chunks or run dry.
    if len(selected) < max_chunks:
        # Remaining (not-yet-selected) chunks per document, in reading order.
        remaining: dict[int, list[ScopeChunk]] = {
            doc_id: [c for c in by_doc[doc_id] if c.chunk_id not in selected]
            for doc_id in doc_ids
        }
        progressed = True
        while len(selected) < max_chunks and progressed:
            progressed = False
            for doc_id in doc_ids:
                if len(selected) >= max_chunks:
                    break
                bucket = remaining[doc_id]
                if bucket:
                    ch = bucket.pop(0)
                    selected[ch.chunk_id] = ch
                    progressed = True

    # Return in reading order (doc, page, chunk_index).
    ordered = sorted(
        selected.values(),
        key=lambda c: (c.document_id, c.page_number, c.chunk_index),
    )
    return ordered[:max_chunks]


def _evenly_spaced(items: list[ScopeChunk], k: int) -> list[ScopeChunk]:
    """Return ``k`` items sampled at an even stride across ``items``.

    ``k <= 0`` -> ``[]``; ``k >= len(items)`` -> all items. Otherwise picks
    indices ``round(i * (n-1) / (k-1))`` for ``i`` in ``0..k-1`` so the first
    and last items are always included and the rest are spread evenly.
    """
    n = len(items)
    if k <= 0:
        return []
    if k >= n:
        return list(items)
    if k == 1:
        return [items[0]]
    idxs = sorted({round(i * (n - 1) / (k - 1)) for i in range(k)})
    return [items[i] for i in idxs]
