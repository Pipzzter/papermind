"""Tests for the embedding backfill (``app.services.ingestion.reembed``).

This is the migration path for every document ingested before the switch to
OpenAI embeddings: the ``a1c4e7b2f905`` migration NULLs their Gemini-era vectors
(vectors from different models are not comparable) and this backfill refills
them from the chunk text, which was never touched.

The embedder is stubbed throughout — these tests are about the batching,
resumability and failure containment, not about the vendor call.
"""

import pytest
import pytest_asyncio
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.models.user import User
from app.services.ingestion import reembed
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

pytestmark = pytest.mark.asyncio

#: Must match the Vector(1024) column the chunks table declares.
_DIM = 1024


class _StubEmbedder:
    """Records what it was asked to embed and returns deterministic vectors."""

    def __init__(self, fail_on_call: int | None = None):
        self.batches: list[list[str]] = []
        self.fail_on_call = fail_on_call

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.batches.append(list(texts))
        if self.fail_on_call is not None and len(self.batches) == self.fail_on_call:
            raise RuntimeError("provider exploded")
        # A distinct unit vector per text so rows are distinguishable.
        return [[1.0] + [0.0] * (_DIM - 1) for _ in texts]


@pytest_asyncio.fixture()
async def seeded(db_session: AsyncSession):
    """A document with 5 chunks, none of which have an embedding yet."""
    user = User(email="reembed@x.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()

    subject = Subject(name="S", slug="s", owner_id=user.id)
    db_session.add(subject)
    await db_session.flush()

    document = Document(
        filename="doc.pdf",
        file_path="/tmp/doc.pdf",
        subject_id=subject.id,
        owner_id=user.id,
    )
    db_session.add(document)
    await db_session.flush()

    for index in range(5):
        db_session.add(
            DocumentChunk(
                document_id=document.id,
                page_number=0,
                chunk_index=index,
                content=f"chunk text {index}",
                embedding=None,
            )
        )
    await db_session.commit()
    return document


def _factory(session: AsyncSession) -> async_sessionmaker:
    """A session factory that hands back the test's own session.

    The backfill opens (and closes) a session per batch; reusing the test session
    keeps every write inside the fixture's transaction so teardown truncates it.
    """

    class _Scoped:
        def __call__(self):
            return self

        async def __aenter__(self):
            return session

        async def __aexit__(self, *exc):
            return False

    return _Scoped()


async def test_counts_only_chunks_missing_a_vector(db_session, seeded):
    assert await reembed.count_missing_embeddings(db_session) == 5


async def test_backfill_embeds_every_missing_chunk(db_session, seeded, monkeypatch):
    stub = _StubEmbedder()
    monkeypatch.setattr(reembed, "get_embedder", lambda: stub)

    embedded = await reembed.backfill_missing_embeddings(
        session_factory=_factory(db_session)
    )

    assert embedded == 5
    assert await reembed.count_missing_embeddings(db_session) == 0
    # The chunk TEXT is what gets embedded — nothing needed re-uploading.
    assert stub.batches == [[f"chunk text {i}" for i in range(5)]]


async def test_backfill_batches_and_is_resumable(db_session, seeded, monkeypatch):
    """A bounded run leaves the rest for the next invocation.

    This is what makes an interrupted startup safe: only rows with a NULL
    embedding are ever selected, so re-running picks up exactly the remainder.
    """
    stub = _StubEmbedder()
    monkeypatch.setattr(reembed, "get_embedder", lambda: stub)

    first = await reembed.backfill_missing_embeddings(
        session_factory=_factory(db_session), batch_size=2, max_batches=1
    )
    assert first == 2
    assert await reembed.count_missing_embeddings(db_session) == 3

    rest = await reembed.backfill_missing_embeddings(
        session_factory=_factory(db_session), batch_size=2
    )
    assert rest == 3
    assert await reembed.count_missing_embeddings(db_session) == 0
    # No chunk was embedded twice.
    embedded_texts = [text for batch in stub.batches for text in batch]
    assert sorted(embedded_texts) == sorted(f"chunk text {i}" for i in range(5))


async def test_backfill_is_a_noop_when_nothing_is_missing(
    db_session, seeded, monkeypatch
):
    stub = _StubEmbedder()
    monkeypatch.setattr(reembed, "get_embedder", lambda: stub)

    await reembed.backfill_missing_embeddings(session_factory=_factory(db_session))
    stub.batches.clear()

    again = await reembed.backfill_missing_embeddings(
        session_factory=_factory(db_session)
    )
    assert again == 0
    assert stub.batches == []


async def test_failed_batch_stops_without_losing_rows(db_session, seeded, monkeypatch):
    """A provider failure must not spin forever on the same batch.

    The rows still match the ``embedding IS NULL`` filter after a failure, so
    continuing would re-select them endlessly. The run stops instead and the
    next invocation retries.
    """
    stub = _StubEmbedder(fail_on_call=1)
    monkeypatch.setattr(reembed, "get_embedder", lambda: stub)

    embedded = await reembed.backfill_missing_embeddings(
        session_factory=_factory(db_session), batch_size=2
    )

    assert embedded == 0
    assert len(stub.batches) == 1  # gave up rather than looping
    assert await reembed.count_missing_embeddings(db_session) == 5


async def test_written_vectors_have_the_column_dimension(
    db_session, seeded, monkeypatch
):
    """A dimension mismatch would be rejected by pgvector — assert we fit."""
    monkeypatch.setattr(reembed, "get_embedder", lambda: _StubEmbedder())

    await reembed.backfill_missing_embeddings(session_factory=_factory(db_session))

    chunk = (
        await db_session.execute(select(DocumentChunk).limit(1))
    ).scalar_one()
    assert len(list(chunk.embedding)) == _DIM
