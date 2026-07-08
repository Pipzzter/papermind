"""Pipeline + queue + vision-chunker tests.

DB-backed tests use the real Postgres session (``db_session``) but stub the two
external boundaries — the Gemini vision call and the local embedder — so no real
APIs are hit. A tiny in-process PDF is generated with PyMuPDF for real rendering.
"""

import asyncio

import fitz  # PyMuPDF
import pytest
import pytest_asyncio
from app.models.document import Document, IngestionStatus
from app.models.document_chunk import DocumentChunk
from app.models.subject import Subject
from app.models.user import User
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.vision_chunker import (
    ChunkData,
    ChunkExtractionError,
    PageChunks,
    parse_page_chunks,
)
from sqlalchemy import func, select

# Monotonic counter so each created user/subject gets a globally-unique email
# and slug within a run (tables are truncated between tests, but a single test
# may create several).
_UNIQ = iter(range(1, 1_000_000))


def _write_pdf(path, pages: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {i + 1} content")
    doc.save(str(path))
    doc.close()


class _StubEmbedder:
    """Returns a fixed 1024-dim vector per text; records batch sizes."""

    def __init__(self) -> None:
        self.batch_calls: list[int] = []

    def embed_batch(self, texts, api_key=None):
        self.batch_calls.append(len(texts))
        return [[0.0] * 1024 for _ in texts]


class _StubChunker:
    """Returns one chunk per page; can be told to fail specific pages.

    ``concurrency_probe`` records the number of simultaneously in-flight calls so
    tests can assert the semaphore bounds parallelism.
    """

    def __init__(self, fail_pages=None, delay: float = 0.0):
        self.fail_pages = set(fail_pages or [])
        self.delay = delay
        self.calls: list[int] = []
        self._inflight = 0
        self.max_inflight = 0

    async def extract_chunks(self, page_image: bytes, page_number: int) -> PageChunks:
        self._inflight += 1
        self.max_inflight = max(self.max_inflight, self._inflight)
        try:
            self.calls.append(page_number)
            if self.delay:
                await asyncio.sleep(self.delay)
            if page_number in self.fail_pages:
                raise ChunkExtractionError(f"page {page_number} boom")
            return PageChunks(
                page_number=page_number,
                chunks=[
                    ChunkData(
                        content=f"content of page {page_number}",
                        keywords=["kw", f"p{page_number}"],
                    )
                ],
            )
        finally:
            self._inflight -= 1


async def _make_pending_document(db_session, tmp_path, pages: int) -> Document:
    n = next(_UNIQ)
    user = User(email=f"p{n}@e.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()
    subject = Subject(name="S", slug=f"s-{n}", owner_id=user.id)
    db_session.add(subject)
    await db_session.flush()

    pdf_path = tmp_path / "doc.pdf"
    _write_pdf(pdf_path, pages)

    doc = Document(
        subject_id=subject.id,
        filename="doc.pdf",
        file_path=str(pdf_path),
        total_pages=pages,
        page_count=pages,
        owner_id=user.id,
        status=IngestionStatus.PENDING,
    )
    db_session.add(doc)
    await db_session.commit()
    return doc


@pytest_asyncio.fixture()
async def make_document(db_session, tmp_path):
    async def _factory(pages: int) -> Document:
        return await _make_pending_document(db_session, tmp_path, pages)

    return _factory


@pytest_asyncio.fixture()
async def test_session_factory(db_engine):
    """A session factory bound to the *test* DB.

    The app-level ``async_session_factory`` points at the configured
    ``DATABASE_URL`` (not the uniquely-named test DB), so anything that would use
    it in production must be given this test-bound factory instead.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


# --- Pure unit: JSON parsing hardening --------------------------------------


def test_parse_plain_json():
    raw = '{"page_number": 0, "chunks": [{"content": "hi", "keywords": []}]}'
    result = parse_page_chunks(raw, 0)
    assert result.chunks[0].content == "hi"


def test_parse_strips_code_fences():
    raw = '```json\n{"page_number": 1, "chunks": []}\n```'
    result = parse_page_chunks(raw, 1)
    assert result.page_number == 1
    assert result.chunks == []


def test_parse_tolerates_trailing_prose():
    raw = 'Here is the JSON:\n{"page_number": 2, "chunks": []}\nHope that helps!'
    result = parse_page_chunks(raw, 2)
    assert result.page_number == 2


def test_parse_unparseable_raises():
    from app.services.ingestion.vision_chunker import TransientVisionError

    with pytest.raises(TransientVisionError):
        parse_page_chunks("not json at all", 0)


# --- DB-backed pipeline behavior --------------------------------------------


@pytest.mark.asyncio
async def test_happy_path_completes(db_session, make_document):
    doc = await make_document(3)
    embedder = _StubEmbedder()
    chunker = _StubChunker()
    pipeline = IngestionPipeline(chunker=chunker, embedder=embedder, concurrency=4)

    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.COMPLETED
    assert result.pages_processed == 3
    assert result.chunks_inserted == 3
    assert result.error_message is None

    await db_session.refresh(doc)
    assert doc.status == IngestionStatus.COMPLETED
    assert doc.pages_processed == 3
    assert doc.ingested_at is not None

    count = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id
            )
        )
    ).scalar()
    assert count == 3

    # search_vector was populated in the INSERT (not left NULL).
    null_vectors = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id,
                DocumentChunk.search_vector.is_(None),
            )
        )
    ).scalar()
    assert null_vectors == 0


@pytest.mark.asyncio
async def test_one_page_failure_completes_with_warning(db_session, make_document):
    # 1 of 5 pages fails = 20% which is NOT > 20% -> still completes.
    doc = await make_document(5)
    pipeline = IngestionPipeline(
        chunker=_StubChunker(fail_pages={2}), embedder=_StubEmbedder()
    )

    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.COMPLETED
    assert result.failed_pages == [2]
    assert "warning" in (result.error_message or "").lower()

    await db_session.refresh(doc)
    assert doc.status == IngestionStatus.COMPLETED
    assert doc.error_message is not None
    # 4 good pages -> 4 chunks retained.
    count = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id
            )
        )
    ).scalar()
    assert count == 4


@pytest.mark.asyncio
async def test_majority_failure_marks_failed_and_cleans_chunks(
    db_session, make_document
):
    # 3 of 4 pages fail (75% > 20%) -> failed, chunks deleted.
    doc = await make_document(4)
    pipeline = IngestionPipeline(
        chunker=_StubChunker(fail_pages={0, 1, 2}), embedder=_StubEmbedder()
    )

    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.FAILED
    assert set(result.failed_pages) == {0, 1, 2}

    await db_session.refresh(doc)
    assert doc.status == IngestionStatus.FAILED
    assert "failed" in doc.error_message.lower()
    assert doc.ingested_at is not None

    # All chunks cleaned up (atomicity), but the PDF stays on disk.
    count = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id
            )
        )
    ).scalar()
    assert count == 0
    from pathlib import Path

    assert Path(doc.file_path).exists()


@pytest.mark.asyncio
async def test_progress_commits_observed_mid_run(
    db_session, make_document, test_session_factory
):
    """A separate session can observe pages_processed climbing mid-ingestion."""
    doc = await make_document(4)
    doc_id = doc.id

    observed: list[int] = []

    class _WatchingChunker(_StubChunker):
        async def extract_chunks(self, page_image, page_number):
            res = await super().extract_chunks(page_image, page_number)
            # After each page's chunks are inserted+committed, read progress from
            # a fresh (test-bound) session to prove commits are visible mid-run.
            async with test_session_factory() as s:
                d = await s.get(Document, doc_id)
                observed.append(d.pages_processed)
            return res

    pipeline = IngestionPipeline(
        chunker=_WatchingChunker(), embedder=_StubEmbedder(), concurrency=1
    )
    await pipeline.ingest_document(db_session, doc_id)

    # With concurrency=1 progress is monotonic and climbs across the run.
    assert observed == sorted(observed)
    assert max(observed) >= 3


@pytest.mark.asyncio
async def test_concurrency_respects_semaphore(db_session, make_document):
    doc = await make_document(6)
    chunker = _StubChunker(delay=0.05)
    pipeline = IngestionPipeline(chunker=chunker, embedder=_StubEmbedder(), concurrency=2)

    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.COMPLETED
    # All 6 pages were processed exactly once...
    assert sorted(chunker.calls) == [0, 1, 2, 3, 4, 5]
    # ...but never more than `concurrency` (2) vision calls in flight at once.
    assert chunker.max_inflight <= 2


@pytest.mark.asyncio
async def test_two_documents_both_complete(db_session, tmp_path):
    """Two documents ingested (sequentially per shared session) both complete."""
    doc1 = await _make_pending_document(db_session, tmp_path / "a", pages=2)
    doc2 = await _make_pending_document(db_session, tmp_path / "b", pages=3)

    pipeline = IngestionPipeline(chunker=_StubChunker(), embedder=_StubEmbedder())
    r1 = await pipeline.ingest_document(db_session, doc1.id)
    r2 = await pipeline.ingest_document(db_session, doc2.id)

    assert r1.status == IngestionStatus.COMPLETED
    assert r2.status == IngestionStatus.COMPLETED
    assert r1.chunks_inserted == 2
    assert r2.chunks_inserted == 3


# --- Multi-format: text / markdown strategy (no PyMuPDF, no Gemini vision) ----


async def _make_pending_text_document(
    db_session, tmp_path, *, content: bytes, ext: str, file_type: str
) -> Document:
    from app.models.document import FileType as _FT  # noqa: F401 (keeps import local)

    n = next(_UNIQ)
    user = User(email=f"t{n}@e.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()
    subject = Subject(name="S", slug=f"s-txt-{n}", owner_id=user.id)
    db_session.add(subject)
    await db_session.flush()

    path = tmp_path / f"doc{ext}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)

    doc = Document(
        subject_id=subject.id,
        filename=f"doc{ext}",
        file_path=str(path),
        file_type=file_type,
        total_pages=1,
        page_count=1,
        owner_id=user.id,
        status=IngestionStatus.PENDING,
    )
    db_session.add(doc)
    await db_session.commit()
    return doc


@pytest.mark.asyncio
async def test_markdown_ingests_to_chunks_page_zero(db_session, tmp_path):
    """A markdown doc chunks by heading, embeds directly, all chunks at page 0."""
    from app.models.document import FileType
    from app.services.ingestion.strategies import RawFileRenderer, TextChunker

    md = (
        b"# Introduction\n\nThis is the intro paragraph.\n\n"
        b"## Details\n\nSome detailed content here.\n"
    )
    doc = await _make_pending_text_document(
        db_session, tmp_path, content=md, ext=".md", file_type=FileType.MARKDOWN
    )

    pipeline = IngestionPipeline(
        renderer=RawFileRenderer(),
        chunker=TextChunker(FileType.MARKDOWN),
        embedder=_StubEmbedder(),
    )
    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.COMPLETED
    assert result.total_pages == 1
    assert result.chunks_inserted >= 2

    rows = (
        await db_session.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        )
    ).scalars().all()
    assert len(rows) >= 2
    # Non-paginated => every chunk is page 0 (DECISIONS D7), typed 'text'.
    assert all(c.page_number == 0 for c in rows)
    assert all(c.chunk_type == "text" for c in rows)
    # Heading structure preserved as section_title.
    assert {"Introduction", "Details"} <= {c.section_title for c in rows if c.section_title}
    # search_vector populated in the INSERT.
    null_vectors = (
        await db_session.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.document_id == doc.id,
                DocumentChunk.search_vector.is_(None),
            )
        )
    ).scalar()
    assert null_vectors == 0


@pytest.mark.asyncio
async def test_plain_text_ingests_to_chunks_page_zero(db_session, tmp_path):
    """A .txt doc ingests to page-0 chunks with no section titles."""
    from app.models.document import FileType
    from app.services.ingestion.strategies import RawFileRenderer, TextChunker

    txt = b"First paragraph of notes.\n\nSecond paragraph with more detail.\n"
    doc = await _make_pending_text_document(
        db_session, tmp_path, content=txt, ext=".txt", file_type=FileType.TEXT
    )

    pipeline = IngestionPipeline(
        renderer=RawFileRenderer(),
        chunker=TextChunker(FileType.TEXT),
        embedder=_StubEmbedder(),
    )
    result = await pipeline.ingest_document(db_session, doc.id)

    assert result.status == IngestionStatus.COMPLETED
    rows = (
        await db_session.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        )
    ).scalars().all()
    assert len(rows) >= 1
    assert all(c.page_number == 0 for c in rows)


def test_build_pipeline_for_selects_strategy():
    """The factory wires the right renderer/chunker per file_type (unit, no DB)."""
    from app.models.document import FileType
    from app.services.ingestion.pdf_renderer import PdfRenderer
    from app.services.ingestion.strategies import (
        RawFileRenderer,
        TextChunker,
        build_pipeline_for,
    )
    from app.services.ingestion.vision_chunker import VisionChunker

    pdf = build_pipeline_for(FileType.PDF, api_key="k", embedder=object())
    assert isinstance(pdf.renderer, PdfRenderer)
    assert isinstance(pdf.chunker, VisionChunker)

    text = build_pipeline_for(FileType.TEXT, api_key=None, embedder=object())
    assert isinstance(text.renderer, RawFileRenderer)
    assert isinstance(text.chunker, TextChunker)

    image = build_pipeline_for(
        FileType.IMAGE, api_key="k", file_path="/x/scan.webp", embedder=object()
    )
    assert isinstance(image.renderer, RawFileRenderer)
    assert isinstance(image.chunker, VisionChunker)
    assert image.chunker.mime_type == "image/webp"


# --- Queue: startup recovery -------------------------------------------------


@pytest.mark.asyncio
async def test_startup_recovery_marks_stuck_docs_failed(
    db_session, test_session_factory
):
    from app.services.ingestion.queue import (
        RESTART_INTERRUPT_MESSAGE,
        IngestionQueue,
    )

    user = User(email="rec@e.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()
    subject = Subject(name="S", slug="s-rec", owner_id=user.id)
    db_session.add(subject)
    await db_session.flush()

    stuck_pending = Document(
        subject_id=subject.id, filename="a.pdf", file_path="/tmp/a.pdf",
        total_pages=1, owner_id=user.id, status=IngestionStatus.PENDING,
    )
    stuck_processing = Document(
        subject_id=subject.id, filename="b.pdf", file_path="/tmp/b.pdf",
        total_pages=1, owner_id=user.id, status=IngestionStatus.PROCESSING,
    )
    done = Document(
        subject_id=subject.id, filename="c.pdf", file_path="/tmp/c.pdf",
        total_pages=1, owner_id=user.id, status=IngestionStatus.COMPLETED,
    )
    db_session.add_all([stuck_pending, stuck_processing, done])
    await db_session.commit()
    ids = (stuck_pending.id, stuck_processing.id, done.id)

    # Recovery uses its own sessions via the injected (test-bound) factory.
    queue = IngestionQueue(num_workers=1, session_factory=test_session_factory)
    await queue._recover_interrupted()

    async with test_session_factory() as s:
        p = await s.get(Document, ids[0])
        pr = await s.get(Document, ids[1])
        d = await s.get(Document, ids[2])
        assert p.status == IngestionStatus.FAILED
        assert p.error_message == RESTART_INTERRUPT_MESSAGE
        assert pr.status == IngestionStatus.FAILED
        assert pr.error_message == RESTART_INTERRUPT_MESSAGE
        # A completed doc is left untouched.
        assert d.status == IngestionStatus.COMPLETED


@pytest.mark.asyncio
async def test_enqueue_raises_when_not_running():
    from app.services.ingestion.queue import IngestionQueue

    queue = IngestionQueue(num_workers=1)
    with pytest.raises(RuntimeError):
        await queue.enqueue(1)
