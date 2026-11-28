from typing import List, Dict, Any, Optional
from app.rag.store import rag_store
from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS
from app.core.config import settings

# Backward compatibility export
APPROVED_KNOWLEDGE_DOCUMENTS = OFFICIAL_FINANCIAL_CORPUS


class KnowledgeRetriever:
    """
    RAG retrieval engine matching user financial queries against approved statutory source documents
    using two-stage hybrid search (semantic vector + sparse lexical with Reciprocal Rank Fusion k=60)
    and Cross-Encoder reranking.
    """

    @classmethod
    def search(
        cls,
        query: str,
        top_k: Optional[int] = None,
        initial_top_k: Optional[int] = None,
        topic: Optional[str] = None,
        min_score: Optional[float] = None,
        use_reranker: bool = True,
        user_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        return rag_store.search(
            query=query,
            top_k=top_k or getattr(settings, "RAG_TOP_K", 4),
            initial_top_k=initial_top_k or getattr(settings, "RAG_CANDIDATES", 20),
            topic=topic,
            min_score=min_score if min_score is not None else getattr(settings, "RAG_MIN_COSINE", 0.65),
            use_reranker=use_reranker,
            user_id=user_id
        )
