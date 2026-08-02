"""
Per-format ingestion strategies (Session 3 multi-format support — DECISIONS D7)
================================================================================
The PDF path is unchanged (PyMuPDF render -> vision model per page). Two new
formats plug into the already-parameterized ``IngestionPipeline(renderer=,
chunker=)`` WITHOUT touching its page loop:

- **text / markdown** — no rendering, no vision. ``RawFileRenderer`` treats the
  whole file as a single unit (page 0); ``TextChunker`` decodes the UTF-8 bytes
  and splits them into ``ChunkData`` (markdown by ATX headings, plain text by
  size-bounded paragraphs). Chunks are embedded straight through by the pipeline.
- **image** — no rendering. ``RawFileRenderer`` feeds the raw image bytes to a
  ``VisionChunker`` configured with the image's real MIME type (page 0).

``build_pipeline_for(file_type, ...)`` selects the strategy and is called by the
ingestion queue once it knows the document's ``file_type``. Because a non-PDF doc
is a single unit, ``total_pages == 1`` and every chunk gets ``page_number == 0``;
the pipeline's >20% page-failure rule then means a 1-unit doc fails wholesale if
its only unit fails (acceptable — see DECISIONS D7).
"""

import re
from pathlib import Path
from typing import Optional

from app.models.document import FileType
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.ingestion.vision_chunker import (
    ChunkData,
    PageChunks,
    VisionChunker,
)

#: Target upper bound (characters) for a single text/markdown chunk before it is
#: split further. Keeps chunks small enough to embed well without shredding prose.
DEFAULT_MAX_CHUNK_CHARS = 2000

#: Uploaded-image extension -> MIME type handed to the vision model.
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

# ATX heading (``# Title`` .. ``###### Title``), tolerating a trailing ``#`` run.
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
# Blank-line paragraph separator (a line that is empty or whitespace-only).
_PARA_SPLIT_RE = re.compile(r"\n[ \t]*\n")


def image_mime_for_path(file_path: str) -> str:
    """Map a stored image path's extension to its MIME type (defaults png)."""
    return _IMAGE_MIME.get(Path(file_path).suffix.lower(), "image/png")


class RawFileRenderer:
    """A "renderer" for single-unit (non-paginated) formats — text & images.

    Duck-types the ``PdfRenderer`` surface the pipeline uses (``get_page_count``
    + ``render_page_to_bytes``) so it drops straight into
    ``IngestionPipeline(renderer=)``. The document is treated as ONE unit:
    ``get_page_count`` always returns 1, and ``render_page_to_bytes`` returns the
    file's raw bytes for page 0 (the pipeline offloads this call to a thread).
    """

    def get_page_count(self, file_path: str) -> int:
        return 1

    def render_page_to_bytes(self, file_path: str, page_number: int = 0) -> bytes:
        with open(file_path, "rb") as fh:
            return fh.read()


def _hard_split(text: str, max_chars: int) -> list[str]:
    """Split a single oversized block into ``<= max_chars`` pieces.

    Prefers to break on the last newline/space before the limit; falls back to a
    hard character cut when there is no reasonable boundary.
    """
    pieces: list[str] = []
    remaining = text.strip()
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        cut = max(window.rfind("\n"), window.rfind(" "))
        if cut < max_chars // 2:
            cut = max_chars  # no good boundary — hard cut
        pieces.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        pieces.append(remaining)
    return [p for p in pieces if p]


def _pack_paragraphs(text: str, max_chars: int) -> list[str]:
    """Group blank-line-separated paragraphs into ``<= max_chars`` blocks."""
    paragraphs = [p.strip() for p in _PARA_SPLIT_RE.split(text) if p.strip()]
    blocks: list[str] = []
    buf = ""
    for para in paragraphs:
        for piece in (_hard_split(para, max_chars) if len(para) > max_chars else [para]):
            if buf and len(buf) + len(piece) + 2 > max_chars:
                blocks.append(buf)
                buf = piece
            else:
                buf = f"{buf}\n\n{piece}" if buf else piece
    if buf:
        blocks.append(buf)
    return blocks


