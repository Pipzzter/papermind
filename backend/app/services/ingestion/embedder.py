"""
OpenAI Embedder
===============
Generates text embeddings via the OpenAI API using the **server's** key
(``OPENAI_API_KEY``), always — regardless of which provider a user picked for
chat/generation, and regardless of which key they uploaded.

Why not per-user, like generation? Because every vector in ``document_chunks``
lives in one shared index. Embeddings from different models are not comparable,
so letting each user pick would mean a query embedded by model A ranked against
documents embedded by model B — silently wrong results. One model for the whole
corpus is the only correct option, so the server owns this key.

``text-embedding-3-large`` is OpenAI's best embedding model. It is truncated via
the Matryoshka ``dimensions`` parameter to 1024 dims so vectors drop straight
into the existing ``Vector(1024)`` chunk column and its HNSW index — pgvector
cannot HNSW-index the model's native 3072 dims (the index limit is 2000). Even
truncated, it outperforms the older ada-002 at full width.

Vectors are L2-normalized. Unlike Gemini, OpenAI embeddings are symmetric: the
same model embeds documents and queries with no task-type distinction.

NOTE: embeddings from different models are not comparable. Documents ingested
before the switch to OpenAI have their vectors cleared by the
``a1c4e7b2f905`` migration and are re-embedded by
``app/services/ingestion/reembed.py``.
"""

import logging
import math
from functools import lru_cache
from typing import Optional

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.config import get_settings

logger = logging.getLogger(__name__)

#: Keep a single request comfortably under OpenAI's per-request input cap.
_MAX_BATCH = 100

#: Raised (as ValueError) when the server has no OpenAI key configured.
_NO_KEY_MESSAGE = (
    "OPENAI_API_KEY is not configured on the server. Embeddings always use the "
    "server's OpenAI key, so ingestion and search cannot run without it."
)


def _normalize(values: list[float]) -> list[float]:
    """L2-normalize a vector (Matryoshka-truncated vectors are not unit norm)."""
    norm = math.sqrt(sum(v * v for v in values))
    if norm == 0.0:
        return values
    return [v / norm for v in values]


@retry(reraise=True, stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
def _embed_call(client: OpenAI, model: str, contents: list[str], dim: int):
    """One OpenAI embeddings request with exponential-backoff retries."""
    return client.embeddings.create(model=model, input=contents, dimensions=dim)


class OpenAIEmbedder:
    """Embeds text via the OpenAI API using the server-configured key.

    Both methods are blocking (network I/O) — call them via ``asyncio.to_thread``
    from async code, exactly as the pipeline and retriever do.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        dimension: Optional[int] = None,
        api_key: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.model = model or settings.embedding_model
        self.dimension = dimension or settings.embedding_dimension
        # Resolved lazily in ``_client`` so importing this module never requires
        # a key — tests and key-less dev boots still work.
        self._api_key = api_key or settings.openai_api_key

    def _client(self) -> OpenAI:
        if not self._api_key:
            raise ValueError(_NO_KEY_MESSAGE)
        return OpenAI(api_key=self._api_key)

    def _embed(self, texts: list[str]) -> list[list[float]]:
        client = self._client()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _MAX_BATCH):
            batch = texts[start : start + _MAX_BATCH]
            response = _embed_call(client, self.model, batch, self.dimension)
            # OpenAI returns items in input order, but sort by index to be safe.
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors.extend(_normalize(list(item.embedding)) for item in ordered)
        return vectors

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks."""
        if not texts:
            return []
        logger.info("Embedding %d texts via OpenAI (%s)", len(texts), self.model)
        return self._embed(texts)

    def embed_text(self, text: str) -> list[float]:
        """Embed a single search query."""
        return self._embed([text])[0]


@lru_cache(maxsize=1)
def get_embedder() -> OpenAIEmbedder:
    """Singleton embedder (stateless — the server key is read from settings)."""
    return OpenAIEmbedder()
