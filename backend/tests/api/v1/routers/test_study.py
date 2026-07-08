"""Integration tests for the study-tools router (``/api/v1/study``).

Runs against the real pgvector test DB. **All** Gemini access is mocked at the
``GeminiClient`` boundary (``generate`` / ``generate_structured``), so no network
calls happen.

Background generation is made deterministic without changing production code:
the ``inline_generation`` fixture binds the real runner's session factory to the
*test* engine (so generation opens its own session on the same DB), and
``_drain_generation`` — awaited by tests right after a create — joins the real
background task(s) so the artifact is fully generated/committed before the test
inspects it.

Focus:
- Ownership/IDOR: user B cannot see/delete user A's guide/quiz/deck (→ 404).
- No-key user → 403 with a clear detail on every create endpoint.
- Generation happy paths (mocked LLM) for all three artifact types, incl.
  malformed-question dropping.
- Quiz attempt flow scores MCQs correctly; short answers graded via Gemini.
- Flashcard SM-2 review updates state + due counts.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import status
from httpx import AsyncClient

from app.models.document import Document, IngestionStatus
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.schemas.study import (
    LLMFlashcard,
    LLMFlashcardResponse,
    LLMQuizQuestion,
    LLMQuizResponse,
    LLMShortAnswerGrade,
)
from app.services.agents.llm_client import GeminiClient, GeminiResponse
from app.services.study import runner

pytestmark = pytest.mark.asyncio


# --------------------------------------------------------------------------- #
# Auth / data helpers
# --------------------------------------------------------------------------- #
async def _register(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _set_key(client: AsyncClient, token: str) -> None:
    resp = await client.put(
        "/api/v1/users/me/gemini-key",
        json={"api_key": "sk-fake-key-for-tests"},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_200_OK, resp.text


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _make_subject(db_session, *, owner_id, slug, is_global=False) -> Subject:
    subject = Subject(
        name="Subject", slug=slug, owner_id=owner_id, is_global=is_global
    )
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    return subject


async def _make_completed_document(
    db_session, *, subject_id, owner_id, pages=3, chunks_per_page=2
) -> Document:
    """A completed document with a few chunks so scope resolution finds content."""
    doc = Document(
        subject_id=subject_id,
        filename="notes.pdf",
        file_path="/nonexistent/notes.pdf",
        total_pages=pages,
        owner_id=owner_id,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)

    for page in range(pages):
        for idx in range(chunks_per_page):
            db_session.add(
                DocumentChunk(
                    document_id=doc.id,
                    page_number=page,
                    chunk_index=idx,
                    content=f"Concept on page {page + 1} chunk {idx}.",
                    chunk_type="text",
                    keywords=[],
                )
            )
    await db_session.commit()
    return doc


# --------------------------------------------------------------------------- #
# Generation determinism + Gemini mocks
# --------------------------------------------------------------------------- #
@pytest.fixture()
def inline_generation(db_engine):
    """Bind the real background runner to the test DB and clean up its tasks.

    Keeps the REAL ``runner.start_*`` code path but points its session factory at
    the *test* engine — so background generation opens its own session on the
    same DB rather than the app's production engine. Tests call
    ``_drain_generation`` after a create to join the spawned task(s).
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    factory = async_sessionmaker(
        db_engine, expire_on_commit=False, class_=AsyncSession
    )
    runner.set_session_factory(factory)
    try:
        yield
    finally:
        runner.set_session_factory(None)
        runner._BACKGROUND_TASKS.clear()


async def _drain_generation() -> None:
    """Await all in-flight background generation tasks (deterministic tests)."""
    while runner._BACKGROUND_TASKS:
        pending = list(runner._BACKGROUND_TASKS)
        await asyncio.gather(*pending, return_exceptions=True)


