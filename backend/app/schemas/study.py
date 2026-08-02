"""Pydantic schemas for the study-tools API (guides, quizzes, flashcards).

Shared conventions:
- Every "create" request carries a **scope**: ``subject_id`` (required) plus an
  optional ``document_id`` **or** ``folder_id`` (a validator rejects setting
  both — pick one, or neither for the whole subject).
- List/detail responses expose generation ``status`` so the UI can poll while
  an artifact is ``pending``/``generating``.
- Quiz "get" responses deliberately omit ``correct_answer``/``explanation`` so a
  quiz can't be spoiled before an attempt; results (post-submit) include them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.models.study import QuestionType
from app.schemas.user import AIProviderName

# --------------------------------------------------------------------------- #
# Shared scope
# --------------------------------------------------------------------------- #
class ScopeRequest(BaseModel):
    """The subject/folder/document a study artifact is generated from.

    At most one of ``document_id`` / ``folder_id`` may be set (both null = whole
    subject). Setting both is a 422.
    """

    subject_id: int
    document_id: Optional[int] = None
    folder_id: Optional[int] = None

    @model_validator(mode="after")
    def _exactly_one_narrow_scope(self) -> "ScopeRequest":
        if self.document_id is not None and self.folder_id is not None:
            raise ValueError(
                "Provide at most one of document_id or folder_id (or neither "
                "for the whole subject)."
            )
        return self


class ScopeInfo(BaseModel):
    """Scope echoed back on responses."""

    subject_id: int
    document_id: Optional[int] = None
    folder_id: Optional[int] = None


class ProviderChoice(BaseModel):
    """Optional per-request AI provider override, mixed into every create body.

    ``None`` (the default, and what every pre-picker client sends) means "use my
    default provider". Naming a provider the caller holds no key for is a
    **422** — generation is queued in the background, so a silent fallback would
    produce an artifact from a model the user did not choose and never told them.

    Kept as a mixin rather than folded into ``ScopeRequest`` because it is not
    part of *what* is generated from — ``_validate_scope`` should stay about
    subject/folder/document only.
    """

    provider: Optional[AIProviderName] = None


# --------------------------------------------------------------------------- #
# A. Study guides
# --------------------------------------------------------------------------- #
class StudyGuideCreate(ScopeRequest, ProviderChoice):
    """Create + generate a study guide. ``title`` optional (auto-derived)."""

    title: Optional[str] = Field(default=None, max_length=512)


class StudyGuideSummary(BaseModel):
    """List-row view of a guide (no body)."""

    id: int
    subject_id: int
    document_id: Optional[int] = None
    folder_id: Optional[int] = None
    title: str
    status: str
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class StudyGuideDetail(StudyGuideSummary):
    """Full guide including the rendered markdown body."""

    content_md: Optional[str] = None


class StudyGuideListResponse(BaseModel):
    guides: list[StudyGuideSummary]


# --------------------------------------------------------------------------- #
# B. Quizzes
# --------------------------------------------------------------------------- #
QuestionMix = Literal["mcq", "short_answer", "mixed"]


class QuizCreate(ScopeRequest, ProviderChoice):
    """Create + generate a quiz."""

    title: Optional[str] = Field(default=None, max_length=512)
    num_questions: int = Field(default=10, ge=5, le=20)
    question_mix: QuestionMix = "mixed"


class QuizSummary(BaseModel):
    id: int
    subject_id: int
    document_id: Optional[int] = None
    folder_id: Optional[int] = None
    title: str
    status: str
    error_message: Optional[str] = None
    question_count: int = 0
    created_at: datetime
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class QuizListResponse(BaseModel):
    quizzes: list[QuizSummary]


class QuizQuestionPublic(BaseModel):
    """A question as shown *while taking* — no answer/explanation leaked."""

    id: int
    position: int
    type: str
    question: str
    options: Optional[list[str]] = None
    source_document_id: Optional[int] = None
    source_page: Optional[int] = None

    model_config = {"from_attributes": True}


class QuizDetail(QuizSummary):
    """A quiz plus its questions (spoiler-free)."""

    questions: list[QuizQuestionPublic] = []


class QuizAttemptStartResponse(BaseModel):
    """Returned when an attempt is started: the attempt id + the questions."""

    attempt_id: int
    quiz_id: int
    started_at: datetime
    questions: list[QuizQuestionPublic] = []


class AnswerSubmission(BaseModel):
    question_id: int
    answer: str = ""


class QuizSubmission(BaseModel):
    answers: list[AnswerSubmission]


class QuizAnswerResult(BaseModel):
    """Per-question review shown after submission (includes the answer key)."""

    question_id: int
    position: int
    type: str
    question: str
    options: Optional[list[str]] = None
    given_answer: Optional[str] = None
    correct_answer: str
    is_correct: bool
    explanation: Optional[str] = None
    feedback: Optional[str] = None
    source_document_id: Optional[int] = None
    source_page: Optional[int] = None
    source_filename: Optional[str] = None


class QuizAttemptResult(BaseModel):
    attempt_id: int
    quiz_id: int
    score: float
    correct_count: int
    total: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    results: list[QuizAnswerResult] = []


# --------------------------------------------------------------------------- #
# C. Flashcards + SRS
# --------------------------------------------------------------------------- #
class DeckCreate(ScopeRequest, ProviderChoice):
    """Create + generate a flashcard deck."""

    name: Optional[str] = Field(default=None, max_length=512)
    max_cards: int = Field(default=30, ge=5, le=50)


class DeckSummary(BaseModel):
    id: int
    subject_id: int
    document_id: Optional[int] = None
    folder_id: Optional[int] = None
    name: str
    status: str
    error_message: Optional[str] = None
    card_count: int = 0
    due_count: int = 0
    created_at: datetime
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DeckListResponse(BaseModel):
    decks: list[DeckSummary]


class FlashcardPublic(BaseModel):
    id: int
    front: str
    back: str
    source_document_id: Optional[int] = None
    source_page: Optional[int] = None
    source_filename: Optional[str] = None
    ease_factor: float
    interval_days: int
    repetitions: int
    due_at: Optional[datetime] = None
    last_reviewed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DeckDetail(DeckSummary):
    cards: list[FlashcardPublic] = []


class ReviewNextResponse(BaseModel):
    """A batch of due cards to review, plus how many remain due."""

    deck_id: int
    due_count: int
    cards: list[FlashcardPublic] = []


class ReviewGrade(BaseModel):
    """Submit an SM-2 grade for one card (0=Again, 3=Hard, 4=Good, 5=Easy)."""

    grade: Literal[0, 3, 4, 5]


# --------------------------------------------------------------------------- #
# D. Combined overview
# --------------------------------------------------------------------------- #
class StudyOverviewResponse(BaseModel):
    """All three study lists for one subject, fetched in a single request.

    Purely an aggregation of ``StudyGuideListResponse`` / ``QuizListResponse`` /
    ``DeckListResponse`` — the element schemas are byte-identical, so a client
    can render the same components from either shape. It exists because the
    Learn tab otherwise fires three parallel requests that each re-run
    ``get_current_user`` + ``require_subject_access``, paying the same
    auth/access round trips three times and then racing on which finishes last.
    """

    guides: list[StudyGuideSummary] = []
    quizzes: list[QuizSummary] = []
    decks: list[DeckSummary] = []


class CardCreate(BaseModel):
    """Manually add a card to a deck."""

    front: str = Field(min_length=1, max_length=2000)
    back: str = Field(min_length=1, max_length=4000)
    source_document_id: Optional[int] = None
    source_page: Optional[int] = None


class CardUpdate(BaseModel):
    """Edit a card's text (front/back). Send only what changes."""

    front: Optional[str] = Field(default=None, min_length=1, max_length=2000)
    back: Optional[str] = Field(default=None, min_length=1, max_length=4000)


# --------------------------------------------------------------------------- #
# LLM structured-output schemas (parsed from Gemini)
# --------------------------------------------------------------------------- #
class LLMQuizQuestion(BaseModel):
    """One question as returned by Gemini (validated defensively)."""

    type: Literal["mcq", "short_answer"] = QuestionType.MCQ
    question: str
    options: Optional[list[str]] = None
    correct_answer: str
    explanation: Optional[str] = None
    source_page: Optional[int] = None


class LLMQuizResponse(BaseModel):
    questions: list[LLMQuizQuestion] = []


class LLMFlashcard(BaseModel):
    front: str
    back: str
    source_page: Optional[int] = None


class LLMFlashcardResponse(BaseModel):
    cards: list[LLMFlashcard] = []


class LLMShortAnswerGrade(BaseModel):
    """Gemini's grade of a free-text short answer against the rubric."""

    verdict: Literal["correct", "partial", "incorrect"] = "incorrect"
    feedback: str = ""
