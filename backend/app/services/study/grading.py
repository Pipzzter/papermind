"""Grade quiz answers: MCQ locally (pure), short-answer via an LLM.

MCQ grading is a pure, exact (case/space-insensitive) comparison so it needs no
LLM and is unit-testable. Short-answer grading sends a rubric prompt to whichever
provider the caller resolved and maps its verdict to correct / partial /
incorrect plus a one-line feedback. The client is passed in — grading is one step
inside attempt submission, which already knows the user's provider, so it never
re-resolves one.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models.study import QuestionType
from app.schemas.study import LLMShortAnswerGrade
from app.services.agents.providers import BaseLLMClient


@dataclass(frozen=True)
class GradeResult:
    """The outcome of grading one answer."""

    is_correct: bool
    feedback: str | None


def _normalize(text: str | None) -> str:
    """Lowercase + collapse whitespace for tolerant exact matching."""
    return " ".join((text or "").lower().split())


def grade_mcq(given_answer: str | None, correct_answer: str) -> GradeResult:
    """Grade a multiple-choice answer locally by exact (normalized) match.

    An empty/None answer is incorrect. The feedback for MCQs is left to the
    caller (it uses the stored explanation), so this returns ``feedback=None``.
    """
    correct = _normalize(given_answer) == _normalize(correct_answer)
    return GradeResult(is_correct=correct, feedback=None)


def build_short_answer_prompt(
    *, question: str, reference_answer: str, student_answer: str
) -> str:
    """Rubric prompt asking the model to grade a free-text answer."""
    return (
        "You are grading a student's short answer. Compare it to the reference "
        "answer and decide if it is correct, partially correct, or incorrect. "
        "Be lenient about wording; judge the concept.\n\n"
        f"QUESTION:\n{question}\n\n"
        f"REFERENCE ANSWER:\n{reference_answer}\n\n"
        f"STUDENT ANSWER:\n{student_answer or '(no answer)'}\n\n"
        "Respond with JSON matching the schema: a 'verdict' of exactly "
        "'correct', 'partial', or 'incorrect', and a one-sentence 'feedback'."
    )


async def grade_short_answer(
    client: BaseLLMClient,
    *,
    question: str,
    reference_answer: str,
    student_answer: str | None,
) -> GradeResult:
    """Grade a short answer with the LLM; ``partial`` is NOT fully correct.

    Any LLM/parse failure degrades gracefully to incorrect with a generic note
    (never raises), so one bad grade can't sink the whole attempt submission.
    An empty student answer short-circuits to incorrect without an LLM call.
    """
    if not (student_answer or "").strip():
        return GradeResult(is_correct=False, feedback="No answer provided.")

    prompt = build_short_answer_prompt(
        question=question,
        reference_answer=reference_answer,
        student_answer=student_answer or "",
    )
    try:
        graded = await client.generate_structured(prompt, LLMShortAnswerGrade)
    except Exception:  # noqa: BLE001 - never let grading crash submission
        return GradeResult(
            is_correct=False,
            feedback="Could not auto-grade this answer.",
        )

    verdict = (graded.verdict or "incorrect").lower()
    feedback = (graded.feedback or "").strip() or None
    # Only a full "correct" verdict scores the point; "partial" is not correct
    # for the score but its feedback is preserved for the review screen.
    return GradeResult(is_correct=(verdict == "correct"), feedback=feedback)


def is_mcq(question_type: str) -> bool:
    return question_type == QuestionType.MCQ
