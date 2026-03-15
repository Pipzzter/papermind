from app.db.base import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import relationship


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: int = Column(Integer, primary_key=True, index=True)
    document_id: int = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: int = Column(Integer, nullable=False)
    chunk_index: int = Column(Integer, nullable=False, default=0)
    content: str = Column(Text, nullable=False)
    chunk_type: str = Column(String(50), nullable=False, default="text")  # text, formula, table, code, diagram
    section_title: str = Column(String(512), nullable=True)
    keywords = Column(ARRAY(String), nullable=False, default=[])
    embedding = Column(Vector(1024), nullable=True)
    search_vector = Column(TSVECTOR, nullable=True)

    document = relationship("Document", back_populates="chunks")


