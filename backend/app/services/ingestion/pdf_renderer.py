"""
PDF Renderer
=============
Renders PDF pages to PNG images using PyMuPDF for vision-based chunking.

Every render here is a **blocking C call** (``fitz.open`` + ``get_pixmap`` +
``tobytes``): an A4 page at the default 200 DPI is ~1654x2339 and costs 1-3s of
pure CPU. Calling the sync methods straight from an ``async def`` request handler
stalls the whole event loop — which is exactly what made the document viewer feel
dead while the materials poll (every 2s) queued up behind it.

So the sync methods stay the canonical implementation (the ingestion pipeline and
the page-chat agent already wrap them in ``asyncio.to_thread``) and each one gets
an ``*_async`` sibling that does the offload for callers that would otherwise
forget. The async wrappers delegate through ``self`` so subclasses and test
monkeypatches of the sync method are still honoured.
"""

import asyncio
import hashlib
import logging
import os

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


class PdfRenderer:
    """Renders PDF pages as PNG images for Gemini vision processing."""

    def __init__(self, dpi: int = 200):
        self.dpi = dpi
        self.zoom = dpi / 72  # 72 is default PDF DPI

    def get_page_count(self, pdf_path: str) -> int:
        """Get total number of pages in a PDF."""
        doc = fitz.open(pdf_path)
        count = len(doc)
        doc.close()
        return count

    def render_page_to_bytes(self, pdf_path: str, page_number: int) -> bytes:
        """
        Render a single PDF page to PNG bytes.

        Args:
            pdf_path: Path to the PDF file
            page_number: 0-based page index

        Returns:
            PNG image bytes
        """
        doc = fitz.open(pdf_path)
        if page_number >= len(doc):
            doc.close()
            raise ValueError(f"Page {page_number} does not exist in PDF with {len(doc)} pages")

        page = doc[page_number]
        mat = fitz.Matrix(self.zoom, self.zoom)
        pix = page.get_pixmap(matrix=mat)
        img_bytes = pix.tobytes("png")
        doc.close()

        logger.debug("Rendered page %d of %s (%d bytes)", page_number, pdf_path, len(img_bytes))
        return img_bytes

    async def get_page_count_async(self, pdf_path: str) -> int:
        """``get_page_count`` off the event loop (opening a PDF blocks)."""
        return await asyncio.to_thread(self.get_page_count, pdf_path)

    async def render_page_to_bytes_async(
        self, pdf_path: str, page_number: int
    ) -> bytes:
        """``render_page_to_bytes`` off the event loop.

        This is what an ``async def`` route should call. The rasterisation of a
        single 200-DPI page is 1-3s of blocking CPU; awaiting it here keeps the
        loop free to serve the concurrent status polls the viewer depends on.
        """
        return await asyncio.to_thread(self.render_page_to_bytes, pdf_path, page_number)

    def page_image_etag(self, pdf_path: str, page_number: int) -> str:
        """A strong ETag for one rendered page, computed WITHOUT rendering it.

        The output of a render is a pure function of (file bytes, page, dpi), so
        the source file's identity (path + size + mtime_ns) plus the two render
        parameters fully determine it. That lets a route answer a conditional
        request in microseconds instead of spending seconds re-rasterising a page
        the browser already has.

        Returns a quoted token (RFC 7232 ``entity-tag``). Raises ``OSError`` if
        the file is gone — callers should let that surface as the usual 404.
        """
        st = os.stat(pdf_path)
        material = (
            f"{os.path.abspath(pdf_path)}|{st.st_size}|{st.st_mtime_ns}"
            f"|{page_number}|{self.dpi}"
        )
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
        return f'"{digest}"'

    def render_all_pages(self, pdf_path: str) -> list[bytes]:
        """Render all pages of a PDF to PNG bytes."""
        doc = fitz.open(pdf_path)
        images = []
        for i in range(len(doc)):
            page = doc[i]
            mat = fitz.Matrix(self.zoom, self.zoom)
            pix = page.get_pixmap(matrix=mat)
            images.append(pix.tobytes("png"))
        doc.close()

        logger.info("Rendered %d pages from %s", len(images), pdf_path)
        return images