@pytest.fixture()
def mock_gemini_quiz(monkeypatch):
    """Mock ``generate_structured`` to return five valid MCQ questions."""

    async def _fake_structured(self, prompt, schema, **kwargs):
        assert schema is LLMQuizResponse
        return LLMQuizResponse(
            questions=[
                LLMQuizQuestion(
                    type="mcq",
                    question=f"Q{i}",
                    options=["a", "b", "c", "d"],
                    correct_answer="a",
                    explanation="because a",
                    source_page=1,
                )
                for i in range(5)
            ]
        )

    monkeypatch.setattr(GeminiClient, "generate_structured", _fake_structured)


@pytest.fixture()
def mock_gemini_deck(monkeypatch):
    async def _fake_structured(self, prompt, schema, **kwargs):
        assert schema is LLMFlashcardResponse
        return LLMFlashcardResponse(
            cards=[
                LLMFlashcard(front=f"Front {i}", back=f"Back {i}", source_page=1)
                for i in range(5)
            ]
        )

    monkeypatch.setattr(GeminiClient, "generate_structured", _fake_structured)


@pytest.fixture()
def mock_gemini_guide(monkeypatch):
    async def _fake_generate(self, prompt, **kwargs):
        return GeminiResponse(text="# Guide\n\nKey concept (p. 1).")

    monkeypatch.setattr(GeminiClient, "generate", _fake_generate)


# =========================================================================== #
# Auth + no-key gating
# =========================================================================== #
async def test_all_creates_require_auth(async_client):
    for path, body in [
        ("/api/v1/study/guides", {"subject_id": 1}),
        ("/api/v1/study/quizzes", {"subject_id": 1}),
        ("/api/v1/study/decks", {"subject_id": 1}),
    ]:
        resp = await async_client.post(path, json=body)
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED, path


