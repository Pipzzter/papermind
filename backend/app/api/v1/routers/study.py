"""Study-tools API router — guides, quizzes, and flashcards (all auth-protected).

Everything here is **private to the calling user**: even in a shared/global
subject, users only ever see and mutate their own guides/quizzes/decks. A
missing id and an artifact owned by someone else both return **404** (never 403)
so members of a shared subject cannot enumerate each other's study material.

Generation (guides/quizzes/decks) is asynchronous: the create endpoint validates
scope + resolves the caller's AI provider/key, inserts the artifact as
``pending``, kicks off a background task (``services/study/runner.py``), and
returns immediately with the artifact so the client can poll ``GET`` for status
→ ``completed``. The resolved provider travels *with* the job: the background
worker must not re-resolve it later, or a preference changed mid-generation
would finish the artifact on a different model than the one requested.

Mounted at ``/study`` (see ``routers/__init__.py``). Access to the underlying
subject/folder/document is enforced via ``services/access.py`` before any
generation is scheduled.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.ratelimit import STUDY_GENERATION_RATE_LIMIT, limiter
from app.db.session import get_session
from app.models.document import Document
from app.models.study import (
    Flashcard,
    FlashcardDeck,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    QuizQuestion,
    QuestionType,
    StudyGuide,
    StudyStatus,
)
from app.schemas.study import (
    CardCreate,
    CardUpdate,
    DeckCreate,
    DeckDetail,
    DeckListResponse,
    DeckSummary,
    FlashcardPublic,
    QuizAnswerResult,
    QuizAttemptResult,
    QuizAttemptStartResponse,
    QuizCreate,
    QuizDetail,
    QuizListResponse,
    QuizQuestionPublic,
    QuizSubmission,
    QuizSummary,
    ReviewGrade,
    ReviewNextResponse,
    ScopeRequest,
    StudyGuideCreate,
    StudyGuideDetail,
    StudyGuideListResponse,
    StudyGuideSummary,
    StudyOverviewResponse,
)
from app.services.access import (
    require_folder_in_subject,
    require_subject_access,
    require_user_ai_client,
    require_user_ai_credentials,
)
from app.services.study import grading, runner
from app.services.study.grading import GradeResult
from app.services.study.srs import (
    SrsState,
    VALID_GRADES,
    next_due,
    review as srs_review,
)
from app.services.agents.providers import BaseLLMClient

logger = logging.getLogger(__name__)
router = APIRouter()

# How many due cards a single review-next batch returns by default.
_DEFAULT_REVIEW_BATCH = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Shared scope validation
# --------------------------------------------------------------------------- #
async def _validate_scope(
    session: AsyncSession, scope: ScopeRequest, user
) -> None:
    """Enforce access to the subject and that any document/folder is in it.

    - Subject: 404 if missing, 403 if the caller lacks access.
    - ``folder_id``: 400 if it doesn't belong to the subject.
    - ``document_id``: 404 if missing, 400 if it belongs to another subject.

    (The ``ScopeRequest`` schema already rejects setting both document_id and
    folder_id.)
    """
    await require_subject_access(session, subject_id=scope.subject_id, user=user)

    if scope.folder_id is not None:
        await require_folder_in_subject(
            session, folder_id=scope.folder_id, subject_id=scope.subject_id
        )

    if scope.document_id is not None:
        doc = (
            await session.execute(
                select(Document).where(Document.id == scope.document_id)
            )
        ).scalar_one_or_none()
        if doc is None:
            raise HTTPException(status_code=404, detail="Document not found")
        if doc.subject_id != scope.subject_id:
            raise HTTPException(
                status_code=400,
                detail="Document does not belong to this space",
            )


# =========================================================================== #
# 0. COMBINED OVERVIEW
# =========================================================================== #
@router.get("/overview", response_model=StudyOverviewResponse)
async def study_overview(
    user: CurrentUser,
    subject_id: int = Query(...),
    session: AsyncSession = Depends(get_session),
):
    """All three study lists for one subject in a single round trip.

    Identical content to ``GET /study/{guides,quizzes,decks}`` called
    separately — the element schemas are the same objects — but it resolves the
    caller and checks subject access **once** instead of three times. Opening
    the Learn tab used to cost three independent auth + access lookups plus a
    three-way race on the slowest list; this collapses that to one.

    The three individual endpoints remain and are unchanged; a client that does
    not know about this route keeps working.
    """
    await require_subject_access(session, subject_id=subject_id, user=user)
    return StudyOverviewResponse(
        guides=await _guides_for(session, subject_id, user.id),
        quizzes=await _quizzes_for(session, subject_id, user.id),
        decks=await _decks_for(session, subject_id, user.id),
    )


# =========================================================================== #
# A. STUDY GUIDES
# =========================================================================== #
@router.post("/guides", response_model=StudyGuideDetail, status_code=201)
@limiter.limit(STUDY_GENERATION_RATE_LIMIT)
async def create_guide(
    request: Request,
    body: StudyGuideCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a study guide and kick off background generation.

    Requires subject access + a usable AI key (403 without one; 422 when
    ``body.provider`` names a provider the caller has no key for). Returns the
    guide immediately as ``pending``; poll ``GET /study/guides/{id}`` for status.
    ``request`` is required by slowapi to key the per-IP generation limit.
    """
    await _validate_scope(session, body, user)
    resolved = require_user_ai_credentials(user, body.provider)

    title = (body.title or "").strip() or "Study guide"
    guide = StudyGuide(
        user_id=user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        folder_id=body.folder_id,
        title=title,
        status=StudyStatus.PENDING,
    )
    session.add(guide)
    await session.commit()
    await session.refresh(guide)

    runner.start_guide_generation(
        guide.id, api_key=resolved.api_key, provider=resolved.provider.value
    )
    return StudyGuideDetail.model_validate(guide)


