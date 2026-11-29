"""
FinPilot Statutory Corpus Ingestion Pipeline.

Chunks statutory regulatory documents using RecursiveDocumentChunker,
generates 768-dimensional embeddings, and indexes them into:
1. In-memory RAG Knowledge Store
2. PostgreSQL pgvector table (statutory_chunks) via SQLAlchemy
"""

import sys
import logging
from typing import Optional
from sqlalchemy.orm import Session
from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS
from app.rag.chunker import RecursiveDocumentChunker
from app.rag.embeddings import get_embedding_provider, BaseEmbeddingProvider
from app.rag.store import rag_store, sanitize_document_text
from app.models.rag import StatutoryChunk

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("finpilot.rag.ingest")


def ingest_corpus_to_db(
    db: Optional[Session] = None,
    embedding_provider: Optional[BaseEmbeddingProvider] = None,
    chunk_size_tokens: int = 400,
    overlap_tokens: int = 60
) -> int:
    """
    Ingests official corpus into database and in-memory store.
    Returns the total count of statutory chunks created and embedded.
    """
    provider = embedding_provider or get_embedding_provider()
    chunker = RecursiveDocumentChunker(chunk_size_tokens=chunk_size_tokens, overlap_tokens=overlap_tokens)

    logger.info(f"Starting ingestion of {len(OFFICIAL_FINANCIAL_CORPUS)} statutory source documents...")
    raw_chunks = chunker.chunk_corpus(OFFICIAL_FINANCIAL_CORPUS)
    logger.info(f"Generated {len(raw_chunks)} chunks with token target ~{chunk_size_tokens} and overlap ~{overlap_tokens}.")

    # Ingest into in-memory store
    rag_store.ingest_corpus(force=True)

    if db is not None:
        try:
            # Batch generate embeddings for maximum speed and efficiency
            texts_to_embed = [
                f"{c['title']}. {c['citation']}. {sanitize_document_text(c['content'])}"
                for c in raw_chunks
            ]
            embeddings = provider.embed_batch(texts_to_embed, batch_size=32)
            model_name = getattr(provider, "model_name", "text-embedding-004")

            # Upsert into database
            for chunk_data, emb in zip(raw_chunks, embeddings):
                cleaned_content = sanitize_document_text(chunk_data["content"])

                existing = db.query(StatutoryChunk).filter(StatutoryChunk.id == chunk_data["id"]).first()
                if existing:
                    existing.title = chunk_data["title"]
                    existing.section_heading = chunk_data.get("section_heading", chunk_data["title"])
                    existing.source = chunk_data.get("source", chunk_data.get("publisher", "Statutory Corpus"))
                    existing.publisher = chunk_data.get("publisher", "Government of India")
                    existing.citation = chunk_data["citation"]
                    existing.url = chunk_data.get("url")
                    existing.fy = chunk_data.get("fy")
                    existing.topic = chunk_data["topic"]
                    existing.source_type = chunk_data.get("source_type", "statute")
                    existing.effective_date = chunk_data.get("effective_date")
                    existing.jurisdiction = chunk_data.get("jurisdiction", "IN")
                    existing.content = cleaned_content
                    existing.content_hash = chunk_data.get("content_hash", chunk_data["id"])
                    existing.tags = chunk_data.get("tags", [])
                    existing.embedding = emb
                    existing.embedding_model = model_name
                else:
                    new_chunk = StatutoryChunk(
                        id=chunk_data["id"],
                        content_hash=chunk_data.get("content_hash", chunk_data["id"]),
                        document_id=chunk_data["document_id"],
                        chunk_index=chunk_data["chunk_index"],
                        total_chunks=chunk_data["total_chunks"],
                        title=chunk_data["title"],
                        section_heading=chunk_data.get("section_heading", chunk_data["title"]),
                        source=chunk_data.get("source", chunk_data.get("publisher", "Statutory Corpus")),
                        publisher=chunk_data.get("publisher", "Government of India"),
                        citation=chunk_data["citation"],
                        url=chunk_data.get("url"),
                        fy=chunk_data.get("fy"),
                        topic=chunk_data["topic"],
                        source_type=chunk_data.get("source_type", "statute"),
                        effective_date=chunk_data.get("effective_date"),
                        jurisdiction=chunk_data.get("jurisdiction", "IN"),
                        content=cleaned_content,
                        tags=chunk_data.get("tags", []),
                        embedding=emb,
                        embedding_model=model_name,
                    )
                    db.add(new_chunk)

            db.commit()
            logger.info(f"Successfully committed {len(raw_chunks)} statutory chunks to database.")
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to commit chunks to database: {e}")
            raise

    return len(raw_chunks)


if __name__ == "__main__":
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        count = ingest_corpus_to_db(db=db)
        print(f"Ingestion completed: {count} chunks indexed.")
    finally:
        db.close()
