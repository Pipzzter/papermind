"""Async generation orchestration for study guides, quizzes, and flashcards.

Each ``generate_*`` coroutine takes an **own** ``AsyncSession`` (never a request
session — generation outlives the HTTP request that started it), the artifact
id, and the caller's API key + provider choice. It:

1. loads the artifact, marks it ``generating``;
2. resolves the scope to chunks, samples them for spread;
3. calls the model (map-reduce for guides; structured JSON for quizzes/decks);
4. persists children and marks ``completed`` — or marks ``failed`` with a
   message on any error (it never raises out; the background runner logs).

The provider name travels with the request instead of being re-resolved here,
because generation runs after the response has been sent: re-reading the user's
default at that point could silently switch models mid-flight if they changed it.
``build_client`` turns the pair into a
:class:`~app.services.agents.providers.BaseLLMClient`, and the LLM is only
reached through that interface — so tests mock at one boundary and neither
provider leaks into this module. The heavy work (LLM calls) is awaited, so the
event loop is never blocked.

Generation runs via a scoped ``asyncio.create_task`` kicked off by the router
(see ``services/study/runner.py``), NOT the ingestion queue: study generation is
a different unit of work (per-user key, different artifact tables) and reusing
the ingestion queue would conflate the two. This keeps ownership clean and
matches the plan's "scoped asyncio task with status updates" option.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.study import (
    Flashcard,
    FlashcardDeck,
    Quiz,
    QuizQuestion,
    StudyGuide,
    StudyStatus,
)
from app.schemas.study import (
    LLMFlashcardResponse,
    LLMQuizResponse,
)
from app.services.agents.providers import build_client
from app.services.study.prompts import (
    build_flashcards_prompt,
    build_guide_map_prompt,
    build_guide_reduce_prompt,
    build_quiz_prompt,
    format_chunks_for_prompt,
    validate_flashcards,
    validate_quiz_questions,
)
from app.services.study.scope import (
    ScopeChunk,
    load_scope_chunks,
    resolve_scope_document_ids,
    sample_chunks_spread,
)

logger = logging.getLogger(__name__)

# Sampling budgets (chunks) fed to the LLM per artifact type. Guides summarize
# per-document then reduce, so they can take more total context; quizzes/decks
# sample a spread.
_GUIDE_CHUNKS_PER_DOC = 40
_QUIZ_SAMPLE_CHUNKS = 40
_DECK_SAMPLE_CHUNKS = 40

# A quiz needs at least this many valid questions to be considered a success.
_MIN_QUIZ_QUESTIONS = 3
# A deck needs at least this many valid cards to be considered a success.
_MIN_DECK_CARDS = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _mark_failed(
    session: AsyncSession, artifact, message: str
) -> None:
    """Flip an artifact to failed with a message (best-effort)."""
    try:
        await session.rollback()
        artifact = await session.merge(artifact)
        artifact.status = StudyStatus.FAILED
        artifact.error_message = message[:1000]
        artifact.completed_at = _now()
        await session.commit()
    except Exception:  # noqa: BLE001 - nothing more we can do
        logger.exception("Failed to mark study artifact failed")


# --------------------------------------------------------------------------- #
# A. Study guide
# --------------------------------------------------------------------------- #
async def generate_study_guide(
    session: AsyncSession,
    guide_id: int,
    api_key: str,
    *,
    provider: str | None = None,
) -> None:
    """Generate a guide via map-reduce over the scope's documents."""
    guide = await session.get(StudyGuide, guide_id)
    if guide is None:
        logger.warning("Study guide %s vanished before generation", guide_id)
        return
    try:
        guide.status = StudyStatus.GENERATING
        await session.commit()

        doc_ids = await resolve_scope_document_ids(
            session,
            subject_id=guide.subject_id,
            # The guide is private to its creator, so they are the only viewer
            # whose per-document visibility matters (see scope.py).
            user_id=guide.user_id,
            document_id=guide.document_id,
            folder_id=guide.folder_id,
        )
        if not doc_ids:
            await _mark_failed(
                session, guide, "No completed documents in the selected scope."
            )
            return

        client = build_client(provider, api_key)

        # MAP: summarize each document's chunks (in reading order).
        per_doc_summaries: list[str] = []
        for doc_id in doc_ids:
            chunks = await load_scope_chunks(session, [doc_id])
            chunks = sample_chunks_spread(chunks, _GUIDE_CHUNKS_PER_DOC)
            if not chunks:
                continue
            filename = chunks[0].filename
            chunks_text = format_chunks_for_prompt(chunks)
            prompt = build_guide_map_prompt(filename, chunks_text)
            resp = await client.generate(prompt)
            summary = (resp.text or "").strip()
            if summary:
                per_doc_summaries.append(f"# {filename}\n\n{summary}")

        if not per_doc_summaries:
            await _mark_failed(
                session, guide, "The model returned no usable summary."
            )
            return

        # REDUCE: synthesize a single guide.
        reduce_prompt = build_guide_reduce_prompt(guide.title, per_doc_summaries)
        final = await client.generate(reduce_prompt)
        content_md = (final.text or "").strip()
        if not content_md:
            await _mark_failed(
                session, guide, "The model returned an empty study guide."
            )
            return

        guide.content_md = content_md
        guide.status = StudyStatus.COMPLETED
        guide.completed_at = _now()
        await session.commit()
        logger.info("Generated study guide %s", guide_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Study guide generation failed for %s", guide_id)
        await _mark_failed(session, guide, f"Generation failed: {exc}")


# --------------------------------------------------------------------------- #
# B. Quiz
# --------------------------------------------------------------------------- #
async def generate_quiz(
    session: AsyncSession,
    quiz_id: int,
    api_key: str,
    *,
    provider: str | None = None,
    num_questions: int,
    question_mix: str,
) -> None:
    """Generate quiz questions from a spread sample of the scope's chunks."""
    quiz = await session.get(Quiz, quiz_id)
    if quiz is None:
        logger.warning("Quiz %s vanished before generation", quiz_id)
        return
    try:
        quiz.status = StudyStatus.GENERATING
        await session.commit()

        chunks = await _sampled_scope_chunks(
            session,
            subject_id=quiz.subject_id,
            user_id=quiz.user_id,
            document_id=quiz.document_id,
            folder_id=quiz.folder_id,
            max_chunks=_QUIZ_SAMPLE_CHUNKS,
        )
        if not chunks:
            await _mark_failed(
                session, quiz, "No completed documents in the selected scope."
            )
            return

        client = build_client(provider, api_key)
        prompt = build_quiz_prompt(
            chunks_text=format_chunks_for_prompt(chunks),
            num_questions=num_questions,
            question_mix=question_mix,
        )
        try:
            parsed = await client.generate_structured(prompt, LLMQuizResponse)
        except Exception as exc:  # noqa: BLE001
            await _mark_failed(session, quiz, f"Model call failed: {exc}")
            return

        valid = validate_quiz_questions(parsed.questions)
        if len(valid) < _MIN_QUIZ_QUESTIONS:
            await _mark_failed(
                session,
                quiz,
                "The model did not return enough valid questions "
                f"({len(valid)} usable).",
            )
            return

        # Map each question's 1-based source page back to a real document id in
        # scope. We attribute questions to the first document in scope when the
        # page can't be uniquely resolved (single-doc scope is exact).
        page_to_doc = _build_page_document_index(chunks)
        for pos, q in enumerate(valid[:num_questions]):
            source_doc_id = _resolve_source_document(
                q["source_page"], page_to_doc, chunks
            )
            session.add(
                QuizQuestion(
                    quiz_id=quiz.id,
                    position=pos,
                    type=q["type"],
                    question=q["question"],
                    options=q["options"],
                    correct_answer=q["correct_answer"],
                    explanation=q["explanation"],
                    source_document_id=source_doc_id,
                    source_page=q["source_page"],
                )
            )

        quiz.status = StudyStatus.COMPLETED
        quiz.completed_at = _now()
        await session.commit()
        logger.info("Generated quiz %s with %d questions", quiz_id, len(valid))
    except Exception as exc:  # noqa: BLE001
        logger.exception("Quiz generation failed for %s", quiz_id)
        await _mark_failed(session, quiz, f"Generation failed: {exc}")


# --------------------------------------------------------------------------- #
# C. Flashcard deck
# --------------------------------------------------------------------------- #
async def generate_deck(
    session: AsyncSession,
    deck_id: int,
    api_key: str,
    *,
    provider: str | None = None,
    max_cards: int,
) -> None:
    """Generate flashcards from a spread sample of the scope's chunks."""
    deck = await session.get(FlashcardDeck, deck_id)
    if deck is None:
        logger.warning("Deck %s vanished before generation", deck_id)
        return
    try:
        deck.status = StudyStatus.GENERATING
        await session.commit()

        chunks = await _sampled_scope_chunks(
            session,
            subject_id=deck.subject_id,
            user_id=deck.user_id,
            document_id=deck.document_id,
            folder_id=deck.folder_id,
            max_chunks=_DECK_SAMPLE_CHUNKS,
        )
        if not chunks:
            await _mark_failed(
                session, deck, "No completed documents in the selected scope."
            )
            return

        client = build_client(provider, api_key)
        prompt = build_flashcards_prompt(
            chunks_text=format_chunks_for_prompt(chunks),
            max_cards=max_cards,
        )
        try:
            parsed = await client.generate_structured(
                prompt, LLMFlashcardResponse
            )
        except Exception as exc:  # noqa: BLE001
            await _mark_failed(session, deck, f"Model call failed: {exc}")
            return

        valid = validate_flashcards(parsed.cards)
        if len(valid) < _MIN_DECK_CARDS:
            await _mark_failed(
                session,
                deck,
                f"The model returned too few valid cards ({len(valid)}).",
            )
            return

        page_to_doc = _build_page_document_index(chunks)
        for c in valid[:max_cards]:
            source_doc_id = _resolve_source_document(
                c["source_page"], page_to_doc, chunks
            )
            session.add(
                Flashcard(
                    deck_id=deck.id,
                    front=c["front"],
                    back=c["back"],
                    source_document_id=source_doc_id,
                    source_page=c["source_page"],
                    # New cards are due immediately.
                    due_at=_now(),
                )
            )

        deck.status = StudyStatus.COMPLETED
        deck.completed_at = _now()
        await session.commit()
        logger.info("Generated deck %s with %d cards", deck_id, len(valid))
    except Exception as exc:  # noqa: BLE001
        logger.exception("Deck generation failed for %s", deck_id)
        await _mark_failed(session, deck, f"Generation failed: {exc}")


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
async def _sampled_scope_chunks(
    session: AsyncSession,
    *,
    subject_id: int,
    user_id: int | None,
    document_id: int | None,
    folder_id: int | None,
    max_chunks: int,
) -> list[ScopeChunk]:
    """Resolve scope -> load chunks -> sample a spread. May return ``[]``.

    ``user_id`` is the artifact's creator; it narrows the scope to documents
    that user may actually see (see ``scope.resolve_scope_document_ids``).
    """
    doc_ids = await resolve_scope_document_ids(
        session,
        subject_id=subject_id,
        user_id=user_id,
        document_id=document_id,
        folder_id=folder_id,
    )
    if not doc_ids:
        return []
    all_chunks = await load_scope_chunks(session, doc_ids)
    return sample_chunks_spread(all_chunks, max_chunks)


def _build_page_document_index(
    chunks: list[ScopeChunk],
) -> dict[int, int]:
    """Map a 0-based page number -> a document id (best-effort, first wins).

    Used to attribute a question/card's ``source_page`` to a document. With a
    single-document scope this is exact; with multiple documents sharing page
    numbers it's a heuristic (first document seen at that page).
    """
    index: dict[int, int] = {}
    for ch in chunks:
        index.setdefault(ch.page_number, ch.document_id)
    return index


def _resolve_source_document(
    source_page: int | None,
    page_to_doc: dict[int, int],
    chunks: list[ScopeChunk],
) -> int | None:
    """Pick a source document id for a generated item.

    If every chunk in scope is from one document, always attribute to it.
    Otherwise map via the page index; fall back to ``None`` if unknown.
    """
    doc_ids = {c.document_id for c in chunks}
    if len(doc_ids) == 1:
        return next(iter(doc_ids))
    if source_page is not None and source_page in page_to_doc:
        return page_to_doc[source_page]
    return None
