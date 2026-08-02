"""
RAG Retriever
==============
Hybrid search: vector similarity (pgvector) + BM25 keyword matching (tsvector).
Results combined via Reciprocal Rank Fusion (RRF).

The query embedding comes from :mod:`app.services.ingestion.embedder`, which
always runs on the **server's** OpenAI key — never a per-user key and never the
provider the user picked for chat. A query must be embedded by the same model
that embedded the documents or cosine distance is meaningless, so there is no
provider choice to make here and this class takes no API key at all.
"""

import asyncio
import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ingestion.embedder import get_embedder

logger = logging.getLogger(__name__)


class RetrievalResult:
    """A single retrieval result with metadata."""

    def __init__(
        self,
        chunk_id: int,
        document_id: int,
        filename: str,
        page_number: int,
        content: str,
        chunk_type: str,
        section_title: Optional[str],
        score: float,
    ):
        self.chunk_id = chunk_id
        self.document_id = document_id
        self.filename = filename
        self.page_number = page_number
        self.content = content
        self.chunk_type = chunk_type
        self.section_title = section_title
        self.score = score


class HybridRetriever:
    """
    Performs hybrid search combining:
    1. Vector similarity (cosine distance via pgvector)
    2. BM25-style keyword search (PostgreSQL tsvector/tsquery)
    3. Reciprocal Rank Fusion to combine results
    """

    def __init__(self, vector_weight: float = 0.6, bm25_weight: float = 0.4):
        self.embedder = get_embedder()
        self.vector_weight = vector_weight
        self.bm25_weight = bm25_weight

    async def search(
        self,
        session: AsyncSession,
        query: str,
        subject_id: int,
        top_k: int = 5,
        candidate_pool: int = 20,
        document_ids: Optional[list[int]] = None,
    ) -> list[RetrievalResult]:
        """
        Hybrid search for relevant chunks.

        Args:
            session: Database session
            query: User's question
            subject_id: Filter to this subject only
            top_k: Number of final results to return
            candidate_pool: Number of candidates from each search method
            document_ids: Optional list to restrict retrieval to these documents
                (e.g. a folder subtree). ``None`` = no document filter (whole
                subject). An EMPTY list means "no documents in scope" and
                short-circuits to ``[]`` without any DB query.

        Returns:
            List of RetrievalResult, ranked by combined score
        """
        # If a document scope was requested but is empty, there is nothing to
        # retrieve — skip the DB entirely so the agent answers with no context.
        if document_ids is not None and len(document_ids) == 0:
            return []

        # 1. Embed the query on the server's OpenAI key — the same model that
        # embedded the chunks, which is what makes the vectors comparable. The
        # blocking HTTP call is offloaded to a thread so it doesn't stall the loop.
        query_embedding = await asyncio.to_thread(self.embedder.embed_text, query)

        # 2. Vector similarity search
        vector_results = await self._vector_search(
            session, query_embedding, subject_id, candidate_pool, document_ids
        )

        # 3. BM25 keyword search
        bm25_results = await self._bm25_search(
            session, query, subject_id, candidate_pool, document_ids
        )

        # 4. Reciprocal Rank Fusion
        combined = self._rrf_combine(vector_results, bm25_results)

        # 5. Return top_k results
        return combined[:top_k]

    async def _vector_search(
        self,
        session: AsyncSession,
        query_embedding: list[float],
        subject_id: int,
        limit: int,
        document_ids: Optional[list[int]] = None,
    ) -> list[tuple[int, float]]:
        """Cosine similarity search via pgvector.

        ``document_ids`` follows the ``None``-vs-``[]`` rule documented on
        :meth:`search`: ``None`` = no filter, a list (INCLUDING an empty one) =
        restrict to exactly those ids. The test is ``is not None`` and not a
        truthiness check on purpose — ``if document_ids:`` treats ``[]`` as "no
        filter" and would quietly widen a scope that resolved to nothing back to
        the whole subject, leaking every document in it.
        """
        embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

        params: dict = {
            "embedding": embedding_str,
            "subject_id": subject_id,
            "limit": limit,
        }
        doc_filter = ""
        if document_ids is not None:
            doc_filter = "AND d.id = ANY(:document_ids)"
            params["document_ids"] = document_ids

        result = await session.execute(
            text(f"""
                SELECT dc.id, 1 - (dc.embedding <=> CAST(:embedding AS vector)) AS similarity
                FROM document_chunks dc
                JOIN documents d ON dc.document_id = d.id
                WHERE d.subject_id = :subject_id
                {doc_filter}
                AND dc.embedding IS NOT NULL
                ORDER BY dc.embedding <=> CAST(:embedding AS vector)
                LIMIT :limit
            """),
            params,
        )
        return [(row[0], row[1]) for row in result.fetchall()]

    async def _bm25_search(
        self,
        session: AsyncSession,
        query: str,
        subject_id: int,
        limit: int,
        document_ids: Optional[list[int]] = None,
    ) -> list[tuple[int, float]]:
        """Full-text search using PostgreSQL tsvector/tsquery.

        Uses ``websearch_to_tsquery`` so arbitrary user input (punctuation,
        quotes, parentheses, operators) is parsed safely instead of being
        interpolated into ``to_tsquery`` — the latter raises a Postgres syntax
        error on characters like ``'``, ``(``, ``!`` or ``:``. The text-search
        config (``'simple'``) must match the one used to build ``search_vector``
        during ingestion (see ``IngestionPipeline``), or recall breaks.

        ``document_ids`` uses the same ``is not None`` rule as
        :meth:`_vector_search` — see the note there for why ``[]`` must NOT be
        read as "unfiltered".
        """
        params: dict = {
            "query": query,
            "subject_id": subject_id,
            "limit": limit,
        }
        doc_filter = ""
        if document_ids is not None:
            doc_filter = "AND d.id = ANY(:document_ids)"
            params["document_ids"] = document_ids

        result = await session.execute(
            text(f"""
                SELECT dc.id, ts_rank(dc.search_vector, websearch_to_tsquery('simple', :query)) AS rank
                FROM document_chunks dc
                JOIN documents d ON dc.document_id = d.id
                WHERE d.subject_id = :subject_id
                {doc_filter}
                AND dc.search_vector IS NOT NULL
                AND dc.search_vector @@ websearch_to_tsquery('simple', :query)
                ORDER BY rank DESC
                LIMIT :limit
            """),
            params,
        )
        return [(row[0], row[1]) for row in result.fetchall()]

    def _rrf_combine(
        self,
        vector_results: list[tuple[int, float]],
        bm25_results: list[tuple[int, float]],
        k: int = 60,
    ) -> list[RetrievalResult]:
        """
        Reciprocal Rank Fusion to combine vector and BM25 results.
        RRF score = sum(1 / (k + rank)) for each result set.
        """
        scores: dict[int, float] = {}

        for rank, (chunk_id, _) in enumerate(vector_results):
            scores[chunk_id] = scores.get(chunk_id, 0) + self.vector_weight / (k + rank + 1)

        for rank, (chunk_id, _) in enumerate(bm25_results):
            scores[chunk_id] = scores.get(chunk_id, 0) + self.bm25_weight / (k + rank + 1)

        # Sort by combined score descending
        sorted_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)

        # RRF only needs chunk ids + fused scores. The agent's ``_hydrate_results``
        # loads the real chunk/document rows in batched queries and DROPS any
        # chunk that was deleted between retrieval and hydration — so these
        # id-only placeholders never leak to callers as empty sources.
        results = []
        for chunk_id in sorted_ids:
            results.append(
                RetrievalResult(
                    chunk_id=chunk_id,
                    document_id=0,  # hydrated by the agent (dropped if missing)
                    filename="",
                    page_number=0,
                    content="",
                    chunk_type="",
                    section_title=None,
                    score=scores[chunk_id],
                )
            )
        return results

