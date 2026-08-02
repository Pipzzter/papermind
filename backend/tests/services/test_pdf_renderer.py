"""PdfRenderer — the async offload wrappers and the render ETag (fixes-v5 #3/#6).

Rendering a page is a blocking C call that costs 1-3s at the default 200 DPI.
Called straight from an ``async def`` route it stalls the event loop, which also
stalls the 2s materials poll the document viewer depends on. These tests pin the
two things that make that fixable from a route: the ``*_async`` wrappers actually
leave the loop free, and an ETag can be computed WITHOUT doing the render.
"""

import asyncio
import threading

import pytest

from app.services.ingestion.pdf_renderer import PdfRenderer


@pytest.fixture()
def pdf_path(tmp_path):
    """A tiny real 2-page PDF written to disk."""
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    doc.new_page()
    doc.new_page()
    path = tmp_path / "sample.pdf"
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.mark.asyncio
async def test_render_page_to_bytes_async_returns_png(pdf_path):
    renderer = PdfRenderer(dpi=96)
    data = await renderer.render_page_to_bytes_async(pdf_path, 0)
    assert data.startswith(b"\x89PNG")


@pytest.mark.asyncio
async def test_get_page_count_async_matches_sync(pdf_path):
    renderer = PdfRenderer()
    assert await renderer.get_page_count_async(pdf_path) == 2
    assert renderer.get_page_count(pdf_path) == 2


@pytest.mark.asyncio
async def test_async_wrappers_run_off_the_event_loop(pdf_path):
    """The whole point: the blocking work must not execute on the loop thread."""
    renderer = PdfRenderer(dpi=96)
    loop_thread = threading.get_ident()
    seen: list[int] = []

    original = PdfRenderer.render_page_to_bytes

    def spy(self, path, page):
        seen.append(threading.get_ident())
        return original(self, path, page)

    PdfRenderer.render_page_to_bytes = spy
    try:
        await renderer.render_page_to_bytes_async(pdf_path, 0)
    finally:
        PdfRenderer.render_page_to_bytes = original

    assert seen and seen[0] != loop_thread


@pytest.mark.asyncio
async def test_async_render_keeps_the_loop_responsive(pdf_path):
    """A concurrent coroutine (e.g. the status poll) still gets scheduled."""
    renderer = PdfRenderer(dpi=200)
    ticks = 0

    async def ticker():
        nonlocal ticks
        for _ in range(50):
            ticks += 1
            await asyncio.sleep(0)

    await asyncio.gather(renderer.render_page_to_bytes_async(pdf_path, 0), ticker())
    assert ticks == 50


@pytest.mark.asyncio
async def test_async_wrapper_honours_a_subclass_override(pdf_path):
    """Delegating through ``self`` keeps subclasses/monkeypatches in play."""

    class Fake(PdfRenderer):
        def render_page_to_bytes(self, pdf_path: str, page_number: int) -> bytes:
            return b"stub"

    assert await Fake().render_page_to_bytes_async(pdf_path, 0) == b"stub"


def test_page_image_etag_is_stable_and_scoped(pdf_path):
    renderer = PdfRenderer(dpi=200)
    tag = renderer.page_image_etag(pdf_path, 0)

    # Quoted entity-tag, and deterministic for the same inputs.
    assert tag.startswith('"') and tag.endswith('"')
    assert renderer.page_image_etag(pdf_path, 0) == tag

    # Distinct per page and per DPI — a zoomed re-render must not reuse the
    # cached lower-resolution image.
    assert renderer.page_image_etag(pdf_path, 1) != tag
    assert PdfRenderer(dpi=300).page_image_etag(pdf_path, 0) != tag


def test_page_image_etag_changes_when_the_file_changes(pdf_path, tmp_path):
    fitz = pytest.importorskip("fitz")
    renderer = PdfRenderer()
    before = renderer.page_image_etag(pdf_path, 0)

    doc = fitz.open()
    for _ in range(3):
        doc.new_page()
    doc.save(pdf_path, incremental=False)
    doc.close()

    assert renderer.page_image_etag(pdf_path, 0) != before


def test_page_image_etag_on_a_missing_file_raises(tmp_path):
    with pytest.raises(OSError):
        PdfRenderer().page_image_etag(str(tmp_path / "nope.pdf"), 0)
