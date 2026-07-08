"""
Gemini Embedder
===============
Generates text embeddings via the Google Gemini API (``google-genai``) using the
requesting user's per-user API key. No local model, no multi-GB download.

``gemini-embedding-001`` is truncated (Matryoshka ``output_dimensionality``) to
1024 dims so vectors drop straight into the existing ``Vector(1024)`` chunk
column and its HNSW index. Vectors are L2-normalized. Documents are embedded with
the ``RETRIEVAL_DOCUMENT`` task type and queries with ``RETRIEVAL_QUERY`` (Gemini
uses asymmetric embeddings, which improves retrieval quality).

NOTE: embeddings from different models are not comparable. Any documents ingested
with a previous (local) model must be re-ingested to be vector-searchable again.
"""

import logging
import math
from functools import lru_cache
from typing import Optional

from google import genai
from google.genai import types
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import get_settings

logger = logging.getLogger(__name__)

#: Gemini caps a single ``embed_content`` call at 100 inputs.
_MAX_BATCH = 100

#: Task types for asymmetric retrieval embeddings.
_TASK_DOCUMENT = "RETRIEVAL_DOCUMENT"
_TASK_QUERY = "RETRIEVAL_QUERY"


def _normalize(values: list[float]) -> list[float]:
    """L2-normalize a vector (Matryoshka-truncated vectors are not unit norm)."""
    norm = math.sqrt(sum(v * v for v in values))
    if norm == 0.0:
        return values
    return [v / norm for v in values]


@retry(reraise=True, stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
def _embed_call(client, model: str, contents: list[str], task_type: str, dim: int):
    """One Gemini embed request with exponential-backoff retries on failure."""
    return client.models.embed_content(
        model=model,
        contents=contents,
        config=types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=dim,
        ),
    )


class GeminiEmbedder:
    """Embeds text via the Gemini API. The API key is supplied per call.

    Both methods are blocking (network I/O) — call them via ``asyncio.to_thread``
    from async code, exactly as the pipeline and retriever do.
    """

    def __init__(
        self, model: Optional[str] = None, dimension: Optional[int] = None
    ) -> None:
        settings = get_settings()
        self.model = model or settings.embedding_model
        self.dimension = dimension or settings.embedding_dimension

    def _embed(
        self, texts: list[str], task_type: str, api_key: str
    ) -> list[list[float]]:
        if not api_key:
            raise ValueError("A Gemini API key is required to generate embeddings")
        client = genai.Client(api_key=api_key)
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _MAX_BATCH):
            batch = texts[start : start + _MAX_BATCH]
            response = _embed_call(
                client, self.model, batch, task_type, self.dimension
            )
            vectors.extend(_normalize(list(e.values)) for e in response.embeddings)
        return vectors

    def embed_batch(self, texts: list[str], api_key: str) -> list[list[float]]:
        """Embed document chunks (``RETRIEVAL_DOCUMENT``)."""
        if not texts:
            return []
        logger.info("Embedding %d texts via Gemini (%s)", len(texts), self.model)
        return self._embed(texts, _TASK_DOCUMENT, api_key)

    def embed_text(self, text: str, api_key: str) -> list[float]:
        """Embed a single search query (``RETRIEVAL_QUERY``)."""
        return self._embed([text], _TASK_QUERY, api_key)[0]


@lru_cache(maxsize=1)
def get_embedder() -> GeminiEmbedder:
    """Singleton embedder (stateless — the API key is passed on each call)."""
    return GeminiEmbedder()
