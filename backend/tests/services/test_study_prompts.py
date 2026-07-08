"""Unit tests for defensive LLM-output parsing/validation (no DB, no network)."""

from app.models.study import QuestionType
from app.schemas.study import LLMFlashcard, LLMQuizQuestion
from app.services.study.prompts import (
    validate_flashcards,
    validate_quiz_questions,
)


# --------------------------------------------------------------------------- #
# Quiz question validation
# --------------------------------------------------------------------------- #
def test_valid_mcq_is_kept_and_page_normalized_to_zero_based():
    q = LLMQuizQuestion(
        type="mcq",
        question="What is 2+2?",
        options=["3", "4", "5", "6"],
        correct_answer="4",
        explanation="basic arithmetic",
        source_page=12,  # 1-based
    )
    kept = validate_quiz_questions([q])
    assert len(kept) == 1
    item = kept[0]
    assert item["type"] == QuestionType.MCQ
    assert item["correct_answer"] == "4"
    assert item["options"] == ["3", "4", "5", "6"]
    assert item["source_page"] == 11  # normalized to 0-based


def test_mcq_dropped_when_correct_answer_not_an_option():
    q = LLMQuizQuestion(
        type="mcq",
        question="Pick one",
        options=["a", "b", "c", "d"],
        correct_answer="z",  # not among options
    )
    assert validate_quiz_questions([q]) == []


def test_mcq_dropped_when_fewer_than_two_options():
    q = LLMQuizQuestion(
        type="mcq",
        question="Only one option",
        options=["a"],
        correct_answer="a",
    )
    assert validate_quiz_questions([q]) == []


def test_mcq_correct_answer_matched_case_insensitively_and_normalized():
    q = LLMQuizQuestion(
        type="mcq",
        question="Capital?",
        options=["Paris", "London"],
        correct_answer="paris",
    )
    kept = validate_quiz_questions([q])
    assert len(kept) == 1
    # Stored correct_answer is normalized to the option's exact text.
    assert kept[0]["correct_answer"] == "Paris"


def test_mcq_duplicate_options_deduped():
    q = LLMQuizQuestion(
        type="mcq",
        question="dup",
        options=["a", "a", "b", "b"],
        correct_answer="a",
    )
    kept = validate_quiz_questions([q])
    assert kept and kept[0]["options"] == ["a", "b"]


def test_short_answer_kept_without_options():
    q = LLMQuizQuestion(
        type="short_answer",
        question="Define entropy",
        correct_answer="a measure of disorder",
        source_page=1,
    )
    kept = validate_quiz_questions([q])
    assert len(kept) == 1
    assert kept[0]["type"] == QuestionType.SHORT_ANSWER
    assert kept[0]["options"] is None
    assert kept[0]["source_page"] == 0


def test_question_dropped_when_text_empty():
    q = LLMQuizQuestion(
        type="short_answer", question="   ", correct_answer="x"
    )
    assert validate_quiz_questions([q]) == []


def test_question_dropped_when_correct_answer_empty():
    q = LLMQuizQuestion(
        type="mcq", question="q", options=["a", "b"], correct_answer="  "
    )
    assert validate_quiz_questions([q]) == []


def test_invalid_or_zero_page_becomes_none():
    q = LLMQuizQuestion(
        type="short_answer",
        question="q",
        correct_answer="a",
        source_page=0,  # unusable as 1-based
    )
    assert validate_quiz_questions([q])[0]["source_page"] is None


def test_unknown_type_defaults_to_mcq_shape():
    # An out-of-vocab type falls back to MCQ handling; without >=2 options it
    # is therefore dropped.
    q = LLMQuizQuestion.model_construct(
        type="true_false",
        question="q",
        options=None,
        correct_answer="a",
        explanation=None,
        source_page=None,
    )
    assert validate_quiz_questions([q]) == []


def test_mixed_batch_keeps_only_valid():
    good = LLMQuizQuestion(
        type="mcq", question="g", options=["a", "b"], correct_answer="a"
    )
    bad = LLMQuizQuestion(
        type="mcq", question="", options=["a", "b"], correct_answer="a"
    )
    kept = validate_quiz_questions([good, bad, good])
    assert len(kept) == 2


# --------------------------------------------------------------------------- #
# Flashcard validation
# --------------------------------------------------------------------------- #
def test_flashcards_drop_empty_front_or_back():
    cards = [
        LLMFlashcard(front="", back="b"),
        LLMFlashcard(front="f", back=""),
        LLMFlashcard(front="good", back="answer"),
    ]
    kept = validate_flashcards(cards)
    assert len(kept) == 1
    assert kept[0]["front"] == "good"


def test_flashcards_dedupe_near_identical_fronts():
    cards = [
        LLMFlashcard(front="What is X?", back="a"),
        LLMFlashcard(front="what is x?", back="b"),  # dup (normalized)
        LLMFlashcard(front="  What   is X? ", back="c"),  # dup (whitespace)
    ]
    kept = validate_flashcards(cards)
    assert len(kept) == 1


def test_flashcards_truncate_overlong_text():
    long_front = "q" * 500
    long_back = "a" * 2000
    kept = validate_flashcards([LLMFlashcard(front=long_front, back=long_back)])
    assert len(kept[0]["front"]) <= 160
    assert len(kept[0]["back"]) <= 600


def test_flashcards_normalize_source_page():
    kept = validate_flashcards(
        [LLMFlashcard(front="f", back="b", source_page=5)]
    )
    assert kept[0]["source_page"] == 4  # 1-based -> 0-based
