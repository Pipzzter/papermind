"""Unit tests for the OpenAI embedder — the ``openai`` SDK is fully mocked.

Embeddings are the one AI surface that is *not* provider-selectable: every vector
in ``document_chunks`` must come from one model to be comparable, so the embedder
always runs on the server's ``OPENAI_API_KEY``. These tests therefore never pass
an api_key to ``embed_batch``/``embed_text`` (there is no such argument) and stub
the server key through settings.
"""

import math
from types import SimpleNamespace

import pytest
import tenacity
from app.services.ingestion import embedder as emb


def _raw_vector(index: int, dim: int) -> list[float]:
    """A deliberately non-unit vector that stays distinguishable after L2 norm.

    ``[index + 1, 1, 1, ...]`` has a norm != 1 for every index (so normalization
    is observable) and its first component grows with the index (so input order
    is observable even after normalization).
    """
    return [float(index + 1)] + [1.0] * (dim - 1)


class _FakeItem:
    """One element of ``response.data`` (mirrors the SDK's shape)."""

    def __init__(self, index: int, embedding: list[float]):
        self.index = index
        self.embedding = embedding


class _FakeResponse:
    def __init__(self, items):
        self.data = items


class _FakeEmbeddings:
    def __init__(self, recorder, *, reverse: bool = False, fail_times: int = 0):
        self._rec = recorder
        self._reverse = reverse
        self._fail_times = fail_times

    def create(self, *, model, input, dimensions):
        self._rec.append({"model": model, "n": len(input), "dim": dimensions})
        if len(self._rec) <= self._fail_times:
            raise RuntimeError("503 service unavailable")
        items = [_FakeItem(i, _raw_vector(i, dimensions)) for i in range(len(input))]
        # ``reverse`` returns items out of index order to exercise the sort.
        return _FakeResponse(list(reversed(items)) if self._reverse else items)


class _FakeOpenAI:
    def __init__(self, recorder, **kwargs):
        self.embeddings = _FakeEmbeddings(recorder, **kwargs)


def _patch_sdk(monkeypatch, recorder, **kwargs) -> None:
    monkeypatch.setattr(
        emb, "OpenAI", lambda api_key=None: _FakeOpenAI(recorder, **kwargs)
    )


@pytest.fixture()
def calls(monkeypatch):
    """Patch ``OpenAI`` in the embedder module; return the recorded requests."""
    recorded: list[dict] = []
    _patch_sdk(monkeypatch, recorded)
    return recorded


@pytest.fixture()
def keyless(monkeypatch):
    """Settings with no server OpenAI key, to exercise the missing-key guard."""
    real = emb.get_settings()
    monkeypatch.setattr(
        emb,
        "get_settings",
        lambda: SimpleNamespace(
            embedding_model=real.embedding_model,
            embedding_dimension=real.embedding_dimension,
            openai_api_key=None,
        ),
    )


def _norm(vector: list[float]) -> float:
    return math.sqrt(sum(x * x for x in vector))


def test_embed_batch_normalizes_and_sends_dimensions(calls):
    e = emb.OpenAIEmbedder(model="text-embedding-3-large", dimension=8, api_key="k")
    vectors = e.embed_batch(["a", "b"])

    assert len(vectors) == 2
    assert all(len(v) == 8 for v in vectors)
    # The raw vectors are not unit length; the embedder normalizes them, which is
    # what makes cosine distance in pgvector meaningful.
    assert _norm(_raw_vector(0, 8)) != pytest.approx(1.0)
    for v in vectors:
        assert _norm(v) == pytest.approx(1.0)
    # Matryoshka truncation is requested explicitly, not assumed.
    assert calls[0]["dim"] == 8
    assert calls[0]["model"] == "text-embedding-3-large"


def test_embed_text_returns_one_vector(calls):
    e = emb.OpenAIEmbedder(dimension=4, api_key="k")
    v = e.embed_text("q")

    assert len(v) == 4
    assert calls == [{"model": e.model, "n": 1, "dim": 4}]


def test_results_are_reordered_by_index(monkeypatch):
    """A response returned out of order still maps back to input order."""
    _patch_sdk(monkeypatch, [], reverse=True)

    vectors = emb.OpenAIEmbedder(dimension=4, api_key="k").embed_batch(
        ["first", "second", "third"]
    )

    assert len(vectors) == 3
    # First components ascend only if the items were sorted back into input
    # order; the fake handed them over reversed.
    assert vectors[0][0] < vectors[1][0] < vectors[2][0]


def test_batches_requests_over_100(calls):
    e = emb.OpenAIEmbedder(dimension=4, api_key="k")
    vectors = e.embed_batch([f"t{i}" for i in range(250)])

    assert len(vectors) == 250
    assert [c["n"] for c in calls] == [100, 100, 50]  # chunked at 100


def test_empty_texts_makes_no_call(calls):
    assert emb.OpenAIEmbedder(api_key="k").embed_batch([]) == []
    assert calls == []


def test_missing_server_key_raises(keyless):
    """No ``OPENAI_API_KEY`` => a clear ValueError, not an SDK error later."""
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        emb.OpenAIEmbedder().embed_text("q")


def test_transient_failure_is_retried(monkeypatch):
    """``_embed_call`` retries a flaky request instead of failing the ingest.

    The real policy waits exponentially, so the wait is swapped for ``wait_none``
    — what matters is that another attempt happens, not how long it sleeps.
    """
    monkeypatch.setattr(emb._embed_call.retry, "wait", tenacity.wait_none())
    recorded: list[dict] = []
    _patch_sdk(monkeypatch, recorded, fail_times=2)

    vector = emb.OpenAIEmbedder(dimension=4, api_key="k").embed_text("q")

    assert len(recorded) == 3  # two failures, then a success
    assert _norm(vector) == pytest.approx(1.0)


def test_persistent_failure_reraises(monkeypatch):
    """After the attempt budget the original error surfaces (``reraise=True``)."""
    monkeypatch.setattr(emb._embed_call.retry, "wait", tenacity.wait_none())
    recorded: list[dict] = []
    _patch_sdk(monkeypatch, recorded, fail_times=99)

    with pytest.raises(RuntimeError, match="503"):
        emb.OpenAIEmbedder(dimension=4, api_key="k").embed_text("q")

    assert len(recorded) == 3  # stop_after_attempt(3)


def test_get_embedder_is_cached():
    """The pipeline and retriever share one embedder (it is stateless)."""
    assert emb.get_embedder() is emb.get_embedder()
