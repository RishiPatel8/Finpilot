"""
SQLAlchemy Model for FinPilot RAG Knowledge Chunks (rag_chunks).

Supports:
- PostgreSQL `pgvector` for native HNSW vector similarity search (768 dims)
- Generated `tsv` tsvector column with GIN index for native hybrid full-text search
- SHA-256 `content_hash` with unique index for idempotent offline ingestion (ON CONFLICT DO NOTHING)
- Exact `embedding_model` string stored on every chunk row
- Seamless JSON fallback for SQLite in-memory test suites
"""

import uuid
from datetime import datetime, timezone
from typing import List, Optional, Any
from sqlalchemy import Column, String, Integer, DateTime, Text, JSON, Index, Boolean
from sqlalchemy.types import TypeDecorator
from sqlalchemy.dialects.postgresql import TSVECTOR
from app.db.session import Base

try:
    from pgvector.sqlalchemy import Vector
    HAS_PGVECTOR = True
except ImportError:
    HAS_PGVECTOR = False


class VectorType(TypeDecorator):
    """
    Dialect-aware embedding column type.
    Maps to `Vector(dim)` on PostgreSQL if `pgvector` is available,
    and falls back to `JSON` for SQLite / other dialects to ensure full CI/Pytest compatibility.
    """
    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = 768, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql" and HAS_PGVECTOR:
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (list, tuple)):
            return [float(x) for x in value]
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if hasattr(value, "tolist"):
            return [float(x) for x in value.tolist()]
        if isinstance(value, (list, tuple)):
            return [float(x) for x in value]
        if isinstance(value, str):
            try:
                import json
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return [float(x) for x in parsed]
            except Exception:
                pass
            try:
                return [float(x) for x in value.strip("[]() \t\n\r").split(",") if x.strip()]
            except Exception:
                pass
        return value


class TSVectorType(TypeDecorator):
    """Dialect-aware tsvector column that gracefully falls back to Text on SQLite."""
    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(TSVECTOR())
        return dialect.type_descriptor(Text())


class RAGChunk(Base):
    """
    Stores chunked statutory text along with 768-dimensional embeddings,
    statutory citations, legal publishers, taxonomy tags, content_hash, and embedding_model.
    """
    __tablename__ = "rag_chunks"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    content_hash = Column(String(64), unique=True, index=True, nullable=False)
    document_id = Column(String(64), nullable=False, index=True)
    chunk_index = Column(Integer, default=0, nullable=False)
    total_chunks = Column(Integer, default=1, nullable=False)
    title = Column(String(255), nullable=False)
    section_heading = Column(String(255), nullable=False)
    source = Column(String(255), nullable=False)
    publisher = Column(String(255), nullable=False)  # alias for backwards compatibility
    citation = Column(String(255), nullable=False)
    url = Column(String(512), nullable=True)
    fy = Column(String(32), nullable=True)  # Financial Year, e.g. "2024-25"
    topic = Column(String(64), nullable=False, index=True)
    source_type = Column(String(32), default="statute", nullable=False)  # statute, regulatory, heuristic
    effective_date = Column(String(32), nullable=True)
    review_by = Column(String(32), nullable=True)
    jurisdiction = Column(String(10), default="IN", nullable=False)
    content = Column(Text, nullable=False)
    tags = Column(JSON, default=list, nullable=False)
    embedding = Column(VectorType(768), nullable=True)
    embedding_model = Column(String(64), nullable=False, default="text-embedding-004")
    tsv = Column(TSVectorType, nullable=True)
    is_active = Column(Boolean, default=True, index=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "content_hash": self.content_hash,
            "document_id": self.document_id,
            "chunk_index": self.chunk_index,
            "total_chunks": self.total_chunks,
            "title": self.title,
            "section_heading": self.section_heading,
            "source": self.source,
            "publisher": self.publisher,
            "citation": self.citation,
            "url": self.url,
            "fy": self.fy,
            "topic": self.topic,
            "source_type": self.source_type,
            "effective_date": self.effective_date,
            "review_by": self.review_by,
            "jurisdiction": self.jurisdiction,
            "content": self.content,
            "tags": self.tags,
            "embedding": self.embedding,
            "embedding_model": self.embedding_model,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RAGDocument(Base):
    """Stores source documents prior to chunking."""
    __tablename__ = "rag_documents"

    id = Column(String(64), primary_key=True)
    title = Column(String(255), nullable=False)
    source = Column(String(255), nullable=False)
    publisher = Column(String(255), nullable=True)
    citation = Column(String(255), nullable=True)
    url = Column(String(512), nullable=True)
    jurisdiction = Column(String(10), default="IN", nullable=False)
    topic = Column(String(64), nullable=False, index=True)
    source_type = Column(String(32), default="statute", nullable=False)
    effective_date = Column(String(32), nullable=True)
    valid_from = Column(String(32), nullable=True)
    review_by = Column(String(32), nullable=True)
    superseded_by = Column(String(64), nullable=True)
    verification = Column(String(64), nullable=True)
    fy = Column(String(32), nullable=True)
    content = Column(Text, nullable=False)
    tags = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class RAGMiss(Base):
    """Logs unanswerable queries or queries where max cosine similarity falls below threshold."""
    __tablename__ = "rag_misses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    query = Column(Text, nullable=False)
    max_cosine = Column(Text, nullable=True)
    filter_topic = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class UsageLog(Base):
    """Tracks token consumption, model names, and latency for LLM completions."""
    __tablename__ = "usage_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(64), nullable=True, index=True)
    model = Column(String(64), nullable=False)
    tokens_in = Column(Integer, default=0, nullable=False)
    tokens_out = Column(Integer, default=0, nullable=False)
    cached_tokens = Column(Integer, default=0, nullable=False)
    latency_ms = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


# Backwards compatibility alias
StatutoryChunk = RAGChunk
