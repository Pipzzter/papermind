"""Correctness tests for the batched study list/detail queries.

``GET /study/{guides,quizzes,decks}`` used to run one ``COUNT`` (decks: two) per
row, and the deck/quiz detail views ran one filename ``SELECT`` per card or
question. Those were rewritten into grouped aggregates and a single batched
lookup. **The point of this file is that the rewrite returns the same numbers**
— the per-row helpers (``_deck_summary`` / ``_quiz_summary``) are deliberately
still in the router for the single-object POST/GET paths, so several tests here
assert the list output equals what those helpers produce, row for row.

The easy thing to lose in a ``FILTER``-aggregate rewrite is the null case: a
card with ``due_at IS NULL`` is brand new and counts as **due**. That semantic
is asserted explicitly below.

Lives apart from ``test_study.py`` (already ~800 lines, and focused on
generation/ownership) rather than extending it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import delete

from app.api.v1.routers.study import _deck_summary, _quiz_summary
from app.models.document import Document, IngestionStatus
from app.models.study import (
    Flashcard,
    FlashcardDeck,
    Quiz,
    QuizQuestion,
    QuestionType,
    StudyGuide,
    StudyStatus,
)
from app.models.subject import Subject

pytestmark = pytest.mark.asyncio


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _register(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secretpw", "full_name": "T"},
    )
    assert resp.status_code == status.HTTP_201_CREATED, resp.text
    return resp.json()["access_token"]


async def _make_subject(db_session, *, owner_id, slug, is_global=False) -> Subject:
    subject = Subject(
        name="Subject", slug=slug, owner_id=owner_id, is_global=is_global
    )
    db_session.add(subject)
    await db_session.commit()
    await db_session.refresh(subject)
    return subject


async def _make_deck(db_session, *, subject_id, user_id, name) -> FlashcardDeck:
    deck = FlashcardDeck(
        user_id=user_id,
        subject_id=subject_id,
        name=name,
        status=StudyStatus.COMPLETED,
    )
    db_session.add(deck)
    await db_session.commit()
    await db_session.refresh(deck)
    return deck


async def _add_cards(db_session, deck_id, due_ats, *, source_document_id=None):
    for i, due_at in enumerate(due_ats):
        db_session.add(
            Flashcard(
                deck_id=deck_id,
                front=f"F{i}",
                back=f"B{i}",
                due_at=due_at,
                source_document_id=source_document_id,
            )
        )
    await db_session.commit()


async def _make_document(db_session, *, subject_id, owner_id) -> Document:
    doc = Document(
        subject_id=subject_id,
        filename="source.pdf",
        file_path="/nonexistent/source.pdf",
        total_pages=1,
        owner_id=owner_id,
        status=IngestionStatus.COMPLETED,
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)
    return doc


# =========================================================================== #
# Deck list: card_count / due_count parity with the per-deck helpers
# =========================================================================== #
async def test_deck_list_counts_match_the_per_deck_helpers(async_client, db_session):
    """Empty / all-due / mixed decks all report the pre-rewrite numbers.

    ``due_at IS NULL`` must count as due — that is the existing semantic and the
    thing a ``.filter()`` rewrite most easily drops.
    """
    token = await _register(async_client, "deckcounts@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-decks")
    now = datetime.now(timezone.utc)
    past = now - timedelta(days=1)
    future = now + timedelta(days=7)

    empty = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="Empty"
    )
    all_due = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="AllDue"
    )
    mixed = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="Mixed"
    )

    await _add_cards(db_session, all_due.id, [past, past, past])
    # 1 never-reviewed (NULL => due), 1 overdue, 2 scheduled ahead.
    await _add_cards(db_session, mixed.id, [None, past, future, future])

    resp = await async_client.get(
        f"/api/v1/study/decks?subject_id={subject.id}", headers=_auth(token)
    )
    assert resp.status_code == 200, resp.text
    by_id = {d["id"]: d for d in resp.json()["decks"]}

    assert (by_id[empty.id]["card_count"], by_id[empty.id]["due_count"]) == (0, 0)
    assert (by_id[all_due.id]["card_count"], by_id[all_due.id]["due_count"]) == (3, 3)
    assert (by_id[mixed.id]["card_count"], by_id[mixed.id]["due_count"]) == (4, 2)

    # And byte-for-byte parity with the single-deck helper still used by POST.
    for deck in (empty, all_due, mixed):
        legacy = await _deck_summary(db_session, deck)
        assert by_id[deck.id]["card_count"] == legacy.card_count
        assert by_id[deck.id]["due_count"] == legacy.due_count


async def test_deck_with_no_cards_still_appears(async_client, db_session):
    """A deck with no cards produces no aggregate group row — it must not vanish."""
    token = await _register(async_client, "emptydeck@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-empty")
    deck = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="Lonely"
    )

    resp = await async_client.get(
        f"/api/v1/study/decks?subject_id={subject.id}", headers=_auth(token)
    )
    decks = resp.json()["decks"]
    assert [d["id"] for d in decks] == [deck.id]
    assert decks[0]["card_count"] == 0


# =========================================================================== #
# Quiz list: question_count parity, including a 0-question quiz
# =========================================================================== #
async def test_quiz_list_question_counts_match_the_per_quiz_helper(
    async_client, db_session
):
    token = await _register(async_client, "quizcounts@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-quiz")

    quizzes = []
    for name, n_questions in [("Empty", 0), ("Three", 3), ("One", 1)]:
        quiz = Quiz(
            user_id=1,
            subject_id=subject.id,
            title=name,
            status=StudyStatus.COMPLETED,
        )
        db_session.add(quiz)
        await db_session.commit()
        await db_session.refresh(quiz)
        for i in range(n_questions):
            db_session.add(
                QuizQuestion(
                    quiz_id=quiz.id,
                    position=i,
                    type=QuestionType.MCQ,
                    question=f"Q{i}",
                    options=["a", "b"],
                    correct_answer="a",
                )
            )
        await db_session.commit()
        quizzes.append((quiz, n_questions))

    resp = await async_client.get(
        f"/api/v1/study/quizzes?subject_id={subject.id}", headers=_auth(token)
    )
    assert resp.status_code == 200, resp.text
    by_id = {q["id"]: q for q in resp.json()["quizzes"]}

    for quiz, expected in quizzes:
        assert by_id[quiz.id]["question_count"] == expected
        legacy = await _quiz_summary(db_session, quiz)
        assert by_id[quiz.id]["question_count"] == legacy.question_count


# =========================================================================== #
# Guides list: the deferred content_md must not change the payload
# =========================================================================== #
async def test_guide_list_is_unchanged_and_omits_the_body(async_client, db_session):
    """The list projects columns instead of the entity; the wire shape is the same.

    ``content_md`` was never in ``StudyGuideSummary``, so the payload must still
    not contain it — and ``GET /study/guides/{id}`` must still return the body.
    """
    token = await _register(async_client, "guidelist@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-guides")
    guide = StudyGuide(
        user_id=1,
        subject_id=subject.id,
        title="With a body",
        content_md="# Heading\n\nA very long generated body.",
        status=StudyStatus.COMPLETED,
    )
    db_session.add(guide)
    await db_session.commit()
    await db_session.refresh(guide)

    listed = await async_client.get(
        f"/api/v1/study/guides?subject_id={subject.id}", headers=_auth(token)
    )
    assert listed.status_code == 200, listed.text
    rows = listed.json()["guides"]
    assert len(rows) == 1
    assert rows[0]["id"] == guide.id
    assert rows[0]["title"] == "With a body"
    assert rows[0]["status"] == StudyStatus.COMPLETED
    assert "content_md" not in rows[0]

    # The detail route still hydrates the body (no model-level defer).
    detail = await async_client.get(
        f"/api/v1/study/guides/{guide.id}", headers=_auth(token)
    )
    assert detail.json()["content_md"] == "# Heading\n\nA very long generated body."


# =========================================================================== #
# GET /study/overview
# =========================================================================== #
async def test_overview_matches_the_three_individual_endpoints(
    async_client, db_session
):
    token = await _register(async_client, "overview@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-ov")

    db_session.add(
        StudyGuide(
            user_id=1,
            subject_id=subject.id,
            title="G",
            content_md="body",
            status=StudyStatus.COMPLETED,
        )
    )
    quiz = Quiz(
        user_id=1, subject_id=subject.id, title="Q", status=StudyStatus.COMPLETED
    )
    db_session.add(quiz)
    await db_session.commit()
    await db_session.refresh(quiz)
    db_session.add(
        QuizQuestion(
            quiz_id=quiz.id,
            position=0,
            type=QuestionType.MCQ,
            question="Q0",
            options=["a", "b"],
            correct_answer="a",
        )
    )
    deck = await _make_deck(db_session, subject_id=subject.id, user_id=1, name="D")
    await _add_cards(db_session, deck.id, [None, None])

    overview = await async_client.get(
        f"/api/v1/study/overview?subject_id={subject.id}", headers=_auth(token)
    )
    assert overview.status_code == 200, overview.text
    body = overview.json()

    guides = await async_client.get(
        f"/api/v1/study/guides?subject_id={subject.id}", headers=_auth(token)
    )
    quizzes = await async_client.get(
        f"/api/v1/study/quizzes?subject_id={subject.id}", headers=_auth(token)
    )
    decks = await async_client.get(
        f"/api/v1/study/decks?subject_id={subject.id}", headers=_auth(token)
    )

    assert body["guides"] == guides.json()["guides"]
    assert body["quizzes"] == quizzes.json()["quizzes"]
    assert body["decks"] == decks.json()["decks"]
    # Sanity: it is not trivially comparing three empty lists.
    assert body["quizzes"][0]["question_count"] == 1
    assert body["decks"][0]["due_count"] == 2


async def test_overview_requires_subject_access(async_client, db_session):
    """A user with no access to a private space gets 403, as on the three lists."""
    await _register(async_client, "ov-owner@example.com")
    token_b = await _register(async_client, "ov-outsider@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-ov-403")

    resp = await async_client.get(
        f"/api/v1/study/overview?subject_id={subject.id}", headers=_auth(token_b)
    )
    assert resp.status_code == status.HTTP_403_FORBIDDEN


async def test_overview_requires_auth(async_client):
    resp = await async_client.get("/api/v1/study/overview?subject_id=1")
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


async def test_overview_is_empty_for_a_subject_with_no_study_material(
    async_client, db_session
):
    token = await _register(async_client, "ov-empty@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-ov-empty")
    resp = await async_client.get(
        f"/api/v1/study/overview?subject_id={subject.id}", headers=_auth(token)
    )
    assert resp.json() == {"guides": [], "quizzes": [], "decks": []}


# =========================================================================== #
# Batched source_filename on the detail views
# =========================================================================== #
async def test_deck_detail_and_review_resolve_source_filenames_in_batch(
    async_client, db_session
):
    """A card with a document, one with none, and one whose document is gone.

    All three must render: the filename, ``None``, and ``None`` — the last
    without a crash. ``source_document_id`` is ``ON DELETE SET NULL``, so
    deleting the document nulls the card's link.
    """
    token = await _register(async_client, "filenames@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-files")
    keeper = await _make_document(db_session, subject_id=subject.id, owner_id=1)
    doomed = await _make_document(db_session, subject_id=subject.id, owner_id=1)
    deck = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="Sources"
    )

    await _add_cards(db_session, deck.id, [None], source_document_id=keeper.id)
    await _add_cards(db_session, deck.id, [None], source_document_id=None)
    await _add_cards(db_session, deck.id, [None], source_document_id=doomed.id)

    await db_session.execute(delete(Document).where(Document.id == doomed.id))
    await db_session.commit()
    db_session.expunge_all()

    detail = await async_client.get(
        f"/api/v1/study/decks/{deck.id}", headers=_auth(token)
    )
    assert detail.status_code == 200, detail.text
    cards = detail.json()["cards"]
    assert len(cards) == 3
    assert [c["source_filename"] for c in cards] == ["source.pdf", None, None]

    # review_next takes the same batched path.
    review = await async_client.get(
        f"/api/v1/study/decks/{deck.id}/review", headers=_auth(token)
    )
    assert review.status_code == 200, review.text
    assert review.json()["due_count"] == 3
    assert sorted(
        (c["source_filename"] or "") for c in review.json()["cards"]
    ) == ["", "", "source.pdf"]


async def test_manual_card_still_resolves_its_filename_without_a_batch(
    async_client, db_session
):
    """The single-card path passes no map and must still look the filename up."""
    token = await _register(async_client, "singlecard@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-single")
    doc = await _make_document(db_session, subject_id=subject.id, owner_id=1)
    deck = await _make_deck(
        db_session, subject_id=subject.id, user_id=1, name="Manual"
    )

    added = await async_client.post(
        f"/api/v1/study/decks/{deck.id}/cards",
        json={
            "front": "Q",
            "back": "A",
            "source_document_id": doc.id,
            "source_page": 1,
        },
        headers=_auth(token),
    )
    assert added.status_code == 201, added.text
    assert added.json()["source_filename"] == "source.pdf"


# =========================================================================== #
# N+1 guard
# =========================================================================== #
async def test_deck_list_query_count_does_not_grow_with_deck_count(
    async_client, db_session, db_engine
):
    """The regression guard: 2 decks and 6 decks must cost the same queries.

    Asserting an *absolute* bound would break whenever the auth or access path
    changes; asserting the count is flat in the number of rows is exactly the
    N+1 property and nothing else. Counted with a ``before_cursor_execute``
    listener on the test engine.
    """
    from sqlalchemy import event

    token = await _register(async_client, "n1guard@example.com")
    subject = await _make_subject(db_session, owner_id=1, slug="perf-n1")

    statements: list[str] = []

    def _count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(db_engine.sync_engine, "before_cursor_execute", _count)
    try:
        for i in range(2):
            deck = await _make_deck(
                db_session, subject_id=subject.id, user_id=1, name=f"D{i}"
            )
            await _add_cards(db_session, deck.id, [None, None])

        statements.clear()
        first = await async_client.get(
            f"/api/v1/study/decks?subject_id={subject.id}", headers=_auth(token)
        )
        small = len(statements)

        for i in range(2, 6):
            deck = await _make_deck(
                db_session, subject_id=subject.id, user_id=1, name=f"D{i}"
            )
            await _add_cards(db_session, deck.id, [None, None])

        statements.clear()
        second = await async_client.get(
            f"/api/v1/study/decks?subject_id={subject.id}", headers=_auth(token)
        )
        large = len(statements)
    finally:
        event.remove(db_engine.sync_engine, "before_cursor_execute", _count)

    assert len(first.json()["decks"]) == 2
    assert len(second.json()["decks"]) == 6
    assert small == large, (
        f"deck list issued {small} queries for 2 decks but {large} for 6 — "
        "the per-deck COUNT is back"
    )
