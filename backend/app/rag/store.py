from typing import List, Dict, Any, Optional
import math
import re
import logging
from sqlalchemy import text, cast, String
from app.core.config import settings
from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS
from app.rag.cleaner import clean_statutory_text
from app.rag.chunker import RecursiveDocumentChunker
from app.rag.embeddings import get_embedding_provider, BaseEmbeddingProvider
from app.rag.retriever import HybridRetriever
from app.rag.reranker import CrossEncoderReranker, default_reranker
from app.models.rag import RAGChunk, StatutoryChunk, RAGMiss
from app.db.session import engine, SessionLocal

logger = logging.getLogger("finpilot.rag.store")


def sanitize_document_text(text_input: str) -> str:
    """Clean text using the dedicated cleaning pipeline."""
    return clean_statutory_text(text_input)


class RAGKnowledgeStore:
    """
    Production RAG Knowledge Store.
    When PostgreSQL is configured, queries execute directly in PostgreSQL
    using native pgvector HNSW cosine search + GIN tsvector full-text search merged via RRF (k=60).
    Threshold is applied to cosine similarity (RAG_MIN_COSINE), and misses are logged to rag_misses.
    """

    def __init__(
        self,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        chunker: Optional[RecursiveDocumentChunker] = None,
        reranker: Optional[CrossEncoderReranker] = None
    ):
        if embedding_provider is None:
            # Match active embedding provider to the vector space stored in database
            try:
                with SessionLocal() as db:
                    first_chunk = db.query(RAGChunk).filter(RAGChunk.is_active.is_(True)).first()
                    if first_chunk and first_chunk.embedding_model and "deterministic" in str(first_chunk.embedding_model).lower():
                        from app.rag.embeddings import DeterministicEmbeddingProvider
                        self.embedding_provider = DeterministicEmbeddingProvider()
                    else:
                        self.embedding_provider = get_embedding_provider()
            except Exception:
                self.embedding_provider = get_embedding_provider()
        else:
            self.embedding_provider = embedding_provider
        self.chunker = chunker or RecursiveDocumentChunker(chunk_size_tokens=180, overlap_tokens=60)
        self.reranker = reranker or default_reranker
        self.retriever = HybridRetriever(
            embedding_provider=self.embedding_provider,
            reranker=self.reranker
        )
        self.chunks: List[Dict[str, Any]] = []
        self._is_ingested = False

    def ingest_corpus(self, force: bool = False):
        """In-memory ingestion for fallback / SQLite environments."""
        if self._is_ingested and not force:
            return

        self.chunks.clear()

        # 1. Primary path: Load already stored and embedded chunks directly from Neon / PostgreSQL
        if not force:
            try:
                with SessionLocal() as db:
                    db_chunks = db.query(RAGChunk).filter(RAGChunk.is_active.is_(True)).all()
                    if db_chunks:
                        self.chunks = [c.to_dict() for c in db_chunks]
                        self._is_ingested = True
                        logger.info(
                            f"Loaded {len(self.chunks)} precomputed RAG chunks with existing vector embeddings from Neon database. "
                            f"Zero external embedding calls required on server restart."
                        )
                        return
            except Exception as e:
                logger.debug(f"Could not load precomputed chunks from DB: {e}")

        # 2. Offline fallback: Only re-chunk and re-embed if DB is empty or force=True
        raw_chunks = self.chunker.chunk_corpus(OFFICIAL_FINANCIAL_CORPUS)

        texts_to_embed = [f"{c['title']}. {c['citation']}. {c['content']}" for c in raw_chunks]
        embeddings = self.embedding_provider.embed_batch(texts_to_embed, batch_size=64)

        for chunk, emb in zip(raw_chunks, embeddings):
            chunk["embedding"] = emb
            self.chunks.append(chunk)

        # Also load active user statement chunks from the database
        try:
            with SessionLocal() as db:
                db_chunks = db.query(RAGChunk).filter(
                    RAGChunk.source_type == "user_statement",
                    RAGChunk.is_active.is_(True)
                ).all()
                for rc in db_chunks:
                    c_dict = rc.to_dict()
                    if not c_dict.get("embedding"):
                        c_dict["embedding"] = self.embedding_provider.embed_text(
                            f"{rc.title}. {rc.citation}. {rc.content}"
                        )
                    self.chunks.append(c_dict)
                logger.info(f"Loaded {len(db_chunks)} user statement RAG chunks into memory store.")
        except Exception as e:
            logger.debug(f"Could not load DB statement chunks into memory: {e}")

        self._is_ingested = True
        logger.info(f"RAG in-memory buffer ingested {len(self.chunks)} total chunks.")

    def log_miss(self, query: str, max_cosine: float, topic: Optional[str] = None):
        """Logs queries where max cosine similarity falls below threshold into rag_misses."""
        try:
            with SessionLocal() as db:
                miss = RAGMiss(
                    query=query,
                    max_cosine=str(round(max_cosine, 4)),
                    filter_topic=topic
                )
                db.add(miss)
                db.commit()
                logger.info(f"Logged RAG miss to rag_misses table: '{query}' (max_cosine={max_cosine:.4f})")
        except Exception as e:
            logger.debug(f"Failed to record rag_miss: {e}")

    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        initial_top_k: Optional[int] = None,
        topic: Optional[str] = None,
        min_score: Optional[float] = None,
        use_reranker: bool = True,
        user_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Executes hybrid retrieval:
        1. In Postgres: Executes native pgvector HNSW search + GIN tsvector full-text search.
        2. In SQLite/Memory fallback: Executes in-memory hybrid RRF search.
        3. Applies Cross-Encoder Reranker and top_k thresholding.
        4. Scopes user statement chunks strictly to the authenticated user_id.
        5. Logs to rag_misses if no candidate passes cosine threshold.
        """
        top_k = top_k or getattr(settings, "RAG_TOP_K", 4)
        initial_top_k = initial_top_k or getattr(settings, "RAG_CANDIDATES", 20)
        is_deterministic = (
            "deterministic" in str(self.embedding_provider.model_name).lower()
            or getattr(self.embedding_provider, "_quota_exhausted", False)
        )
        if min_score is not None:
            min_cosine = min_score
        elif is_deterministic:
            min_cosine = 0.05
        else:
            min_cosine = getattr(settings, "RAG_MIN_COSINE", 0.65)
        query_clean = query.strip()

        # Generate query embedding safely (catch cloud outages)
        query_vec = None
        dense_available = True
        try:
            query_vec = self.embedding_provider.embed_text(query_clean)
            if not query_vec or all(v == 0.0 for v in query_vec):
                dense_available = False
        except Exception as emb_err:
            logger.warning(f"Dense embedder unavailable ({emb_err}). Skipping dense search branch.")
            dense_available = False

        # 1. Native PostgreSQL / Neon RAG Execution
        if not engine.url.drivername.startswith("sqlite"):
            try:
                with SessionLocal() as db:
                    candidate_pool_size = max(initial_top_k, top_k * 3)

                    # Dense HNSW vector search (only if dense embedder is active)
                    dense_rows = []
                    if dense_available and query_vec:
                        dense_q = db.query(RAGChunk).filter(RAGChunk.is_active.is_(True))
                        if topic:
                            dense_q = dense_q.filter(RAGChunk.topic == topic)

                        # Scope user statement chunks to user_id
                        if user_id:
                            dense_q = dense_q.filter(
                                (RAGChunk.source_type != "user_statement") |
                                (cast(RAGChunk.tags, String).ilike(f"%user_{user_id}%"))
                            )
                        else:
                            dense_q = dense_q.filter(RAGChunk.source_type != "user_statement")

                        qvec_str = "[" + ",".join(str(x) for x in query_vec) + "]"
                        dense_rows = dense_q.order_by(
                            text("rag_chunks.embedding <=> :qvec")
                        ).params(qvec=qvec_str).limit(candidate_pool_size).all()

                    # Full-Text Search via PostgreSQL tsvector / plainto_tsquery
                    sparse_rows = []
                    try:
                        fts_sql = text("""
                            SELECT id,
                                   ts_rank_cd(
                                       to_tsvector('english', coalesce(title, '') || ' ' || coalesce(citation, '') || ' ' || coalesce(content, '')),
                                       plainto_tsquery('english', :q)
                                    ) AS rank
                            FROM rag_chunks
                            WHERE is_active = TRUE
                              AND (CAST(:topic AS VARCHAR) IS NULL OR topic = CAST(:topic AS VARCHAR))
                              AND (
                                  source_type != 'user_statement'
                                  OR (CAST(:uid AS VARCHAR) IS NOT NULL AND tags::text LIKE '%' || CAST(:uid_tag AS VARCHAR) || '%')
                              )
                              AND to_tsvector('english', coalesce(title, '') || ' ' || coalesce(citation, '') || ' ' || coalesce(content, '')) @@ plainto_tsquery('english', :q)
                            ORDER BY rank DESC
                            LIMIT :limit;
                        """)
                        fts_res = db.execute(
                            fts_sql,
                            {
                                "q": query_clean,
                                "topic": topic,
                                "limit": candidate_pool_size,
                                "uid": user_id,
                                "uid_tag": f"user_{user_id}" if user_id else ""
                            }
                        ).fetchall()
                        fts_ids = [r[0] for r in fts_res]
                        if fts_ids:
                            sparse_rows = db.query(RAGChunk).filter(
                                RAGChunk.id.in_(fts_ids),
                                RAGChunk.is_active.is_(True)
                            ).all()
                    except Exception as fts_err:
                        logger.debug(f"PostgreSQL FTS query note: {fts_err}")

                    # Combine via Reciprocal Rank Fusion (RRF with k=60)
                    dense_ranks = {r.id: idx + 1 for idx, r in enumerate(dense_rows)}
                    sparse_ranks = {r.id: idx + 1 for idx, r in enumerate(sparse_rows)}
                    all_candidates = {r.id: r for r in dense_rows + sparse_rows}

                    rrf_scored = []
                    max_observed_cosine = 0.0

                    for cid, chunk_obj in all_candidates.items():
                        d_r = dense_ranks.get(cid, 100)
                        s_r = sparse_ranks.get(cid, 100)
                        rrf = (1.0 / (60 + d_r)) + (1.0 / (60 + s_r))
                        cand_dict = chunk_obj.to_dict()
                        cand_dict["chunk_id"] = cand_dict.get("chunk_id") or cand_dict.get("id")
                        cand_dict["initial_score"] = round(rrf * 10, 4)

                        # Compute cosine similarity on the raw vector
                        emb = cand_dict.get("embedding")
                        if isinstance(emb, str):
                            try:
                                emb = json.loads(emb)
                            except Exception:
                                emb = [float(x) for x in emb.strip("[]() \t\n\r").split(",") if x.strip()]
                            cand_dict["embedding"] = emb
                        if emb and len(emb) == len(query_vec):
                            dot = sum(a * b for a, b in zip(query_vec, emb))
                            norm_q = math.sqrt(sum(a * a for a in query_vec)) or 1.0
                            norm_e = math.sqrt(sum(b * b for b in emb)) or 1.0
                            cos_sim = dot / (norm_q * norm_e)
                        else:
                            cos_sim = 0.0

                        cand_dict["cosine_similarity"] = cos_sim
                        if cos_sim > max_observed_cosine:
                            max_observed_cosine = cos_sim

                        rrf_scored.append(cand_dict)

                    rrf_scored.sort(key=lambda x: x["initial_score"], reverse=True)
                    top_candidates = rrf_scored[:candidate_pool_size]

                    # Filter candidates against cosine threshold (in hybrid mode) or preserve top lexical FTS matches
                    if dense_available and query_vec:
                        valid_candidates = [
                            c for c in top_candidates
                            if c.get("cosine_similarity", 0.0) >= min_cosine
                            or sparse_ranks.get(c.get("id"), 100) <= 5
                        ]
                    else:
                        valid_candidates = top_candidates

                    if not valid_candidates:
                        self.log_miss(query=query_clean, max_cosine=max_observed_cosine, topic=topic)
                        return []

                    if use_reranker and self.reranker:
                        rerank_min = min_score if min_score is not None else 0.20
                        reranked = self.reranker.rerank(
                            query=query_clean,
                            candidates=valid_candidates,
                            top_k=top_k,
                            min_score=rerank_min
                        )
                        if not reranked:
                            self.log_miss(query=query_clean, max_cosine=max_observed_cosine, topic=topic)
                        return reranked
                    return valid_candidates[:top_k]
            except Exception as pg_err:
                logger.debug(f"Neon/PostgreSQL RAG query fell back to in-memory store: {pg_err}")

        # 2. In-Memory Two-Stage Hybrid Fallback (SQLite / CI / Local Mock)
        if not self._is_ingested:
            self.ingest_corpus()

        # Scope corpus candidates by user_id
        scoped_chunks = [
            c for c in self.chunks
            if c.get("source_type") != "user_statement" or (user_id and f"user_{user_id}" in c.get("tags", []))
        ]

        results = self.retriever.retrieve_hybrid(
            query=query,
            corpus_chunks=scoped_chunks,
            initial_top_k=max(initial_top_k, top_k * 3),
            final_top_k=top_k,
            topic=topic,
            min_score=min_score,
            use_reranker=use_reranker
        )

        if not results:
            # Measure max cosine to record miss
            query_vec = self.embedding_provider.embed_text(query_clean)
            max_c = 0.0
            for c in self.chunks:
                emb = c.get("embedding")
                if isinstance(emb, str):
                    try:
                        emb = json.loads(emb)
                    except Exception:
                        emb = [float(x) for x in emb.strip("[]() \t\n\r").split(",") if x.strip()]
                    c["embedding"] = emb
                if emb and len(emb) == len(query_vec):
                    dot = sum(a * b for a, b in zip(query_vec, emb))
                    norm_q = math.sqrt(sum(a * a for a in query_vec)) or 1.0
                    norm_e = math.sqrt(sum(b * b for b in emb)) or 1.0
                    sim = dot / (norm_q * norm_e)
                    if sim > max_c:
                        max_c = sim
            self.log_miss(query=query_clean, max_cosine=max_c, topic=topic)

        return results


# Global singleton instance
rag_store = RAGKnowledgeStore()
