"""Prompt builders + defensive parsing for study-artifact generation.

The prompt *text* and the parse/validate helpers live here (separate from the
async orchestration in ``generation.py``) so the pure validation logic — which
must drop malformed LLM output rather than trust it — is unit-testable without
any DB or network.
"""

from __future__ import annotations

from app.models.study import QuestionType
from app.schemas.study import (
    LLMFlashcard,
    LLMQuizQuestion,
)
from app.services.study.scope import ScopeChunk

# Cap on how much chunk text we feed a single prompt (rough char budget; the
# per-request token ceiling in llm_client is high, but we keep prompts lean).
_MAX_CONTEXT_CHARS = 24000


def format_chunks_for_prompt(
    chunks: list[ScopeChunk], *, max_chars: int = _MAX_CONTEXT_CHARS
) -> str:
    """Render chunks as a numbered context block with filename + page markers.

    Each chunk is prefixed with ``[DocName p.<1-based>]`` so the model can cite
    real page numbers. Truncates once the running length exceeds ``max_chars``
    (whole chunks only) to keep the prompt bounded.
    """
    parts: list[str] = []
    total = 0
    for ch in chunks:
        page_1based = (ch.page_number or 0) + 1
        header = f"[{ch.filename} p.{page_1based}]"
        section = f" ({ch.section_title})" if ch.section_title else ""
        block = f"{header}{section}\n{ch.content.strip()}"
        if total + len(block) > max_chars and parts:
            break
        parts.append(block)
        total += len(block)
    return "\n\n---\n\n".join(parts)


# --------------------------------------------------------------------------- #
# Study guides (map-reduce)
# --------------------------------------------------------------------------- #
def build_guide_map_prompt(filename: str, chunks_text: str) -> str:
    """Prompt to summarize ONE document's chunks (the "map" step)."""
    return (
        "You are helping a student study. Summarize the following excerpts from "
        f'the document "{filename}" into concise study notes.\n\n'
        "Requirements:\n"
        "- Preserve the reading order of the material.\n"
        "- Capture key concepts, definitions, and important details.\n"
        "- Cite page numbers inline like (p. 12) using the [p.N] markers shown "
        "in the excerpts.\n"
        "- Use short markdown sections and bullet points. Do not invent facts "
        "not present in the excerpts.\n\n"
        f"EXCERPTS:\n{chunks_text}\n\n"
        "Study notes (markdown):"
    )


def build_guide_reduce_prompt(
    title_hint: str, per_doc_summaries: list[str]
) -> str:
    """Prompt to synthesize per-document summaries into one guide (the "reduce")."""
    joined = "\n\n===\n\n".join(per_doc_summaries)
    return (
        "You are an expert tutor assembling a single cohesive study guide from "
        "per-document notes.\n\n"
        f"Topic: {title_hint}\n\n"
        "Produce a well-structured markdown study guide with:\n"
        "1. A short overview.\n"
        "2. A 'Key Concepts' section with definitions.\n"
        "3. Section-by-section summaries following the source order.\n"
        "4. Inline page references like (p. 12) preserved from the notes.\n"
        "Keep it accurate to the notes; do not add outside information.\n\n"
        f"PER-DOCUMENT NOTES:\n{joined}\n\n"
        "Final study guide (markdown), starting with an H1 title:"
    )


# --------------------------------------------------------------------------- #
# Quizzes
# --------------------------------------------------------------------------- #
def build_quiz_prompt(
    *, chunks_text: str, num_questions: int, question_mix: str
) -> str:
    """Prompt Gemini for strict-JSON quiz questions with explanations + pages."""
    if question_mix == "mcq":
        mix_line = "Every question must be multiple-choice (type 'mcq')."
    elif question_mix == "short_answer":
        mix_line = "Every question must be short-answer (type 'short_answer')."
    else:
        mix_line = (
            "Use a mix of multiple-choice ('mcq') and short-answer "
            "('short_answer') questions, roughly balanced."
        )
    return (
        "You are an exam author. Write "
        f"{num_questions} study questions based ONLY on the excerpts below.\n\n"
        f"{mix_line}\n\n"
        "Rules:\n"
        "- For each 'mcq' question provide exactly 4 options and set "
        "correct_answer to the EXACT text of the correct option.\n"
        "- For 'short_answer' questions omit options and set correct_answer to "
        "a concise reference answer.\n"
        "- Every question needs a one-sentence 'explanation' and a "
        "'source_page' (the 1-based page number it came from, from the [p.N] "
        "markers).\n"
        "- Base every question strictly on the excerpts; do not use outside "
        "knowledge.\n\n"
        f"EXCERPTS:\n{chunks_text}\n\n"
        "Return JSON matching the provided schema."
    )


