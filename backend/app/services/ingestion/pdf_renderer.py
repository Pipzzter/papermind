"""
PDF Renderer
=============
Renders PDF pages to PNG images using PyMuPDF for vision-based chunking.
"""

import logging
from pathlib import Path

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

