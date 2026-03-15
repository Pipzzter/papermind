"""
Local Embedder
===============
Uses sentence-transformers for local embedding generation.
No API costs — runs entirely on CPU/GPU locally.
Uses BAAI/bge-m3 (1024 dims) — excellent multilingual support including Macedonian/Cyrillic.
"""

import logging
from functools import lru_cache
from typing import Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LocalEmbedder:
    """
    Generates embeddings using a local sentence-transformers model.
    Uses BAAI/bge-m3 (1024 dims) by default.
    BGE-M3 has excellent multilingual support — trained heavily on
    multilingual datasets including Cyrillic scripts.
    """

    def __init__(self, model_name: Optional[str] = None):
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model
        self.dimension = settings.embedding_dimension
        self._model = None

    @property
    def model(self):
        """Lazy-load the model on first use."""
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading embedding model: %s", self.model_name)
            self._model = SentenceTransformer(self.model_name)
            logger.info("Embedding model loaded successfully (dim=%d)", self.dimension)
        return self._model

    def embed_text(self, text: str) -> list[float]:
        """Embed a single text string."""
        embedding = self.model.encode(text, normalize_embeddings=True)
        return embedding.tolist()

    def embed_batch(self, texts: list[str], batch_size: int = 16) -> list[list[float]]:
        """
        Embed a batch of texts efficiently.

        Args:
            texts: List of text strings to embed
            batch_size: Batch size for encoding (smaller default for bge-m3 due to larger model)

        Returns:
            List of embedding vectors
        """
        if not texts:
            return []

        logger.info("Embedding %d texts (batch_size=%d)", len(texts), batch_size)
        embeddings = self.model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [emb.tolist() for emb in embeddings]


@lru_cache(maxsize=1)
def get_embedder() -> LocalEmbedder:
    """Singleton embedder instance to avoid reloading the model."""
    return LocalEmbedder()