async def test_create_guide_without_key_is_403(async_client, db_session):
    token = await _register(async_client, "nokey-guide@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="nk-g")
    resp = await async_client.post(
        "/api/v1/study/guides",
        json={"subject_id": subject.id},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN
    assert "Gemini" in resp.json()["detail"]


async def test_create_quiz_without_key_is_403(async_client, db_session):
    token = await _register(async_client, "nokey-quiz@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="nk-q")
    resp = await async_client.post(
        "/api/v1/study/quizzes",
        json={"subject_id": subject.id, "num_questions": 5},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_create_deck_without_key_is_403(async_client, db_session):
    token = await _register(async_client, "nokey-deck@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="nk-d")
    resp = await async_client.post(
        "/api/v1/study/decks",
        json={"subject_id": subject.id},
        headers=_auth(token),
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


# =========================================================================== #
# Scope validation
# =========================================================================== #
async def test_create_rejects_both_document_and_folder(async_client, db_session):
    token = await _register(async_client, "bothscope@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="both")
    resp = await async_client.post(
        "/api/v1/study/guides",
        json={"subject_id": subject.id, "document_id": 1, "folder_id": 1},
        headers=_auth(token),
    )
    assert resp.status_code == 422  # schema validator


async def test_quiz_generation_fails_gracefully_with_no_content(
    async_client, db_session, inline_generation, mock_gemini_quiz
):
    """A subject with no completed documents -> quiz marked failed, not 500."""
    token = await _register(async_client, "empty-quiz@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="empty-q")
    resp = await async_client.post(
        "/api/v1/study/quizzes",
        json={"subject_id": subject.id, "num_questions": 5},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    quiz_id = resp.json()["id"]
    await _drain_generation()
    got = await async_client.get(
        f"/api/v1/study/quizzes/{quiz_id}", headers=_auth(token)
    )
    assert got.json()["status"] == "failed"
    assert "scope" in (got.json()["error_message"] or "").lower()


# =========================================================================== #
# Study guides
# =========================================================================== #
async def test_guide_generation_and_fetch(
    async_client, db_session, inline_generation, mock_gemini_guide
):
    token = await _register(async_client, "guide@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="g-ok")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/study/guides",
        json={"subject_id": subject.id, "title": "My Guide"},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    guide_id = resp.json()["id"]
    await _drain_generation()

    got = await async_client.get(
        f"/api/v1/study/guides/{guide_id}", headers=_auth(token)
    )
    assert got.status_code == 200
    body = got.json()
    assert body["status"] == "completed"
    assert "Key concept" in body["content_md"]

    # Listing returns it.
    listed = await async_client.get(
        f"/api/v1/study/guides?subject_id={subject.id}", headers=_auth(token)
    )
    assert any(g["id"] == guide_id for g in listed.json()["guides"])


async def test_user_b_cannot_see_or_delete_user_a_guide(
    async_client, db_session, inline_generation, mock_gemini_guide
):
    token_a = await _register(async_client, "a-guide@example.com")
    token_b = await _register(async_client, "b-guide@example.com")
    await _set_key(async_client, token_a)
    # Global subject so B *can* access the subject — but still not A's guide.
    subject = await _make_subject(
        db_session, owner_id=1, slug="g-idor", is_global=True
    )
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/study/guides",
        json={"subject_id": subject.id},
        headers=_auth(token_a),
    )
    guide_id = resp.json()["id"]
    await _drain_generation()

    # B cannot read it.
    got = await async_client.get(
        f"/api/v1/study/guides/{guide_id}", headers=_auth(token_b)
    )
    assert got.status_code == 404

    # B cannot delete it.
    deleted = await async_client.delete(
        f"/api/v1/study/guides/{guide_id}", headers=_auth(token_b)
    )
    assert deleted.status_code == 404

    # B's list for the shared subject is empty.
    listed = await async_client.get(
        f"/api/v1/study/guides?subject_id={subject.id}", headers=_auth(token_b)
    )
    assert listed.json()["guides"] == []

    # A can delete it.
    a_del = await async_client.delete(
        f"/api/v1/study/guides/{guide_id}", headers=_auth(token_a)
    )
    assert a_del.status_code == 204


# =========================================================================== #
# Quizzes: generation + malformed dropping + attempt flow
# =========================================================================== #
async def test_quiz_generation_lists_and_hides_answers(
    async_client, db_session, inline_generation, mock_gemini_quiz
):
    token = await _register(async_client, "quizgen@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="q-ok")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/study/quizzes",
        json={"subject_id": subject.id, "num_questions": 5, "question_mix": "mcq"},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    quiz_id = resp.json()["id"]
    await _drain_generation()

    got = await async_client.get(
        f"/api/v1/study/quizzes/{quiz_id}", headers=_auth(token)
    )
    body = got.json()
    assert body["status"] == "completed"
    assert body["question_count"] == 5
    # Questions are present but the answer key is NOT leaked.
    assert len(body["questions"]) == 5
    for q in body["questions"]:
        assert "correct_answer" not in q
        assert "explanation" not in q
        assert q["options"] == ["a", "b", "c", "d"]


async def test_quiz_drops_malformed_questions(
    async_client, db_session, inline_generation, monkeypatch
):
    """Malformed items are dropped; only valid ones become questions."""

    async def _fake_structured(self, prompt, schema, **kwargs):
        return LLMQuizResponse(
            questions=[
                LLMQuizQuestion(  # valid
                    type="mcq",
                    question="Good1",
                    options=["a", "b", "c", "d"],
                    correct_answer="a",
                ),
                LLMQuizQuestion(  # invalid: correct not an option
                    type="mcq",
                    question="Bad1",
                    options=["a", "b"],
                    correct_answer="z",
                ),
                LLMQuizQuestion(  # invalid: empty question
                    type="mcq",
                    question="",
                    options=["a", "b"],
                    correct_answer="a",
                ),
                LLMQuizQuestion(  # invalid: only one option
                    type="mcq",
                    question="Bad2",
                    options=["only"],
                    correct_answer="only",
                ),
                LLMQuizQuestion(  # valid
                    type="mcq",
                    question="Good2",
                    options=["a", "b", "c", "d"],
                    correct_answer="b",
                ),
                LLMQuizQuestion(  # valid short answer
                    type="short_answer",
                    question="Define",
                    correct_answer="answer",
                ),
            ]
        )

    monkeypatch.setattr(GeminiClient, "generate_structured", _fake_structured)

    token = await _register(async_client, "malformed@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="q-malf")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/study/quizzes",
        json={"subject_id": subject.id, "num_questions": 10},
        headers=_auth(token),
    )
    quiz_id = resp.json()["id"]
    await _drain_generation()
    got = await async_client.get(
        f"/api/v1/study/quizzes/{quiz_id}", headers=_auth(token)
    )
    # 3 of 6 survived validation (2 valid MCQ + 1 valid short answer).
    assert got.json()["status"] == "completed"
    assert got.json()["question_count"] == 3


async def test_quiz_attempt_scores_mcqs(
    async_client, db_session, inline_generation, mock_gemini_quiz
):
    token = await _register(async_client, "attempt@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="q-att")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    quiz_id = (
        await async_client.post(
            "/api/v1/study/quizzes",
            json={"subject_id": subject.id, "num_questions": 5, "question_mix": "mcq"},
            headers=_auth(token),
        )
    ).json()["id"]
    await _drain_generation()

    start = await async_client.post(
        f"/api/v1/study/quizzes/{quiz_id}/attempts", headers=_auth(token)
    )
    assert start.status_code == 200, start.text
    attempt = start.json()
    attempt_id = attempt["attempt_id"]
    questions = attempt["questions"]
    assert len(questions) == 5

    # Answer the first 3 correctly ("a"), the last 2 wrong ("b").
    answers = [
        {"question_id": q["id"], "answer": "a" if i < 3 else "b"}
        for i, q in enumerate(questions)
    ]

    submit = await async_client.post(
        f"/api/v1/study/quizzes/{quiz_id}/attempts/{attempt_id}/submit",
        json={"answers": answers},
        headers=_auth(token),
    )
    assert submit.status_code == 200, submit.text
    result = submit.json()
    assert result["correct_count"] == 3
    assert result["total"] == 5
    assert result["score"] == pytest.approx(0.6)
    # Review now includes the answer key + explanations.
    assert len(result["results"]) == 5
    first = next(r for r in result["results"] if r["position"] == 0)
    assert first["correct_answer"] == "a"
    assert first["explanation"] == "because a"

    # Re-fetching the attempt returns the same stored result.
    refetch = await async_client.get(
        f"/api/v1/study/quizzes/{quiz_id}/attempts/{attempt_id}",
        headers=_auth(token),
    )
    assert refetch.json()["score"] == pytest.approx(0.6)


async def test_quiz_short_answer_graded_by_gemini(
    async_client, db_session, inline_generation, monkeypatch
):
    """Short answers are graded via the mocked Gemini rubric call."""

    async def _fake_structured(self, prompt, schema, **kwargs):
        if schema is LLMQuizResponse:
            return LLMQuizResponse(
                questions=[
                    LLMQuizQuestion(
                        type="short_answer",
                        question="Define entropy",
                        correct_answer="a measure of disorder",
                    ),
                    LLMQuizQuestion(
                        type="short_answer",
                        question="Define energy",
                        correct_answer="capacity to do work",
                    ),
                    LLMQuizQuestion(
                        type="short_answer",
                        question="Define force",
                        correct_answer="mass times acceleration",
                    ),
                ]
            )
        if schema is LLMShortAnswerGrade:
            # Grade "correct" only when the student answer contains 'disorder'.
            lower = prompt.lower()
            verdict = (
                "correct"
                if "student answer:\ndisorder" in lower
                else "incorrect"
            )
            return LLMShortAnswerGrade(verdict=verdict, feedback="ok")
        raise AssertionError(schema)

    monkeypatch.setattr(GeminiClient, "generate_structured", _fake_structured)

    token = await _register(async_client, "short@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="q-short")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    quiz_id = (
        await async_client.post(
            "/api/v1/study/quizzes",
            json={
                "subject_id": subject.id,
                "num_questions": 5,
                "question_mix": "short_answer",
            },
            headers=_auth(token),
        )
    ).json()["id"]
    await _drain_generation()
    start = await async_client.post(
        f"/api/v1/study/quizzes/{quiz_id}/attempts", headers=_auth(token)
    )
    questions = start.json()["questions"]
    attempt_id = start.json()["attempt_id"]

    answers = [
        {"question_id": questions[0]["id"], "answer": "disorder"},
        {"question_id": questions[1]["id"], "answer": "no idea"},
        {"question_id": questions[2]["id"], "answer": "wrong"},
    ]
    submit = await async_client.post(
        f"/api/v1/study/quizzes/{quiz_id}/attempts/{attempt_id}/submit",
        json={"answers": answers},
        headers=_auth(token),
    )
    result = submit.json()
    assert result["correct_count"] == 1
    assert result["total"] == 3


async def test_attempt_on_non_completed_quiz_is_422(async_client, db_session):
    """A pending/failed quiz cannot be attempted."""
    token = await _register(async_client, "notready@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="q-nr")
    # Insert a quiz stuck in 'pending' directly (no generation).
    from app.models.study import Quiz, StudyStatus

    quiz = Quiz(
        user_id=1,
        subject_id=subject.id,
        title="Pending",
        status=StudyStatus.PENDING,
    )
    db_session.add(quiz)
    await db_session.commit()
    await db_session.refresh(quiz)

    resp = await async_client.post(
        f"/api/v1/study/quizzes/{quiz.id}/attempts", headers=_auth(token)
    )
    assert resp.status_code == 422


async def test_user_b_cannot_access_user_a_quiz(
    async_client, db_session, inline_generation, mock_gemini_quiz
):
    token_a = await _register(async_client, "a-quiz@example.com")
    token_b = await _register(async_client, "b-quiz@example.com")
    await _set_key(async_client, token_a)
    subject = await _make_subject(
        db_session, owner_id=1, slug="q-idor", is_global=True
    )
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)
    quiz_id = (
        await async_client.post(
            "/api/v1/study/quizzes",
            json={"subject_id": subject.id, "num_questions": 5},
            headers=_auth(token_a),
        )
    ).json()["id"]
    await _drain_generation()

    got = await async_client.get(
        f"/api/v1/study/quizzes/{quiz_id}", headers=_auth(token_b)
    )
    assert got.status_code == 404
    # B cannot start an attempt on A's quiz either.
    att = await async_client.post(
        f"/api/v1/study/quizzes/{quiz_id}/attempts", headers=_auth(token_b)
    )
    assert att.status_code == 404


# =========================================================================== #
# Flashcards: generation + SM-2 review + due counts
# =========================================================================== #
async def test_deck_generation_and_cards(
    async_client, db_session, inline_generation, mock_gemini_deck
):
    token = await _register(async_client, "deck@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="d-ok")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)

    resp = await async_client.post(
        "/api/v1/study/decks",
        json={"subject_id": subject.id, "name": "Cards", "max_cards": 10},
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    deck_id = resp.json()["id"]
    await _drain_generation()

    got = await async_client.get(
        f"/api/v1/study/decks/{deck_id}", headers=_auth(token)
    )
    body = got.json()
    assert body["status"] == "completed"
    assert body["card_count"] == 5
    # New cards are all due.
    assert body["due_count"] == 5
    assert len(body["cards"]) == 5


async def test_deck_review_flow_updates_srs_and_due_count(
    async_client, db_session, inline_generation, mock_gemini_deck
):
    token = await _register(async_client, "review@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="d-rev")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)
    deck_id = (
        await async_client.post(
            "/api/v1/study/decks",
            json={"subject_id": subject.id, "max_cards": 10},
            headers=_auth(token),
        )
    ).json()["id"]
    await _drain_generation()

    # Review-next returns all 5 due cards.
    review = await async_client.get(
        f"/api/v1/study/decks/{deck_id}/review", headers=_auth(token)
    )
    assert review.status_code == 200
    batch = review.json()
    assert batch["due_count"] == 5
    assert len(batch["cards"]) == 5
    card = batch["cards"][0]
    assert card["repetitions"] == 0

    # Grade it "Good" (4): schedules 1 day out, reps -> 1, no longer due now.
    graded = await async_client.post(
        f"/api/v1/study/decks/{deck_id}/cards/{card['id']}/review",
        json={"grade": 4},
        headers=_auth(token),
    )
    assert graded.status_code == 200, graded.text
    updated = graded.json()
    assert updated["repetitions"] == 1
    assert updated["interval_days"] == 1
    assert updated["due_at"] is not None
    assert updated["last_reviewed_at"] is not None

    # Due count dropped by one.
    after = await async_client.get(
        f"/api/v1/study/decks/{deck_id}/review", headers=_auth(token)
    )
    assert after.json()["due_count"] == 4


async def test_review_invalid_grade_rejected_by_schema(
    async_client, db_session, inline_generation, mock_gemini_deck
):
    token = await _register(async_client, "badgrade@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="d-bg")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)
    deck_id = (
        await async_client.post(
            "/api/v1/study/decks",
            json={"subject_id": subject.id, "max_cards": 10},
            headers=_auth(token),
        )
    ).json()["id"]
    await _drain_generation()
    card_id = (
        await async_client.get(
            f"/api/v1/study/decks/{deck_id}", headers=_auth(token)
        )
    ).json()["cards"][0]["id"]

    resp = await async_client.post(
        f"/api/v1/study/decks/{deck_id}/cards/{card_id}/review",
        json={"grade": 2},  # not in {0,3,4,5}
        headers=_auth(token),
    )
    assert resp.status_code == 422


async def test_manual_card_add_edit_delete(
    async_client, db_session, inline_generation, mock_gemini_deck
):
    token = await _register(async_client, "manual@example.com")
    await _set_key(async_client, token)
    subject = await _make_subject(db_session, owner_id=1, slug="d-man")
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)
    deck_id = (
        await async_client.post(
            "/api/v1/study/decks",
            json={"subject_id": subject.id, "max_cards": 10},
            headers=_auth(token),
        )
    ).json()["id"]
    await _drain_generation()

    # Add.
    added = await async_client.post(
        f"/api/v1/study/decks/{deck_id}/cards",
        json={"front": "Manual Q", "back": "Manual A"},
        headers=_auth(token),
    )
    assert added.status_code == 201, added.text
    card_id = added.json()["id"]
    assert added.json()["front"] == "Manual Q"

    # Edit.
    edited = await async_client.patch(
        f"/api/v1/study/decks/{deck_id}/cards/{card_id}",
        json={"back": "Edited A"},
        headers=_auth(token),
    )
    assert edited.status_code == 200
    assert edited.json()["back"] == "Edited A"
    assert edited.json()["front"] == "Manual Q"  # unchanged

    # Delete.
    deleted = await async_client.delete(
        f"/api/v1/study/decks/{deck_id}/cards/{card_id}", headers=_auth(token)
    )
    assert deleted.status_code == 204


async def test_user_b_cannot_access_user_a_deck(
    async_client, db_session, inline_generation, mock_gemini_deck
):
    token_a = await _register(async_client, "a-deck@example.com")
    token_b = await _register(async_client, "b-deck@example.com")
    await _set_key(async_client, token_a)
    subject = await _make_subject(
        db_session, owner_id=1, slug="d-idor", is_global=True
    )
    await _make_completed_document(db_session, subject_id=subject.id, owner_id=1)
    deck_id = (
        await async_client.post(
            "/api/v1/study/decks",
            json={"subject_id": subject.id, "max_cards": 10},
            headers=_auth(token_a),
        )
    ).json()["id"]
    await _drain_generation()

    got = await async_client.get(
        f"/api/v1/study/decks/{deck_id}", headers=_auth(token_b)
    )
    assert got.status_code == 404
    deleted = await async_client.delete(
        f"/api/v1/study/decks/{deck_id}", headers=_auth(token_b)
    )
    assert deleted.status_code == 404