def _chunk_plain_text(text: str, max_chars: int) -> list[ChunkData]:
    """Chunk plain text by size-bounded paragraphs (no section titles)."""
    return [
        ChunkData(content=block, chunk_type="text", keywords=[])
        for block in _pack_paragraphs(text, max_chars)
    ]


def _chunk_markdown(text: str, max_chars: int) -> list[ChunkData]:
    """Chunk markdown, keeping the nearest ATX heading as each chunk's title.

    The document is partitioned into sections at heading boundaries; each
    section's body retains its heading line (so a chunk is self-describing) and
    is further packed by paragraph/size, all sharing the section title.
    """
    sections: list[tuple[Optional[str], str]] = []
    current_title: Optional[str] = None
    current_lines: list[str] = []

    def _flush() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_title, body))

    for line in text.splitlines():
        match = _HEADING_RE.match(line)
        if match:
            _flush()
            current_title = match.group(2).strip()
            current_lines = [line]
        else:
            current_lines.append(line)
    _flush()

    if not sections:
        # Empty/whitespace-only document.
        return []

    chunks: list[ChunkData] = []
    for title, body in sections:
        for block in _pack_paragraphs(body, max_chars):
            chunks.append(
                ChunkData(
                    content=block,
                    chunk_type="text",
                    section_title=title,
                    keywords=[],
                )
            )
    return chunks


class TextChunker:
    """Splits a text/markdown document into embeddable chunks (no LLM call).

    Duck-types ``VisionChunker.extract_chunks(data, page_number)`` so it drops
    into ``IngestionPipeline(chunker=)``. ``data`` is the raw file bytes (from
    ``RawFileRenderer``); they are decoded as UTF-8 (upload already validated
    decodability) and split by headings (markdown) or paragraphs (plain text).
    """

    def __init__(
        self, file_type: str, *, max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS
    ) -> None:
        self.file_type = file_type
        self.max_chunk_chars = max_chunk_chars

    async def extract_chunks(self, data: bytes, page_number: int) -> PageChunks:
        text = data.decode("utf-8", errors="replace")
        if self.file_type == FileType.MARKDOWN:
            chunks = _chunk_markdown(text, self.max_chunk_chars)
        else:
            chunks = _chunk_plain_text(text, self.max_chunk_chars)
        return PageChunks(page_number=page_number, chunks=chunks)


def build_pipeline_for(
    file_type: str,
    *,
    api_key: Optional[str] = None,
    provider: Optional[str] = None,
    concurrency: int = 4,
    embedder=None,
    file_path: Optional[str] = None,
) -> IngestionPipeline:
    """Return an ``IngestionPipeline`` wired for ``file_type`` (DECISIONS D7).

    - ``pdf``            -> default pipeline (PyMuPDF render + vision model).
    - ``image``          -> raw bytes + ``VisionChunker`` at the image's MIME.
    - ``text``/``markdown`` -> raw bytes + ``TextChunker`` (no vision).

    ``provider``/``api_key`` are the uploader's LLM credentials and only matter
    for the two vision paths — the text path makes no model call, and embeddings
    are server-keyed everywhere. ``file_path`` is used to derive an image's MIME
    type from its extension.
    """
    if file_type == FileType.PDF:
        return IngestionPipeline(
            api_key=api_key,
            provider=provider,
            concurrency=concurrency,
            embedder=embedder,
        )
    if file_type == FileType.IMAGE:
        mime = image_mime_for_path(file_path) if file_path else "image/png"
        return IngestionPipeline(
            api_key=api_key,
            provider=provider,
            concurrency=concurrency,
            renderer=RawFileRenderer(),
            chunker=VisionChunker(
                provider=provider, api_key=api_key, mime_type=mime
            ),
            embedder=embedder,
        )
    if file_type in (FileType.TEXT, FileType.MARKDOWN):
        return IngestionPipeline(
            api_key=api_key,
            provider=provider,
            concurrency=concurrency,
            renderer=RawFileRenderer(),
            chunker=TextChunker(file_type),
            embedder=embedder,
        )
    raise ValueError(f"Unsupported file_type for ingestion: {file_type!r}")
