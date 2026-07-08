"""
Vision Chunker
===============
Sends PDF page images to Gemini vision model and extracts structured chunks.
Each chunk includes content, type, keywords (existing + LLM-generated for BM25).

The raw Gemini call at ``vision_chunker.py`` historically bypassed the client's
retry helper and raised on malformed JSON, aborting the whole document. This
module now wraps the call with ``tenacity`` (retrying transient API errors AND
JSON parse failures) and hardens JSON parsing (strips ```json code fences and
tolerates trailing prose), so a single flaky page no longer kills ingestion.
"""

import json
import logging
import re
from typing import Optional

from pydantic import BaseModel, ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.services.agents.llm_client import GeminiClient

logger = logging.getLogger(__name__)


class ChunkExtractionError(Exception):
    """Raised when a page cannot be extracted after all retries are exhausted."""


class TransientVisionError(Exception):
    """A retryable failure: transient API error or an unparseable model reply."""


class ChunkData(BaseModel):
    """A single extracted chunk from a PDF page."""
    content: str
    chunk_type: str = "text"  # text, formula, table, code, diagram
    section_title: Optional[str] = None
    keywords: list[str] = []


class PageChunks(BaseModel):
    """All chunks extracted from a single PDF page."""
    page_number: int
    chunks: list[ChunkData] = []


_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def _strip_code_fences(text: str) -> str:
    """Remove a leading ```json / ``` fence and a trailing ``` fence if present."""
    return _CODE_FENCE_RE.sub("", text).strip()


def _extract_json_object(text: str) -> str:
    """Return the outermost ``{...}`` JSON object from ``text``.

    Tolerates leading/trailing prose the model sometimes emits around the JSON
    by slicing from the first ``{`` to the last matching ``}``.
    """
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise TransientVisionError("No JSON object found in model response")
    return text[start : end + 1]


def parse_page_chunks(raw_text: str, page_number: int) -> PageChunks:
    """Parse a (possibly messy) model reply into ``PageChunks``.

    Tries strict parse first, then falls back to stripping code fences and
    slicing to the outermost JSON object. Raises ``TransientVisionError`` on
    failure so the caller's retry wrapper gets another attempt.
    """
    candidates = []
    cleaned = _strip_code_fences(raw_text)
    candidates.append(cleaned)
    try:
        candidates.append(_extract_json_object(cleaned))
    except TransientVisionError:
        pass

    last_error: Optional[Exception] = None
    for candidate in candidates:
        try:
            return PageChunks.model_validate_json(candidate)
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_error = exc
            continue

    raise TransientVisionError(
        f"Could not parse Gemini JSON for page {page_number}: {last_error}"
    )


class VisionChunker:
    """
    Uses Gemini vision to extract structured content from PDF page images.
    Returns typed chunks with LLM-generated keywords for BM25 search.
    """

    EXTRACTION_PROMPT = """You are a document analyzer. Analyze this document page image and extract ALL meaningful content.

Return a JSON object with this exact structure:
{{
  "page_number": {page_number},
  "chunks": [
    {{
      "content": "The actual text/content from this section",
      "chunk_type": "text|formula|table|code|diagram",
      "section_title": "Section heading if visible, or null",
      "keywords": ["keyword1", "keyword2", "keyword3", ...]
    }}
  ]
}}

Rules:
- Extract EVERY piece of content: text paragraphs, formulas, tables, code blocks, diagram descriptions
- For formulas: write them in LaTeX notation in the content field
- For tables: format as markdown table in the content field
- For diagrams: describe what the diagram shows in the content field
- For code: include the full code in the content field
- keywords should include: terms already in the text + additional relevant terms that someone might search for
- Generate 5-15 keywords per chunk, mixing exact terms from the content AND related search terms
- Preserve the original language (if Macedonian, keep it in Macedonian)
- Each chunk should be a self-contained concept (don't split mid-sentence)
- If the page is mostly empty or just has a title, still extract it as one chunk"""

    #: Substrings that mark a transient/retryable Gemini API failure.
    _TRANSIENT_MARKERS = ("429", "500", "502", "503", "504", "timeout", "unavailable")

    def __init__(
        self,
        gemini_client: Optional[GeminiClient] = None,
        api_key: Optional[str] = None,
        max_attempts: int = 3,
        mime_type: str = "image/png",
    ):
        self.client = gemini_client or GeminiClient(api_key=api_key)
        self.max_attempts = max_attempts
        # MIME type of the bytes handed to ``extract_chunks``. Defaults to
        # ``image/png`` (the format ``PdfRenderer`` produces for PDF pages);
        # Session 3's image ingestion passes the uploaded image's real type
        # (image/jpeg, image/webp, …) so Gemini receives a correctly-tagged part.
        self.mime_type = mime_type

    async def extract_chunks(self, page_image: bytes, page_number: int) -> PageChunks:
        """
        Send a page image to Gemini and get back structured chunks.

        Retries transient API errors and JSON-parse failures with exponential
        backoff (``max_attempts``). If every attempt fails, raises
        ``ChunkExtractionError`` so the pipeline can record the page as failed
        and continue with the rest of the document.

        Args:
            page_image: PNG bytes of the page
            page_number: 0-based page index

        Returns:
            PageChunks with extracted content and keywords
        """

        @retry(
            retry=retry_if_exception_type(TransientVisionError),
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=1, min=1, max=30),
            reraise=True,
        )
        async def _attempt() -> PageChunks:
            raw_text = await self._call_vision(page_image, page_number)
            if not raw_text:
                logger.warning("Empty response from Gemini for page %d", page_number)
                return PageChunks(page_number=page_number, chunks=[])
            result = parse_page_chunks(raw_text, page_number)
            logger.info(
                "Extracted %d chunks from page %d",
                len(result.chunks),
                page_number,
            )
            return result

        try:
            return await _attempt()
        except TransientVisionError as exc:
            raise ChunkExtractionError(
                f"page {page_number} failed after {self.max_attempts} attempts: {exc}"
            ) from exc

    async def _call_vision(self, page_image: bytes, page_number: int) -> str:
        """One raw Gemini vision call. Maps transient API errors to retryable."""
        import asyncio

        from google.genai import types

        prompt = self.EXTRACTION_PROMPT.format(page_number=page_number)

        # Build multimodal content: image + text prompt
        image_part = types.Part.from_bytes(data=page_image, mime_type=self.mime_type)
        text_part = types.Part.from_text(text=prompt)

        config = types.GenerateContentConfig(
            max_output_tokens=8192,
            response_mime_type="application/json",
            response_json_schema=PageChunks.model_json_schema(),
        )

        try:
            response = await asyncio.to_thread(
                self.client.client.models.generate_content,
                model=self.client.model,
                contents=[image_part, text_part],
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - classify then re-raise
            error_str = str(exc).lower()
            if any(marker in error_str for marker in self._TRANSIENT_MARKERS):
                logger.warning(
                    "Transient Gemini error on page %d: %s", page_number, str(exc)[:200]
                )
                raise TransientVisionError(str(exc)) from exc
            # Non-transient (e.g. auth/quota-exhausted): don't waste retries.
            logger.error(
                "Non-retryable Gemini error on page %d: %s", page_number, str(exc)[:300]
            )
            raise

        return response.text or ""
