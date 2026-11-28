"""
Separate Offline Ingestion Script for FinPilot RAG Knowledge Pipeline.

Requirements:
- 3.1: Separate offline ingest script, NOT run at server start.
- 3.7: content_hash computed; ingest is re-runnable with ON CONFLICT DO NOTHING.
- 3.8: Embeddings generated in batches (~64) with exponential retry/backoff on 429.
- 3.10: embedding_model name stored on each chunk row.
- Production-grade lifecycle maintenance:
  * Marks superseded documents as is_active = False (keeping audit trail without poisoning search).
  * Purges orphaned chunks when documents are edited or re-chunked.
  * Handles duplicate chunk IDs and unicode normalization.
"""

import sys
import os
from pathlib import Path

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

import logging
from typing import Optional, Dict, Set
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.db.session import engine, SessionLocal
from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS
from app.rag.chunker import RecursiveDocumentChunker
from app.rag.embeddings import get_embedding_provider, BaseEmbeddingProvider
from app.models.rag import RAGChunk

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("finpilot.scripts.ingest")


def run_offline_ingest(
    db: Optional[Session] = None,
    batch_size: int = 64,
    provider: Optional[BaseEmbeddingProvider] = None
) -> dict:
    """
    Executes offline corpus ingestion into database:
    1. Chunks corpus with tiktoken, structural headings, and embeddable_text hashing
    2. Batches embedding calls with 429 exponential backoff
    3. Performs idempotent upsert: ON CONFLICT (content_hash) DO NOTHING
    4. Records exact embedding_model name on every chunk
    5. Deactivates superseded documents (is_active = False)
    6. Cleans up orphaned chunks for edited documents
    """
    from app.db.session import Base
    # Ensure tables exist
    Base.metadata.create_all(bind=engine)

    # Auto-migrate is_active column on existing tables if not present
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE rag_chunks ADD COLUMN is_active BOOLEAN DEFAULT 1;"))
            conn.commit()
    except Exception:
        pass  # Column already exists or table is fresh

    close_db_at_end = False
    if db is None:
        db = SessionLocal()
        close_db_at_end = True

    provider = provider or get_embedding_provider()
    chunker = RecursiveDocumentChunker(chunk_size_tokens=400, overlap_tokens=60)

    logger.info(f"Starting offline ingestion with embedding provider: {provider.model_name}")
    logger.info(f"Corpus documents count: {len(OFFICIAL_FINANCIAL_CORPUS)}")

    chunks = chunker.chunk_corpus(OFFICIAL_FINANCIAL_CORPUS)
    logger.info(f"Generated {len(chunks)} structure-aware chunks using tiktoken.")

    # 1. Check existing hashes in DB to skip unnecessary embedding API calls
    existing_hashes: Set[str] = set()
    try:
        rows = db.query(RAGChunk.content_hash).all()
        existing_hashes = {r[0] for r in rows if r[0]}
        logger.info(f"Found {len(existing_hashes)} existing chunks in database.")
    except Exception as e:
        logger.warning(f"Could not query existing hashes (table may be fresh): {e}")

    new_chunks = [c for c in chunks if c["content_hash"] not in existing_hashes]
    logger.info(f"New chunks to embed and insert: {len(new_chunks)} (Skipping {len(chunks) - len(new_chunks)} already indexed)")

    inserted_count = 0
    skipped_count = len(chunks) - len(new_chunks)

    # 2. Batch embedding generation in batches of ~64
    if new_chunks:
        texts_to_embed = [c["embeddable_text"] for c in new_chunks]
        logger.info(f"Embedding {len(texts_to_embed)} chunks in batches of {batch_size}...")
        embeddings = provider.embed_batch(texts_to_embed, batch_size=batch_size)

        is_postgres = not engine.url.drivername.startswith("sqlite")

        for idx, (chunk_data, vec) in enumerate(zip(new_chunks, embeddings)):
            try:
                if is_postgres:
                    # Raw SQL for ON CONFLICT (content_hash) DO NOTHING
                    sql = text("""
                        INSERT INTO rag_chunks (
                            id, content_hash, document_id, chunk_index, total_chunks,
                            title, section_heading, source, publisher, citation, url,
                            fy, topic, effective_date, jurisdiction, content, tags,
                            embedding, embedding_model, is_active, created_at
                        ) VALUES (
                            :id, :content_hash, :document_id, :chunk_index, :total_chunks,
                            :title, :section_heading, :source, :publisher, :citation, :url,
                            :fy, :topic, :effective_date, :jurisdiction, :content, CAST(:tags AS json),
                            :embedding, :embedding_model, TRUE, NOW()
                        )
                        ON CONFLICT (content_hash) DO NOTHING;
                    """)
                    import json
                    db.execute(sql, {
                        "id": chunk_data["id"],
                        "content_hash": chunk_data["content_hash"],
                        "document_id": chunk_data["document_id"],
                        "chunk_index": chunk_data["chunk_index"],
                        "total_chunks": chunk_data["total_chunks"],
                        "title": chunk_data["title"],
                        "section_heading": chunk_data["section_heading"],
                        "source": chunk_data["source"],
                        "publisher": chunk_data["publisher"],
                        "citation": chunk_data["citation"],
                        "url": chunk_data["url"],
                        "fy": chunk_data["fy"],
                        "topic": chunk_data["topic"],
                        "effective_date": chunk_data["effective_date"],
                        "jurisdiction": chunk_data["jurisdiction"],
                        "content": chunk_data["content"],
                        "tags": json.dumps(chunk_data["tags"]),
                        "embedding": vec,
                        "embedding_model": provider.model_name
                    })
                else:
                    # SQLite fallback: OR IGNORE / check
                    new_rec = RAGChunk(
                        id=chunk_data["id"],
                        content_hash=chunk_data["content_hash"],
                        document_id=chunk_data["document_id"],
                        chunk_index=chunk_data["chunk_index"],
                        total_chunks=chunk_data["total_chunks"],
                        title=chunk_data["title"],
                        section_heading=chunk_data["section_heading"],
                        source=chunk_data["source"],
                        publisher=chunk_data["publisher"],
                        citation=chunk_data["citation"],
                        url=chunk_data["url"],
                        fy=chunk_data["fy"],
                        topic=chunk_data["topic"],
                        effective_date=chunk_data["effective_date"],
                        jurisdiction=chunk_data["jurisdiction"],
                        content=chunk_data["content"],
                        tags=chunk_data["tags"],
                        embedding=vec,
                        embedding_model=provider.model_name,
                        is_active=True
                    )
                    db.add(new_rec)

                inserted_count += 1
            except Exception as insert_err:
                logger.error(f"Failed to insert chunk {chunk_data['id']}: {insert_err}")
                db.rollback()
                continue

        try:
            db.commit()
            logger.info(f"Successfully committed {inserted_count} new chunks to database.")
        except Exception as commit_err:
            db.rollback()
            logger.error(f"Failed to commit batch: {commit_err}")
            raise commit_err

    # 3. High-Priority Lifecycle: Deactivate superseded documents (keeps audit trail)
    superseded_doc_ids = [
        doc["id"] for doc in OFFICIAL_FINANCIAL_CORPUS
        if doc.get("superseded_by") or doc.get("is_active") is False
    ]
    if superseded_doc_ids:
        try:
            deactivated = db.query(RAGChunk).filter(
                RAGChunk.document_id.in_(superseded_doc_ids),
                RAGChunk.is_active == True
            ).update({"is_active": False}, synchronize_session=False)
            db.commit()
            if deactivated:
                logger.info(f"Deactivated {deactivated} chunks from {len(superseded_doc_ids)} superseded documents.")
        except Exception as deact_err:
            logger.warning(f"Error deactivating superseded chunks: {deact_err}")

    # 4. High-Priority Lifecycle: Purge orphaned chunks for modified documents
    active_chunk_ids_by_doc: Dict[str, Set[str]] = {}
    for c in chunks:
        active_chunk_ids_by_doc.setdefault(c["document_id"], set()).add(c["id"])

    orphaned_count = 0
    try:
        for doc_id, valid_ids in active_chunk_ids_by_doc.items():
            orphans = db.query(RAGChunk).filter(
                RAGChunk.document_id == doc_id,
                ~RAGChunk.id.in_(valid_ids)
            ).all()
            for o in orphans:
                db.delete(o)
                orphaned_count += 1
        if orphaned_count > 0:
            db.commit()
            logger.info(f"Purged {orphaned_count} orphaned chunk(s) from edited documents.")
    except Exception as orphan_err:
        logger.warning(f"Error checking orphaned chunks: {orphan_err}")

    if close_db_at_end:
        db.close()

    summary = {
        "total_corpus_docs": len(OFFICIAL_FINANCIAL_CORPUS),
        "total_chunks_generated": len(chunks),
        "new_chunks_inserted": inserted_count,
        "existing_chunks_skipped": skipped_count,
        "orphaned_chunks_purged": orphaned_count,
        "embedding_model": provider.model_name,
        "status": "success"
    }
    logger.info(f"Offline ingestion complete: {summary}")
    return summary


if __name__ == "__main__":
    print("=" * 60)
    print("FINPILOT OFFLINE STATUTORY CORPUS INGESTION")
    print("=" * 60)
    report = run_offline_ingest()
    print("\n" + "=" * 60)
    print("FINPILOT OFFLINE INGESTION REPORT")
    print("=" * 60)
    for k, v in report.items():
        print(f"{k}: {v}")
    print("=" * 60)
