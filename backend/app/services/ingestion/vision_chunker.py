"""
Vision Chunker
===============
Sends PDF page images to Gemini vision model and extracts structured chunks.
Each chunk includes content, type, keywords (existing + LLM-generated for BM25).
"""

import logging
from typing import Optional

from pydantic import BaseModel

from app.services.agents.llm_client import GeminiClient

logger = logging.getLogger(__name__)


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

    def __init__(
        self,
        gemini_client: Optional[GeminiClient] = None,
        api_key: Optional[str] = None,
    ):
        self.client = gemini_client or GeminiClient(api_key=api_key)

    async def extract_chunks(self, page_image: bytes, page_number: int) -> PageChunks:
        """
        Send a page image to Gemini and get back structured chunks.

        Args:
            page_image: PNG bytes of the page
            page_number: 0-based page index

        Returns:
            PageChunks with extracted content and keywords
        """
        from google.genai import types

        prompt = self.EXTRACTION_PROMPT.format(page_number=page_number)

        # Build multimodal content: image + text prompt
        image_part = types.Part.from_bytes(data=page_image, mime_type="image/png")
        text_part = types.Part.from_text(text=prompt)

        config = types.GenerateContentConfig(
            max_output_tokens=8192,
            response_mime_type="application/json",
            response_json_schema=PageChunks.model_json_schema(),
        )

        import asyncio
        response = await asyncio.to_thread(
            self.client.client.models.generate_content,
            model=self.client.model,
            contents=[image_part, text_part],
            config=config,
        )

        if not response.text:
            logger.warning("Empty response from Gemini for page %d", page_number)
            return PageChunks(page_number=page_number, chunks=[])

        result = PageChunks.model_validate_json(response.text)
        logger.info(
            "Extracted %d chunks from page %d",
            len(result.chunks),
            page_number,
        )
        return result

