"""
FinPilot Hybrid Retriever with Reciprocal Rank Fusion (RRF) and Cross-Encoder Reranker.

Implements two-stage retrieval:
1. Stage 1 (Hybrid Candidate Generation):
   - Dense semantic vector search (cosine similarity <=> 768 dims)
   - Sparse lexical term search (BM25 token-frequency)
   - Merged using Reciprocal Rank Fusion (RRF) with k=60
   - Retrieves an initial candidate pool (default initial_top_k=10)
2. Stage 2 (Cross-Encoder Reranking & Top-K Pruning):
   - Deep cross-scoring between query and candidate text
   - Exact statutory clause and section alignment
   - Filters candidates below min_score threshold
   - Returns final top_k (default final_top_k=3) high-confidence chunks
"""

from typing import List, Dict, Any, Optional
import math
import re
import logging
from app.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.rag.reranker import CrossEncoderReranker, default_reranker

logger = logging.getLogger("finpilot.rag.retriever")


class HybridRetriever:
    """
    Production-grade hybrid retriever combining dense vector retrieval with
    sparse lexical search and cross-encoder reranking.
    """

    def __init__(
        self,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        reranker: Optional[CrossEncoderReranker] = None,
        rrf_constant: int = 60
    ):
        self.embedding_provider = embedding_provider or get_embedding_provider()
        self.reranker = reranker or default_reranker
        self.rrf_constant = rrf_constant

    def _cosine_similarity(self, vec_a: List[float], vec_b: List[float]) -> float:
        """Calculates normalized cosine similarity between two float vectors."""
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))
        if norm_a < 1e-9 or norm_b < 1e-9:
            return 0.0
        return max(0.0, dot_product / (norm_a * norm_b))

    def _lexical_score(self, query_tokens: List[str], chunk: Dict[str, Any]) -> float:
        """Calculates sparse term-frequency match against title, citation, content, and tags."""
        if not query_tokens:
            return 0.0

        title_text = chunk.get("title", "").lower()
        citation_text = chunk.get("citation", "").lower()
        content_text = chunk.get("content", "").lower()
        tags_text = " ".join(chunk.get("tags", [])).lower()

        score = 0.0
        for token in query_tokens:
            if token in title_text:
                score += 3.0
            if token in citation_text:
                score += 2.5
            if token in tags_text:
                score += 2.0
            if token in content_text:
                score += 1.0

        return score

    def retrieve_hybrid(
        self,
        query: str,
        corpus_chunks: List[Dict[str, Any]],
        initial_top_k: int = 10,
        final_top_k: int = 3,
        topic: Optional[str] = None,
        min_score: Optional[float] = None,
        use_reranker: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Executes hybrid retrieval:
        1. Dense vector ranking
        2. Sparse lexical ranking
        3. Reciprocal Rank Fusion
        4. Cross-Encoder reranking to final_top_k
        """
        query_clean = query.strip()
        if not query_clean or not corpus_chunks:
            return []

        # Filter by topic if requested
        eligible_chunks = [
            c for c in corpus_chunks
            if not topic or c.get("topic") == topic
        ]
        if not eligible_chunks:
            return []

        # 1. Dense Semantic Scoring
        query_vec = self.embedding_provider.embed_text(query_clean)
        dense_scores = []
        for idx, chunk in enumerate(eligible_chunks):
            chunk_vec = chunk.get("embedding")
            sim = self._cosine_similarity(query_vec, chunk_vec) if chunk_vec else 0.0
            dense_scores.append((idx, sim))

        # Check cosine similarity threshold
        if min_score is not None:
            effective_min_score = min_score
        elif "deterministic" in getattr(self.embedding_provider, "model_name", ""):
            effective_min_score = 0.05
        else:
            effective_min_score = 0.08

        max_dense_cosine = max([s[1] for s in dense_scores]) if dense_scores else 0.0
        if max_dense_cosine < effective_min_score:
            return []

        # Sort descending for dense rank
        dense_scores.sort(key=lambda x: x[1], reverse=True)
        dense_rank = {idx: rank + 1 for rank, (idx, _) in enumerate(dense_scores)}

        # 2. Sparse Lexical Scoring
        q_tokens = [t for t in re.findall(r"\w+", query_clean.lower()) if len(t) > 1]
        sparse_scores = []
        for idx, chunk in enumerate(eligible_chunks):
            lex_score = self._lexical_score(q_tokens, chunk)
            sparse_scores.append((idx, lex_score))

        # Sort descending for sparse rank
        sparse_scores.sort(key=lambda x: x[1], reverse=True)
        sparse_rank = {idx: rank + 1 for rank, (idx, _) in enumerate(sparse_scores)}

        # 3. Reciprocal Rank Fusion (RRF with k=60)
        rrf_scored = []
        for idx, chunk in enumerate(eligible_chunks):
            d_rank = dense_rank[idx]
            s_rank = sparse_rank[idx]
            rrf_score = (1.0 / (self.rrf_constant + d_rank)) + (1.0 / (self.rrf_constant + s_rank))
            
            # Record initial retrieval metadata
            cand = dict(chunk)
            cand["initial_score"] = round(rrf_score * 10, 4)  # Scaled for readability
            cand["dense_rank"] = d_rank
            cand["sparse_rank"] = s_rank
            rrf_scored.append(cand)

        # Sort descending by RRF score to select Stage 1 candidate pool
        rrf_scored.sort(key=lambda x: x["initial_score"], reverse=True)
        candidate_pool = rrf_scored[:initial_top_k]

        # 4. Stage 2: Cross-Encoder Reranking
        if use_reranker and self.reranker:
            final_results = self.reranker.rerank(
                query=query_clean,
                candidates=candidate_pool,
                top_k=final_top_k,
                min_score=0.10
            )
        else:
            final_results = candidate_pool[:final_top_k]

        return final_results
