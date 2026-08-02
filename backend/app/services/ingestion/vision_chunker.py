"""
Vision Chunker
===============
Sends page images to a vision-capable LLM and extracts structured chunks. Each
chunk includes content, type, keywords (existing + LLM-generated for BM25).

Provider-neutral: the page is handed over as an :class:`ImagePart` plus a
:class:`TextPart` and the reply is constrained to the :class:`PageChunks` schema
by whichever provider is in play (Gemini's ``response_json_schema``, OpenAI's
strict structured outputs). The chunker never touches a vendor SDK.

JSON parsing stays deliberately lenient. Both providers can still wrap the object
in ``` fences or surround it with prose — strict mode reduces that, it does not
eliminate it — and a single malformed page used to abort a whole document. So the
call is wrapped in ``tenacity`` (retrying transient API errors AND parse
failures) over a parser that strips code fences and slices to the outermost JSON
object.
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

from app.services.agents.providers import (
    AIProvider,
    BaseLLMClient,
    ImagePart,
    TextPart,
    build_client,
    is_transient_error,
)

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
        f"Could not parse model JSON for page {page_number}: {last_error}"
    )


class VisionChunker:
    """
    Uses a vision model to extract structured content from page images.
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

    def __init__(
        self,
        client: Optional[BaseLLMClient] = None,
        *,
        provider: Optional[AIProvider | str] = None,
        api_key: Optional[str] = None,
        max_attempts: int = 3,
        mime_type: str = "image/png",
    ):
        # Ingestion runs in a background worker that only knows the *name* of the
        # provider it reloaded from the job, so the chunker builds its own client
        # when one isn't injected. Tests (and the strategies factory) can still
        # pass a ready client.
        self.client = client or build_client(provider, api_key)
        self.max_attempts = max_attempts
        # MIME type of the bytes handed to ``extract_chunks``. Defaults to
        # ``image/png`` (the format ``PdfRenderer`` produces for PDF pages);
        # Session 3's image ingestion passes the uploaded image's real type
        # (image/jpeg, image/webp, …) so the model receives a correctly-tagged
        # part.
        self.mime_type = mime_type

    async def extract_chunks(self, page_image: bytes, page_number: int) -> PageChunks:
        """
        Send a page image to the vision model and get back structured chunks.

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
                logger.warning(
                    "Empty response from %s for page %d",
                    self.client.describe(),
                    page_number,
                )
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
        """One vision call. Maps transient API errors to retryable ones.

        ``max_retries=1`` disables the provider's own backoff loop on purpose:
        the ``tenacity`` wrapper in :meth:`extract_chunks` already owns retries
        for this page, and it must also cover *parse* failures, which the
        provider cannot see. Letting both retry would multiply attempts (and the
        wall-clock cost of a bad page) instead of adding resilience.

        The raw text is returned rather than a parsed model even though a schema
        was supplied, because ``parse_page_chunks`` is more forgiving than either
        provider's own parsing of its own output.
        """
        prompt = self.EXTRACTION_PROMPT.format(page_number=page_number)

        try:
            response = await self.client.generate_content(
                [
                    ImagePart(data=page_image, mime_type=self.mime_type),
                    TextPart(text=prompt),
                ],
                max_tokens=8192,
                schema=PageChunks,
                max_retries=1,
            )
        except Exception as exc:  # noqa: BLE001 - classify then re-raise
            if is_transient_error(exc):
                logger.warning(
                    "Transient %s error on page %d: %s",
                    self.client.describe(),
                    page_number,
                    str(exc)[:200],
                )
                raise TransientVisionError(str(exc)) from exc
            # Non-transient (e.g. auth/quota-exhausted): don't waste retries.
            logger.error(
                "Non-retryable %s error on page %d: %s",
                self.client.describe(),
                page_number,
                str(exc)[:300],
            )
            raise

        return response.text or ""
