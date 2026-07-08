"""Unit tests for the Gemini embedder — google-genai is fully mocked (no network)."""

import math

import pytest
from app.services.ingestion import embedder as emb


class _FakeEmbedding:
    def __init__(self, values):
        self.values = values


class _FakeResponse:
    def __init__(self, vectors):
        self.embeddings = [_FakeEmbedding(v) for v in vectors]


class _FakeModels:
    def __init__(self, recorder):
        self._rec = recorder

    def embed_content(self, *, model, contents, config):
        self._rec.append(
            {
                "model": model,
                "n": len(contents),
                "task_type": config.task_type,
                "dim": config.output_dimensionality,
            }
        )
        # One deliberately un-normalized vector per input.
        return _FakeResponse(
            [[float(i + 1)] * config.output_dimensionality for i in range(len(contents))]
        )


class _FakeClient:
    def __init__(self, recorder):
        self.models = _FakeModels(recorder)


@pytest.fixture()
def calls(monkeypatch):
    recorded: list[dict] = []
    monkeypatch.setattr(emb.genai, "Client", lambda api_key=None: _FakeClient(recorded))
    return recorded


def test_embed_batch_normalizes_and_tags_documents(calls):
    e = emb.GeminiEmbedder(model="gemini-embedding-001", dimension=8)
    vectors = e.embed_batch(["a", "b"], api_key="key")

    assert len(vectors) == 2
    assert all(len(v) == 8 for v in vectors)
    for v in vectors:  # L2-normalized to unit length
        assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-6)
    assert calls[0]["task_type"] == "RETRIEVAL_DOCUMENT"
    assert calls[0]["dim"] == 8


def test_embed_text_tags_query(calls):
    e = emb.GeminiEmbedder(dimension=4)
    v = e.embed_text("q", api_key="key")

    assert len(v) == 4
    assert calls[0]["task_type"] == "RETRIEVAL_QUERY"


def test_batches_requests_over_100(calls):
    e = emb.GeminiEmbedder(dimension=4)
    vectors = e.embed_batch([f"t{i}" for i in range(250)], api_key="key")

    assert len(vectors) == 250
    assert [c["n"] for c in calls] == [100, 100, 50]  # chunked at 100


def test_empty_texts_makes_no_call(calls):
    assert emb.GeminiEmbedder().embed_batch([], api_key="key") == []
    assert calls == []


def test_missing_api_key_raises():
    with pytest.raises(ValueError):
        emb.GeminiEmbedder().embed_text("q", api_key="")
