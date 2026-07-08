"""Unit tests for chunk-sampling spread + MCQ grading (pure functions)."""

from app.services.study.grading import grade_mcq
from app.services.study.scope import ScopeChunk, sample_chunks_spread


def _chunk(doc_id: int, page: int, idx: int) -> ScopeChunk:
    return ScopeChunk(
        chunk_id=doc_id * 10000 + page * 100 + idx,
        document_id=doc_id,
        filename=f"doc{doc_id}.pdf",
        page_number=page,
        chunk_index=idx,
        section_title=None,
        content=f"content d{doc_id} p{page} c{idx}",
    )


# --------------------------------------------------------------------------- #
# sample_chunks_spread
# --------------------------------------------------------------------------- #
def test_sampling_returns_all_when_fewer_than_budget():
    chunks = [_chunk(1, p, 0) for p in range(5)]
    out = sample_chunks_spread(chunks, 10)
    assert len(out) == 5
    assert out == chunks  # preserved reading order


def test_sampling_respects_budget():
    chunks = [_chunk(1, p, 0) for p in range(100)]
    out = sample_chunks_spread(chunks, 10)
    assert len(out) == 10


def test_sampling_empty_or_nonpositive_budget():
    assert sample_chunks_spread([], 5) == []
    chunks = [_chunk(1, p, 0) for p in range(10)]
    assert sample_chunks_spread(chunks, 0) == []
    assert sample_chunks_spread(chunks, -3) == []


def test_sampling_spreads_across_pages_not_just_first_n():
    # 50 pages in one document; a spread sample must reach the later pages.
    chunks = [_chunk(1, p, 0) for p in range(50)]
    out = sample_chunks_spread(chunks, 10)
    pages = [c.page_number for c in out]
    # First and last pages are always included by the even-stride sampler.
    assert pages[0] == 0
    assert pages[-1] == 49
    # And it is genuinely spread (covers the back half), not clustered up front.
    assert max(pages) - min(pages) >= 40


def test_sampling_spreads_across_documents():
    # Three documents, 20 chunks each. Every document should be represented.
    chunks = []
    for doc in (1, 2, 3):
        chunks.extend(_chunk(doc, p, 0) for p in range(20))
    out = sample_chunks_spread(chunks, 9)
    docs_covered = {c.document_id for c in out}
    assert docs_covered == {1, 2, 3}
    assert len(out) == 9


def test_sampling_result_is_in_reading_order():
    chunks = []
    for doc in (2, 1):  # deliberately out of order input by doc
        chunks.extend(_chunk(doc, p, 0) for p in range(30))
    out = sample_chunks_spread(chunks, 12)
    keys = [(c.document_id, c.page_number, c.chunk_index) for c in out]
    assert keys == sorted(keys)


def test_sampling_is_deterministic():
    chunks = [_chunk(1, p, 0) for p in range(40)]
    a = sample_chunks_spread(chunks, 7)
    b = sample_chunks_spread(chunks, 7)
    assert [c.chunk_id for c in a] == [c.chunk_id for c in b]


# --------------------------------------------------------------------------- #
# MCQ local grading
# --------------------------------------------------------------------------- #
def test_mcq_exact_match_is_correct():
    assert grade_mcq("Paris", "Paris").is_correct is True


def test_mcq_is_case_and_whitespace_insensitive():
    assert grade_mcq("  paris ", "Paris").is_correct is True
    assert grade_mcq("PARIS", "paris").is_correct is True


def test_mcq_wrong_answer_is_incorrect():
    assert grade_mcq("London", "Paris").is_correct is False


def test_mcq_empty_answer_is_incorrect():
    assert grade_mcq(None, "Paris").is_correct is False
    assert grade_mcq("", "Paris").is_correct is False


def test_mcq_feedback_is_none():
    # MCQ feedback is the stored explanation (added by the router), not here.
    assert grade_mcq("Paris", "Paris").feedback is None
