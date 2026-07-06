"""
Ingestion Pipeline
===================
Orchestrates the full PDF ingestion flow:
1. Save PDF to disk
2. Render each page to image
3. Send each image to Gemini vision for structured chunking
4. Generate local embeddings for each chunk
5. Store Document + DocumentChunk records in the database
"""

import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.ingestion.embedder import get_embedder
from app.services.ingestion.pdf_renderer import PdfRenderer
from app.services.ingestion.vision_chunker import VisionChunker

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Full pipeline: PDF → vision chunks → embeddings → database."""

    def __init__(self, api_key: Optional[str] = None):
        self.renderer = PdfRenderer()
        self.chunker = VisionChunker(api_key=api_key)
        self.embedder = get_embedder()

    async def ingest_pdf(
        self,
        session: AsyncSession,
        subject_id: int,
        file_path: str,
        filename: str,
        owner_id: Optional[int] = None,
        is_global: bool = False,
        folder_id: Optional[int] = None,
    ) -> Document:
        """
        Process a PDF through the full ingestion pipeline.

        Args:
            session: Database session
            subject_id: ID of the subject this document belongs to
            file_path: Path to the saved PDF file
            filename: Original filename

        Returns:
            Created Document record with chunks
        """
        logger.info("Starting ingestion for %s (subject_id=%d)", filename, subject_id)

        # 1. Get page count
        total_pages = self.renderer.get_page_count(file_path)
        logger.info("PDF has %d pages", total_pages)

        # 2. Create Document record
        document = Document(
            subject_id=subject_id,
            folder_id=folder_id,
            filename=filename,
            file_path=file_path,
            total_pages=total_pages,
            owner_id=owner_id,
            is_global=is_global,
        )
        session.add(document)
        await session.flush()  # Get the document ID

        # 3. Process each page: render → vision chunk → embed → store
        all_chunks = []
        for page_num in range(total_pages):
            logger.info("Processing page %d/%d of %s", page_num + 1, total_pages, filename)

            # Render page to image
            page_image = self.renderer.render_page_to_bytes(file_path, page_num)

            # Extract chunks via Gemini vision
            page_chunks = await self.chunker.extract_chunks(page_image, page_num)

            # Prepare chunk texts for batch embedding
            chunk_texts = [chunk.content for chunk in page_chunks.chunks if chunk.content.strip()]

            # Generate embeddings locally
            embeddings = self.embedder.embed_batch(chunk_texts) if chunk_texts else []

            # Create DocumentChunk records
            embed_idx = 0
            for chunk_idx, chunk in enumerate(page_chunks.chunks):
                if not chunk.content.strip():
                    continue

                # Build search text for tsvector: content + keywords
                search_text = chunk.content + " " + " ".join(chunk.keywords)

                db_chunk = DocumentChunk(
                    document_id=document.id,
                    page_number=page_num,
                    chunk_index=chunk_idx,
                    content=chunk.content,
                    chunk_type=chunk.chunk_type,
                    section_title=chunk.section_title,
                    keywords=chunk.keywords,
                    embedding=embeddings[embed_idx] if embed_idx < len(embeddings) else None,
                )
                session.add(db_chunk)
                all_chunks.append(db_chunk)
                embed_idx += 1

        await session.flush()

        # 4. Update search vectors using raw SQL (tsvector needs DB function)
        for chunk in all_chunks:
            search_text = chunk.content + " " + " ".join(chunk.keywords)
            await session.execute(
                text(
                    "UPDATE document_chunks SET search_vector = to_tsvector('simple', :text) WHERE id = :id"
                ),
                {"text": search_text, "id": chunk.id},
            )

        await session.commit()

        logger.info(
            "Ingestion complete for %s: %d pages, %d chunks",
            filename,
            total_pages,
            len(all_chunks),
        )
        return document