@router.get("/guides", response_model=StudyGuideListResponse)
async def list_guides(
    user: CurrentUser,
    subject_id: int = Query(...),
    session: AsyncSession = Depends(get_session),
):
    """List the caller's own guides for an accessible subject (newest first)."""
    await require_subject_access(session, subject_id=subject_id, user=user)
    return StudyGuideListResponse(
        guides=await _guides_for(session, subject_id, user.id)
    )


@router.get("/guides/{guide_id}", response_model=StudyGuideDetail)
async def get_guide(
    guide_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get one of the caller's own guides (404 if missing or not owned)."""
    guide = await _load_owned(session, StudyGuide, guide_id, user)
    return StudyGuideDetail.model_validate(guide)


@router.delete("/guides/{guide_id}", status_code=204)
async def delete_guide(
    guide_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete one of the caller's own guides (owner-only, 204)."""
    guide = await _load_owned(session, StudyGuide, guide_id, user)
    await session.delete(guide)
    await session.commit()
    return Response(status_code=204)


# =========================================================================== #
# B. QUIZZES
# =========================================================================== #
@router.post("/quizzes", response_model=QuizSummary, status_code=201)
@limiter.limit(STUDY_GENERATION_RATE_LIMIT)
async def create_quiz(
    request: Request,
    body: QuizCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a quiz and kick off background generation.

    Requires subject access + a usable AI key (403 without one; 422 for a
    ``provider`` the caller has no key for). Returns the quiz as ``pending``;
    poll ``GET /study/quizzes/{id}`` for status/questions.
    ``request`` is required by slowapi to key the per-IP generation limit.
    """
    await _validate_scope(session, body, user)
    resolved = require_user_ai_credentials(user, body.provider)

    title = (body.title or "").strip() or "Quiz"
    quiz = Quiz(
        user_id=user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        folder_id=body.folder_id,
        title=title,
        status=StudyStatus.PENDING,
    )
    session.add(quiz)
    await session.commit()
    await session.refresh(quiz)

    runner.start_quiz_generation(
        quiz.id,
        api_key=resolved.api_key,
        provider=resolved.provider.value,
        num_questions=body.num_questions,
        question_mix=body.question_mix,
    )
    return await _quiz_summary(session, quiz)


@router.get("/quizzes", response_model=QuizListResponse)
async def list_quizzes(
    user: CurrentUser,
    subject_id: int = Query(...),
    session: AsyncSession = Depends(get_session),
):
    """List the caller's own quizzes for an accessible subject (newest first)."""
    await require_subject_access(session, subject_id=subject_id, user=user)
    return QuizListResponse(
        quizzes=await _quizzes_for(session, subject_id, user.id)
    )


@router.get("/quizzes/{quiz_id}", response_model=QuizDetail)
async def get_quiz(
    quiz_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get a quiz with its questions — WITHOUT answers/explanations (no spoil)."""
    quiz = await _load_owned(session, Quiz, quiz_id, user)
    questions = await _quiz_questions(session, quiz.id)
    summary = await _quiz_summary(session, quiz)
    return QuizDetail(
        **summary.model_dump(),
        questions=[QuizQuestionPublic.model_validate(q) for q in questions],
    )


@router.post(
    "/quizzes/{quiz_id}/attempts", response_model=QuizAttemptStartResponse
)
async def start_attempt(
    quiz_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Start a new attempt at one of the caller's completed quizzes.

    422 if the quiz isn't ``completed`` yet (nothing to attempt). Returns the
    attempt id + the spoiler-free questions.
    """
    quiz = await _load_owned(session, Quiz, quiz_id, user)
    if quiz.status != StudyStatus.COMPLETED:
        raise HTTPException(
            status_code=422, detail="Quiz is not ready to attempt yet"
        )
    questions = await _quiz_questions(session, quiz.id)
    if not questions:
        raise HTTPException(status_code=422, detail="Quiz has no questions")

    attempt = QuizAttempt(quiz_id=quiz.id, user_id=user.id)
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)

    return QuizAttemptStartResponse(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        started_at=attempt.started_at,
        questions=[QuizQuestionPublic.model_validate(q) for q in questions],
    )


@router.post(
    "/quizzes/{quiz_id}/attempts/{attempt_id}/submit",
    response_model=QuizAttemptResult,
)
async def submit_attempt(
    quiz_id: int,
    attempt_id: int,
    body: QuizSubmission,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Submit all answers for an attempt; grade + score + per-question review.

    MCQs are graded locally; short answers are graded by the caller's default AI
    provider (needs a key — 403 without one). Grading is not overridable
    per-request: it is a rubric check, not authored content, so it follows the
    profile default rather than adding a knob to every submission body.
    Idempotency: re-submitting a finished attempt returns its stored results
    without re-grading.
    """
    quiz = await _load_owned(session, Quiz, quiz_id, user)
    attempt = await _load_attempt(session, attempt_id, quiz.id, user)

    if attempt.finished_at is not None:
        # Already submitted — return the stored results.
        return await _build_attempt_result(session, quiz, attempt)

    questions = await _quiz_questions(session, quiz.id)
    answers_by_qid = {a.question_id: a.answer for a in body.answers}

    # Short answers need the LLM; only construct a client if required.
    needs_llm = any(
        q.type == QuestionType.SHORT_ANSWER for q in questions
    ) and any(
        (answers_by_qid.get(q.id) or "").strip()
        for q in questions
        if q.type == QuestionType.SHORT_ANSWER
    )
    client: BaseLLMClient | None = None
    if needs_llm:
        client = require_user_ai_client(user)

    correct_count = 0
    for q in questions:
        given = answers_by_qid.get(q.id)
        if q.type == QuestionType.MCQ:
            result = grading.grade_mcq(given, q.correct_answer)
            feedback = q.explanation
        else:
            if client is not None:
                result = await grading.grade_short_answer(
                    client,
                    question=q.question,
                    reference_answer=q.correct_answer,
                    student_answer=given,
                )
            else:
                # No answer given (or no LLM needed) -> incorrect, no call.
                result = GradeResult(
                    is_correct=False, feedback="No answer provided."
                )
            feedback = result.feedback
        if result.is_correct:
            correct_count += 1
        session.add(
            QuizAnswer(
                attempt_id=attempt.id,
                question_id=q.id,
                given_answer=given,
                is_correct=result.is_correct,
                feedback=feedback,
            )
        )

    total = len(questions)
    attempt.score = (correct_count / total) if total else 0.0
    attempt.finished_at = _now()
    await session.commit()

    return await _build_attempt_result(session, quiz, attempt)


@router.get(
    "/quizzes/{quiz_id}/attempts/{attempt_id}",
    response_model=QuizAttemptResult,
)
async def get_attempt(
    quiz_id: int,
    attempt_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get the results (with answer key) of one of the caller's attempts."""
    quiz = await _load_owned(session, Quiz, quiz_id, user)
    attempt = await _load_attempt(session, attempt_id, quiz.id, user)
    return await _build_attempt_result(session, quiz, attempt)


@router.delete("/quizzes/{quiz_id}", status_code=204)
async def delete_quiz(
    quiz_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a quiz and all its questions/attempts/answers (owner-only, 204)."""
    quiz = await _load_owned(session, Quiz, quiz_id, user)
    await session.delete(quiz)
    await session.commit()
    return Response(status_code=204)


# =========================================================================== #
# C. FLASHCARD DECKS
# =========================================================================== #
@router.post("/decks", response_model=DeckSummary, status_code=201)
@limiter.limit(STUDY_GENERATION_RATE_LIMIT)
async def create_deck(
    request: Request,
    body: DeckCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Create a flashcard deck and kick off background generation.

    Requires subject access + a usable AI key (403 without one; 422 for a
    ``provider`` the caller has no key for).
    ``request`` is required by slowapi to key the per-IP generation limit.
    """
    await _validate_scope(session, body, user)
    resolved = require_user_ai_credentials(user, body.provider)

    name = (body.name or "").strip() or "Flashcards"
    deck = FlashcardDeck(
        user_id=user.id,
        subject_id=body.subject_id,
        document_id=body.document_id,
        folder_id=body.folder_id,
        name=name,
        status=StudyStatus.PENDING,
    )
    session.add(deck)
    await session.commit()
    await session.refresh(deck)

    runner.start_deck_generation(
        deck.id,
        api_key=resolved.api_key,
        provider=resolved.provider.value,
        max_cards=body.max_cards,
    )
    return await _deck_summary(session, deck)


@router.get("/decks", response_model=DeckListResponse)
async def list_decks(
    user: CurrentUser,
    subject_id: int = Query(...),
    session: AsyncSession = Depends(get_session),
):
    """List the caller's own decks for an accessible subject (with due counts)."""
    await require_subject_access(session, subject_id=subject_id, user=user)
    return DeckListResponse(decks=await _decks_for(session, subject_id, user.id))


@router.get("/decks/{deck_id}", response_model=DeckDetail)
async def get_deck(
    deck_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Get a deck with all its cards (SRS state + source page)."""
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    cards = await _deck_cards(session, deck.id)
    summary = await _deck_summary(session, deck)
    filenames = await _filenames_for(session, (c.source_document_id for c in cards))
    return DeckDetail(
        **summary.model_dump(),
        cards=[await _card_public(session, c, filenames) for c in cards],
    )


@router.get("/decks/{deck_id}/review", response_model=ReviewNextResponse)
async def review_next(
    deck_id: int,
    user: CurrentUser,
    limit: int = Query(_DEFAULT_REVIEW_BATCH, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    """Return the next batch of due cards (``due_at <= now``), oldest-due first.

    Cards with a null ``due_at`` (brand new) are treated as due now.
    """
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    now = _now()
    due_rows = (
        await session.execute(
            select(Flashcard)
            .where(
                Flashcard.deck_id == deck.id,
                (Flashcard.due_at.is_(None)) | (Flashcard.due_at <= now),
            )
            .order_by(Flashcard.due_at.is_(None).desc(), Flashcard.due_at.asc())
            .limit(limit)
        )
    ).scalars().all()

    due_count = await _due_count(session, deck.id, now)
    filenames = await _filenames_for(
        session, (c.source_document_id for c in due_rows)
    )
    cards = [await _card_public(session, c, filenames) for c in due_rows]
    return ReviewNextResponse(
        deck_id=deck.id, due_count=due_count, cards=cards
    )


@router.post(
    "/decks/{deck_id}/cards/{card_id}/review",
    response_model=FlashcardPublic,
)
async def submit_review(
    deck_id: int,
    card_id: int,
    body: ReviewGrade,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Apply an SM-2 grade to a card and reschedule it.

    Grade is one of 0 (Again) / 3 (Hard) / 4 (Good) / 5 (Easy). Updates the
    card's ease factor, repetitions, interval, ``due_at`` and
    ``last_reviewed_at``, and returns the updated card.
    """
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    card = await _load_card(session, card_id, deck.id)

    if body.grade not in VALID_GRADES:  # pragma: no cover - schema guards this
        raise HTTPException(status_code=422, detail="Invalid grade")

    state = SrsState(
        ease_factor=card.ease_factor,
        interval_days=card.interval_days,
        repetitions=card.repetitions,
    )
    now = _now()
    new_state = srs_review(state, body.grade)
    card.ease_factor = new_state.ease_factor
    card.interval_days = new_state.interval_days
    card.repetitions = new_state.repetitions
    card.due_at = next_due(new_state.interval_days, now=now)
    card.last_reviewed_at = now
    await session.commit()
    await session.refresh(card)
    return await _card_public(session, card)


@router.post("/decks/{deck_id}/cards", response_model=FlashcardPublic, status_code=201)
async def add_card(
    deck_id: int,
    body: CardCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Manually add a card to one of the caller's decks (due immediately)."""
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    card = Flashcard(
        deck_id=deck.id,
        front=body.front.strip(),
        back=body.back.strip(),
        source_document_id=body.source_document_id,
        source_page=body.source_page,
        due_at=_now(),
    )
    session.add(card)
    await session.commit()
    await session.refresh(card)
    return await _card_public(session, card)


@router.patch("/decks/{deck_id}/cards/{card_id}", response_model=FlashcardPublic)
async def edit_card(
    deck_id: int,
    card_id: int,
    body: CardUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Edit a card's front/back text (owner-only)."""
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    card = await _load_card(session, card_id, deck.id)
    fields = body.model_dump(exclude_unset=True)
    if "front" in fields and fields["front"] is not None:
        card.front = fields["front"].strip()
    if "back" in fields and fields["back"] is not None:
        card.back = fields["back"].strip()
    await session.commit()
    await session.refresh(card)
    return await _card_public(session, card)


@router.delete("/decks/{deck_id}/cards/{card_id}", status_code=204)
async def delete_card(
    deck_id: int,
    card_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a single card from one of the caller's decks (204)."""
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    card = await _load_card(session, card_id, deck.id)
    await session.delete(card)
    await session.commit()
    return Response(status_code=204)


@router.delete("/decks/{deck_id}", status_code=204)
async def delete_deck(
    deck_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    """Delete a deck and all its cards (owner-only, 204)."""
    deck = await _load_owned(session, FlashcardDeck, deck_id, user)
    await session.delete(deck)
    await session.commit()
    return Response(status_code=204)


# =========================================================================== #
# Internal helpers
# =========================================================================== #
async def _load_owned(session: AsyncSession, model, obj_id: int, user):
    """Load a ``model`` row by id that is owned by ``user``, or raise 404.

    Owner-scoped 404 (not 403) keeps other users' artifacts unenumerable in
    shared subjects.
    """
    obj = (
        await session.execute(
            select(model).where(model.id == obj_id, model.user_id == user.id)
        )
    ).scalar_one_or_none()
    if obj is None:
        raise HTTPException(status_code=404, detail="Not found")
    return obj


async def _load_attempt(
    session: AsyncSession, attempt_id: int, quiz_id: int, user
) -> QuizAttempt:
    attempt = (
        await session.execute(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.quiz_id == quiz_id,
                QuizAttempt.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    return attempt


async def _load_card(
    session: AsyncSession, card_id: int, deck_id: int
) -> Flashcard:
    card = (
        await session.execute(
            select(Flashcard).where(
                Flashcard.id == card_id, Flashcard.deck_id == deck_id
            )
        )
    ).scalar_one_or_none()
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    return card


async def _quiz_questions(
    session: AsyncSession, quiz_id: int
) -> list[QuizQuestion]:
    return list(
        (
            await session.execute(
                select(QuizQuestion)
                .where(QuizQuestion.quiz_id == quiz_id)
                .order_by(QuizQuestion.position)
            )
        ).scalars().all()
    )


async def _deck_cards(session: AsyncSession, deck_id: int) -> list[Flashcard]:
    return list(
        (
            await session.execute(
                select(Flashcard)
                .where(Flashcard.deck_id == deck_id)
                .order_by(Flashcard.id)
            )
        ).scalars().all()
    )


async def _quiz_summary(session: AsyncSession, quiz: Quiz) -> QuizSummary:
    count = (
        await session.execute(
            select(func.count(QuizQuestion.id)).where(
                QuizQuestion.quiz_id == quiz.id
            )
        )
    ).scalar_one()
    return QuizSummary(
        id=quiz.id,
        subject_id=quiz.subject_id,
        document_id=quiz.document_id,
        folder_id=quiz.folder_id,
        title=quiz.title,
        status=quiz.status,
        error_message=quiz.error_message,
        question_count=count,
        created_at=quiz.created_at,
        completed_at=quiz.completed_at,
    )


async def _deck_summary(session: AsyncSession, deck: FlashcardDeck) -> DeckSummary:
    card_count = (
        await session.execute(
            select(func.count(Flashcard.id)).where(
                Flashcard.deck_id == deck.id
            )
        )
    ).scalar_one()
    due_count = await _due_count(session, deck.id, _now())
    return DeckSummary(
        id=deck.id,
        subject_id=deck.subject_id,
        document_id=deck.document_id,
        folder_id=deck.folder_id,
        name=deck.name,
        status=deck.status,
        error_message=deck.error_message,
        card_count=card_count,
        due_count=due_count,
        created_at=deck.created_at,
        completed_at=deck.completed_at,
    )


async def _due_count(session: AsyncSession, deck_id: int, now: datetime) -> int:
    return (
        await session.execute(
            select(func.count(Flashcard.id)).where(
                Flashcard.deck_id == deck_id,
                (Flashcard.due_at.is_(None)) | (Flashcard.due_at <= now),
            )
        )
    ).scalar_one()


async def _card_public(
    session: AsyncSession,
    card: Flashcard,
    filenames: dict[int, str] | None = None,
) -> FlashcardPublic:
    """Render one card. Pass ``filenames`` when rendering many.

    ``filenames`` is a pre-fetched ``{document_id: filename}`` map (see
    ``_filenames_for``); it turns what was one SELECT *per card* into one SELECT
    per response. ``None`` means "look it up yourself", which keeps the
    single-card callers (add/edit/review) exactly as they were. A card whose
    source document was deleted is simply absent from the map and correctly
    yields ``None`` — same as the per-card lookup returning no row.
    """
    if filenames is None:
        filename = await _document_filename(session, card.source_document_id)
    elif card.source_document_id is None:
        filename = None
    else:
        filename = filenames.get(card.source_document_id)
    return FlashcardPublic(
        id=card.id,
        front=card.front,
        back=card.back,
        source_document_id=card.source_document_id,
        source_page=card.source_page,
        source_filename=filename,
        ease_factor=card.ease_factor,
        interval_days=card.interval_days,
        repetitions=card.repetitions,
        due_at=card.due_at,
        last_reviewed_at=card.last_reviewed_at,
    )


async def _document_filename(
    session: AsyncSession, document_id: int | None
) -> str | None:
    if document_id is None:
        return None
    return (
        await session.execute(
            select(Document.filename).where(Document.id == document_id)
        )
    ).scalar_one_or_none()


async def _filenames_for(
    session: AsyncSession, document_ids: Iterable[int | None]
) -> dict[int, str]:
    """Resolve many ``source_document_id`` values to filenames in one SELECT.

    Nulls and duplicates are collapsed first. Ids whose document row no longer
    exists are simply missing from the result, so callers get ``None`` for them
    (``source_document_id`` is ``ON DELETE SET NULL``, but a card read in the
    same transaction as a delete can still carry a dangling id).
    """
    ids = {doc_id for doc_id in document_ids if doc_id is not None}
    if not ids:
        return {}
    rows = await session.execute(
        select(Document.id, Document.filename).where(Document.id.in_(ids))
    )
    return {row.id: row.filename for row in rows}


# --------------------------------------------------------------------------- #
# List builders — one query per list, shared by the individual endpoints and
# by ``GET /overview``. Every one of these used to run a COUNT per row.
# --------------------------------------------------------------------------- #
async def _guides_for(
    session: AsyncSession, subject_id: int, user_id: int
) -> list[StudyGuideSummary]:
    """The caller's guides for one subject, newest first (1 query).

    Selects the summary columns explicitly instead of the ``StudyGuide``
    entity. ``content_md`` holds the entire generated markdown body and
    ``StudyGuideSummary`` has no field for it, so loading the entity ships and
    asyncpg-decodes every byte only for Pydantic to discard it.

    Explicit columns rather than ``defer(StudyGuide.content_md)`` on purpose: a
    deferred attribute on an identity-mapped entity makes a later ``content_md``
    read *in the same session* an implicit lazy load, which raises under
    asyncio. Projecting to columns never puts a ``StudyGuide`` in the identity
    map at all, so ``get_guide`` and the generation runner are untouched.
    """
    rows = (
        await session.execute(
            select(
                StudyGuide.id,
                StudyGuide.subject_id,
                StudyGuide.document_id,
                StudyGuide.folder_id,
                StudyGuide.title,
                StudyGuide.status,
                StudyGuide.error_message,
                StudyGuide.created_at,
                StudyGuide.completed_at,
            )
            .where(
                StudyGuide.subject_id == subject_id,
                StudyGuide.user_id == user_id,
            )
            .order_by(StudyGuide.created_at.desc())
        )
    ).all()
    return [
        StudyGuideSummary(
            id=r.id,
            subject_id=r.subject_id,
            document_id=r.document_id,
            folder_id=r.folder_id,
            title=r.title,
            status=r.status,
            error_message=r.error_message,
            created_at=r.created_at,
            completed_at=r.completed_at,
        )
        for r in rows
    ]


async def _quizzes_for(
    session: AsyncSession, subject_id: int, user_id: int
) -> list[QuizSummary]:
    """The caller's quizzes for one subject, newest first (2 queries).

    The question counts come from a single grouped aggregate rather than one
    ``COUNT`` per quiz (which made this ``1 + Q`` sequential round trips).
    """
    rows = (
        await session.execute(
            select(Quiz)
            .where(Quiz.subject_id == subject_id, Quiz.user_id == user_id)
            .order_by(Quiz.created_at.desc())
        )
    ).scalars().all()
    counts = await _question_counts(session, [q.id for q in rows])
    return [
        QuizSummary(
            id=q.id,
            subject_id=q.subject_id,
            document_id=q.document_id,
            folder_id=q.folder_id,
            title=q.title,
            status=q.status,
            error_message=q.error_message,
            question_count=counts.get(q.id, 0),
            created_at=q.created_at,
            completed_at=q.completed_at,
        )
        for q in rows
    ]


async def _decks_for(
    session: AsyncSession, subject_id: int, user_id: int
) -> list[DeckSummary]:
    """The caller's decks for one subject, newest first (2 queries).

    Card and due counts come from one grouped aggregate over all decks; this
    used to be *two* ``COUNT`` queries per deck (24 sequential round trips for
    ten decks), which is the bulk of why the Learn tab felt slow.
    """
    rows = (
        await session.execute(
            select(FlashcardDeck)
            .where(
                FlashcardDeck.subject_id == subject_id,
                FlashcardDeck.user_id == user_id,
            )
            .order_by(FlashcardDeck.created_at.desc())
        )
    ).scalars().all()
    stats = await _deck_card_stats(session, [d.id for d in rows], _now())
    return [
        DeckSummary(
            id=d.id,
            subject_id=d.subject_id,
            document_id=d.document_id,
            folder_id=d.folder_id,
            name=d.name,
            status=d.status,
            error_message=d.error_message,
            card_count=stats.get(d.id, (0, 0))[0],
            due_count=stats.get(d.id, (0, 0))[1],
            created_at=d.created_at,
            completed_at=d.completed_at,
        )
        for d in rows
    ]


async def _question_counts(
    session: AsyncSession, quiz_ids: list[int]
) -> dict[int, int]:
    """``{quiz_id: question_count}`` for many quizzes in one grouped query."""
    if not quiz_ids:
        return {}
    rows = await session.execute(
        select(QuizQuestion.quiz_id, func.count(QuizQuestion.id))
        .where(QuizQuestion.quiz_id.in_(quiz_ids))
        .group_by(QuizQuestion.quiz_id)
    )
    return {quiz_id: count for quiz_id, count in rows}


async def _deck_card_stats(
    session: AsyncSession, deck_ids: list[int], now: datetime
) -> dict[int, tuple[int, int]]:
    """``{deck_id: (card_count, due_count)}`` for many decks in one query.

    ``due_count`` uses a ``FILTER`` aggregate so both counts come from a single
    pass. The due predicate is deliberately identical to ``_due_count``: a card
    with a NULL ``due_at`` is brand new and therefore **due now**.

    Decks with no cards produce no group row, so callers must read this with a
    ``(0, 0)`` default — an empty deck still has to appear in the list.
    """
    if not deck_ids:
        return {}
    rows = await session.execute(
        select(
            Flashcard.deck_id,
            func.count(Flashcard.id).label("card_count"),
            func.count(Flashcard.id)
            .filter((Flashcard.due_at.is_(None)) | (Flashcard.due_at <= now))
            .label("due_count"),
        )
        .where(Flashcard.deck_id.in_(deck_ids))
        .group_by(Flashcard.deck_id)
    )
    return {r.deck_id: (r.card_count, r.due_count) for r in rows}


async def _build_attempt_result(
    session: AsyncSession, quiz: Quiz, attempt: QuizAttempt
) -> QuizAttemptResult:
    """Assemble the per-question review (with answer key) for a finished attempt."""
    questions = await _quiz_questions(session, quiz.id)
    answers = (
        await session.execute(
            select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id)
        )
    ).scalars().all()
    answers_by_qid = {a.question_id: a for a in answers}
    # One SELECT for every question's source filename, not one per question.
    filenames = await _filenames_for(
        session, (q.source_document_id for q in questions)
    )

    results: list[QuizAnswerResult] = []
    correct_count = 0
    for q in questions:
        ans = answers_by_qid.get(q.id)
        is_correct = bool(ans.is_correct) if ans else False
        if is_correct:
            correct_count += 1
        filename = (
            filenames.get(q.source_document_id)
            if q.source_document_id is not None
            else None
        )
        results.append(
            QuizAnswerResult(
                question_id=q.id,
                position=q.position,
                type=q.type,
                question=q.question,
                options=q.options,
                given_answer=ans.given_answer if ans else None,
                correct_answer=q.correct_answer,
                is_correct=is_correct,
                explanation=q.explanation,
                feedback=ans.feedback if ans else None,
                source_document_id=q.source_document_id,
                source_page=q.source_page,
                source_filename=filename,
            )
        )

    total = len(questions)
    score = attempt.score if attempt.score is not None else (
        correct_count / total if total else 0.0
    )
    return QuizAttemptResult(
        attempt_id=attempt.id,
        quiz_id=quiz.id,
        score=score,
        correct_count=correct_count,
        total=total,
        started_at=attempt.started_at,
        finished_at=attempt.finished_at,
        results=results,
    )