def validate_quiz_questions(
    raw_questions: list[LLMQuizQuestion],
    *,
    valid_pages_by_none: bool = True,
) -> list[dict]:
    """Filter/normalize LLM questions, dropping malformed items.

    A question is **kept** only if it is well-formed for its type:
    - ``question`` and ``correct_answer`` are non-empty (after strip).
    - ``mcq``: ``options`` has >= 2 unique non-empty entries AND
      ``correct_answer`` matches one of them (case-insensitive, trimmed). The
      stored ``correct_answer`` is normalized to the matching option's text.
    - ``short_answer``: ``options`` is ignored/cleared.

    Returns a list of plain dicts ready to build ``QuizQuestion`` rows (keys:
    type, question, options, correct_answer, explanation, source_page). Order is
    preserved. Malformed entries are silently dropped (caller decides if the
    surviving count is enough).
    """
    kept: list[dict] = []
    for q in raw_questions:
        qtext = (q.question or "").strip()
        correct = (q.correct_answer or "").strip()
        if not qtext or not correct:
            continue

        qtype = q.type if q.type in QuestionType.ALL else QuestionType.MCQ

        if qtype == QuestionType.MCQ:
            options = [
                o.strip() for o in (q.options or []) if o and o.strip()
            ]
            # De-dupe options preserving order.
            seen: set[str] = set()
            unique_options: list[str] = []
            for o in options:
                key = o.lower()
                if key not in seen:
                    seen.add(key)
                    unique_options.append(o)
            if len(unique_options) < 2:
                continue
            # correct_answer must match an option (case-insensitive).
            match = next(
                (o for o in unique_options if o.lower() == correct.lower()),
                None,
            )
            if match is None:
                continue
            kept.append(
                {
                    "type": QuestionType.MCQ,
                    "question": qtext,
                    "options": unique_options,
                    "correct_answer": match,
                    "explanation": (q.explanation or "").strip() or None,
                    "source_page": _normalize_page(q.source_page),
                }
            )
        else:  # short_answer
            kept.append(
                {
                    "type": QuestionType.SHORT_ANSWER,
                    "question": qtext,
                    "options": None,
                    "correct_answer": correct,
                    "explanation": (q.explanation or "").strip() or None,
                    "source_page": _normalize_page(q.source_page),
                }
            )
    return kept


def _normalize_page(page: int | None) -> int | None:
    """Coerce a model-provided 1-based page to a sane 0-based page index or None.

    The model is asked for 1-based pages; we store 0-based to match
    ``DocumentChunk.page_number`` / the PDF viewer. Non-positive or absurd
    values become ``None`` rather than a bogus reference.
    """
    if page is None:
        return None
    try:
        p = int(page)
    except (TypeError, ValueError):
        return None
    if p <= 0:
        # A 0 or negative page is unusable as a 1-based ref; drop it.
        return None
    return p - 1


# --------------------------------------------------------------------------- #
# Flashcards
# --------------------------------------------------------------------------- #
def build_flashcards_prompt(*, chunks_text: str, max_cards: int) -> str:
    """Prompt Gemini for concise Q->A flashcards as strict JSON."""
    return (
        "You are creating spaced-repetition flashcards for a student.\n\n"
        f"Create up to {max_cards} high-quality cards from the excerpts below.\n"
        "Rules:\n"
        "- 'front' is a short question or cue (<= 120 characters).\n"
        "- 'back' is a concise answer (<= 400 characters).\n"
        "- One idea per card; prefer atomic facts/definitions.\n"
        "- Include 'source_page' (1-based page number from the [p.N] markers).\n"
        "- Use only information present in the excerpts.\n\n"
        f"EXCERPTS:\n{chunks_text}\n\n"
        "Return JSON matching the provided schema."
    )


# Front/back length caps (chars). Slightly above the prompt guidance so we keep
# good cards that run a little long rather than dropping them.
_FRONT_MAX = 160
_BACK_MAX = 600


def validate_flashcards(raw_cards: list[LLMFlashcard]) -> list[dict]:
    """Filter/normalize LLM flashcards: drop empties, dedupe near-identical fronts.

    - Drops cards with an empty front or back.
    - Truncates over-long front/back to the caps.
    - De-dupes by a normalized front (lowercased, whitespace-collapsed) so the
      model can't flood the deck with the same question twice.

    Returns dicts with keys front, back, source_page (0-based or None).
    """
    kept: list[dict] = []
    seen_fronts: set[str] = set()
    for c in raw_cards:
        front = (c.front or "").strip()
        back = (c.back or "").strip()
        if not front or not back:
            continue
        norm = " ".join(front.lower().split())
        if norm in seen_fronts:
            continue
        seen_fronts.add(norm)
        kept.append(
            {
                "front": front[:_FRONT_MAX],
                "back": back[:_BACK_MAX],
                "source_page": _normalize_page(c.source_page),
            }
        )
    return kept
