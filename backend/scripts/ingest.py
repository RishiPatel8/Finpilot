"""
Separate Offline Ingestion Script for FinPilot RAG Knowledge Pipeline.

Requirements:
- 3.1: Separate offline ingest script, NOT run at server start.
- 3.7: content_hash computed; ingest is re-runnable with ON CONFLICT DO NOTHING.
- 3.8: Embeddings generated in batches (~64) with exponential retry/backoff on 429.
- 3.10: embedding_model name stored on each chunk row.
- Production-grade lifecycle maintenance:
  * Uses data/corpus_v2.jsonl as the primary source of truth.
  * Ingests into rag_documents table.
  * Ingests into rag_chunks table with populated, weighted tsv.
  * Marks superseded documents as is_active = False.
  * Purges orphaned chunks when documents are edited or re-chunked.
"""

import sys
import os
import json
from pathlib import Path
from typing import Optional, Dict, Set, List, Any

# Ensure backend root is on sys.path
backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

import logging
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.db.session import engine, SessionLocal
from app.rag.chunker import RecursiveDocumentChunker
from app.rag.embeddings import get_embedding_provider, BaseEmbeddingProvider
from app.models.rag import RAGChunk, RAGDocument

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("finpilot.scripts.ingest")


def load_corpus() -> List[Dict[str, Any]]:
    """Loads corpus documents from data/corpus_v2.jsonl if present, else fallback to corpus.py."""
    repo_root = backend_root.parent
    corpus_file = repo_root / "data" / "corpus_v2.jsonl"
    
    docs = []
    if corpus_file.exists():
        logger.info(f"Loading corpus from primary source: {corpus_file}")
        with open(corpus_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    docs.append(json.loads(line))
        logger.info(f"Loaded {len(docs)} documents from {corpus_file}")
    else:
        logger.warning(f"corpus_v2.jsonl not found at {corpus_file}. Falling back to OFFICIAL_FINANCIAL_CORPUS.")
        from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS
        docs = OFFICIAL_FINANCIAL_CORPUS

    return docs


def run_offline_ingest(
    db: Optional[Session] = None,
    batch_size: int = 64,
    provider: Optional[BaseEmbeddingProvider] = None
) -> dict:
    from app.db.session import Base
    # Ensure all tables exist (rag_documents, rag_chunks, rag_misses, usage_log)
    Base.metadata.create_all(bind=engine)

    # Auto-migrate columns if on existing tables
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE rag_chunks ADD COLUMN is_active BOOLEAN DEFAULT 1;"))
            conn.commit()
    except Exception:
        pass

    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE rag_chunks ADD COLUMN source_type VARCHAR(32) DEFAULT 'statute';"))
            conn.commit()
    except Exception:
        pass

    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE rag_chunks ADD COLUMN review_by VARCHAR(32);"))
            conn.commit()
    except Exception:
        pass

    close_db_at_end = False
    if db is None:
        db = SessionLocal()
        close_db_at_end = True

    provider = provider or get_embedding_provider()
    chunker = RecursiveDocumentChunker(chunk_size_tokens=180, overlap_tokens=60)
    corpus = load_corpus()

    logger.info(f"Starting offline ingestion with embedding provider: {provider.model_name}")
    logger.info(f"Corpus documents count: {len(corpus)}")

    # 1. Sync rag_documents table
    is_postgres = not engine.url.drivername.startswith("sqlite")
    for doc in corpus:
        doc_id = str(doc.get("id"))
        tags_json = doc.get("tags", [])
        if is_postgres:
            doc_sql = text("""
                INSERT INTO rag_documents (
                    id, title, source, publisher, citation, url, jurisdiction, topic,
                    source_type, effective_date, valid_from, review_by, superseded_by,
                    verification, fy, content, tags, created_at
                ) VALUES (
                    :id, :title, :source, :publisher, :citation, :url, :jurisdiction, :topic,
                    :source_type, :effective_date, :valid_from, :review_by, :superseded_by,
                    :verification, :fy, :content, CAST(:tags AS json), NOW()
                )
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    review_by = EXCLUDED.review_by,
                    verification = EXCLUDED.verification,
                    superseded_by = EXCLUDED.superseded_by;
            """)
            db.execute(doc_sql, {
                "id": doc_id,
                "title": doc.get("title", ""),
                "source": doc.get("source") or doc.get("publisher", ""),
                "publisher": doc.get("publisher") or doc.get("source", ""),
                "citation": doc.get("citation", ""),
                "url": doc.get("url", ""),
                "jurisdiction": doc.get("jurisdiction", "IN"),
                "topic": doc.get("topic", "general"),
                "source_type": doc.get("source_type", "statute"),
                "effective_date": doc.get("effective_date"),
                "valid_from": doc.get("valid_from"),
                "review_by": doc.get("review_by"),
                "superseded_by": doc.get("superseded_by"),
                "verification": doc.get("verification"),
                "fy": doc.get("fy"),
                "content": doc.get("content", ""),
                "tags": json.dumps(tags_json)
            })
        else:
            # SQLite upsert
            existing_doc = db.query(RAGDocument).filter_by(id=doc_id).first()
            if not existing_doc:
                db_doc = RAGDocument(
                    id=doc_id,
                    title=doc.get("title", ""),
                    source=doc.get("source") or doc.get("publisher", ""),
                    publisher=doc.get("publisher") or doc.get("source", ""),
                    citation=doc.get("citation", ""),
                    url=doc.get("url", ""),
                    jurisdiction=doc.get("jurisdiction", "IN"),
                    topic=doc.get("topic", "general"),
                    source_type=doc.get("source_type", "statute"),
                    effective_date=doc.get("effective_date"),
                    valid_from=doc.get("valid_from"),
                    review_by=doc.get("review_by"),
                    superseded_by=doc.get("superseded_by"),
                    verification=doc.get("verification"),
                    fy=doc.get("fy"),
                    content=doc.get("content", ""),
                    tags=tags_json
                )
                db.add(db_doc)
            else:
                existing_doc.title = doc.get("title", "")
                existing_doc.content = doc.get("content", "")
                existing_doc.review_by = doc.get("review_by")
                existing_doc.verification = doc.get("verification")
                existing_doc.superseded_by = doc.get("superseded_by")
    db.commit()
    logger.info(f"Synced {len(corpus)} documents into rag_documents table.")

    # 2. Chunking
    chunks = chunker.chunk_corpus(corpus)
    logger.info(f"Generated {len(chunks)} structure-aware chunks using tiktoken.")

    # Check existing hashes in DB to skip unnecessary embedding calls
    existing_hashes: Set[str] = set()
    try:
        rows = db.query(RAGChunk.content_hash).all()
        existing_hashes = {r[0] for r in rows if r[0]}
        logger.info(f"Found {len(existing_hashes)} existing chunks in database.")
    except Exception as e:
        logger.warning(f"Could not query existing hashes: {e}")

    new_chunks = [c for c in chunks if c["content_hash"] not in existing_hashes]
    logger.info(f"New chunks to embed and insert: {len(new_chunks)} (Skipping {len(chunks) - len(new_chunks)} already indexed)")

    inserted_count = 0
    skipped_count = len(chunks) - len(new_chunks)

    # 3. Batch embedding generation in batches of ~64
    if new_chunks:
        texts_to_embed = [c["embeddable_text"] for c in new_chunks]
        logger.info(f"Embedding {len(texts_to_embed)} chunks in batches of {batch_size}...")
        embeddings = provider.embed_batch(texts_to_embed, batch_size=batch_size)

        for idx, (chunk_data, vec) in enumerate(zip(new_chunks, embeddings)):
            try:
                tags_list = chunk_data.get("tags", [])
                tags_str = " ".join([str(t) for t in tags_list])
                title_val = chunk_data.get("title", "")
                content_val = chunk_data.get("content", "")

                if is_postgres:
                    sql = text("""
                        INSERT INTO rag_chunks (
                            id, content_hash, document_id, chunk_index, total_chunks,
                            title, section_heading, source, publisher, citation, url,
                            fy, topic, source_type, review_by, effective_date, jurisdiction, content, tags,
                            embedding, embedding_model, tsv, is_active, created_at
                        ) VALUES (
                            :id, :content_hash, :document_id, :chunk_index, :total_chunks,
                            :title, :section_heading, :source, :publisher, :citation, :url,
                            :fy, :topic, :source_type, :review_by, :effective_date, :jurisdiction, :content, CAST(:tags AS json),
                            :embedding, :embedding_model,
                            setweight(to_tsvector('english', coalesce(:title, '')), 'A') ||
                            setweight(to_tsvector('english', coalesce(:tags_str, '')), 'B') ||
                            setweight(to_tsvector('english', coalesce(:content, '')), 'C'),
                            TRUE, NOW()
                        )
                        ON CONFLICT (content_hash) DO NOTHING;
                    """)
                    db.execute(sql, {
                        "id": chunk_data["id"],
                        "content_hash": chunk_data["content_hash"],
                        "document_id": chunk_data["document_id"],
                        "chunk_index": chunk_data["chunk_index"],
                        "total_chunks": chunk_data["total_chunks"],
                        "title": title_val,
                        "section_heading": chunk_data.get("section_heading", title_val),
                        "source": chunk_data.get("source", ""),
                        "publisher": chunk_data.get("publisher", ""),
                        "citation": chunk_data.get("citation", ""),
                        "url": chunk_data.get("url", ""),
                        "fy": chunk_data.get("fy"),
                        "topic": chunk_data.get("topic", "general"),
                        "source_type": chunk_data.get("source_type", "statute"),
                        "review_by": chunk_data.get("review_by"),
                        "effective_date": chunk_data.get("effective_date"),
                        "jurisdiction": chunk_data.get("jurisdiction", "IN"),
                        "content": content_val,
                        "tags": json.dumps(tags_list),
                        "tags_str": tags_str,
                        "embedding": vec,
                        "embedding_model": provider.model_name
                    })
                else:
                    # SQLite weighted TSV representation
                    tsv_repr = f"title:{title_val} tags:{tags_str} content:{content_val}"
                    new_rec = RAGChunk(
                        id=chunk_data["id"],
                        content_hash=chunk_data["content_hash"],
                        document_id=chunk_data["document_id"],
                        chunk_index=chunk_data["chunk_index"],
                        total_chunks=chunk_data["total_chunks"],
                        title=title_val,
                        section_heading=chunk_data.get("section_heading", title_val),
                        source=chunk_data.get("source", ""),
                        publisher=chunk_data.get("publisher", ""),
                        citation=chunk_data.get("citation", ""),
                        url=chunk_data.get("url", ""),
                        fy=chunk_data.get("fy"),
                        topic=chunk_data.get("topic", "general"),
                        source_type=chunk_data.get("source_type", "statute"),
                        review_by=chunk_data.get("review_by"),
                        effective_date=chunk_data.get("effective_date"),
                        jurisdiction=chunk_data.get("jurisdiction", "IN"),
                        content=content_val,
                        tags=tags_list,
                        embedding=vec,
                        embedding_model=provider.model_name,
                        tsv=tsv_repr,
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

    # 4. Deactivate superseded documents
    superseded_doc_ids = [
        str(doc["id"]) for doc in corpus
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

    # 5. Purge orphaned chunks for edited documents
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

    total_active_chunks = db.query(RAGChunk).filter(RAGChunk.is_active == True).count()
    total_docs = db.query(RAGDocument).count()

    if close_db_at_end:
        db.close()

    summary = {
        "total_corpus_docs": len(corpus),
        "total_documents_in_db": total_docs,
        "total_chunks_generated": len(chunks),
        "total_active_chunks_in_db": total_active_chunks,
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
