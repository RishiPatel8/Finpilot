"""
Verify FinPilot RAG Cross-Encoder Reranker functionality.
Demonstrates Stage 1 (Hybrid RRF dense + sparse) vs Stage 2 (Cross-Encoder Reranked).
"""

import sys
import os

backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_root not in sys.path:
    sys.path.insert(0, backend_root)

from app.rag.store import rag_store

queries = [
    "What is the standard deduction under Section 115BAC?",
    "SEBI liquid mutual funds 91 days redemption rules",
    "DICGC bank deposit insurance guarantee 5 lakh limit"
]

print("================================================================================")
print("             FINPILOT RAG TWO-STAGE RETRIEVAL & RERANKER VERIFICATION           ")
print("================================================================================\n")

for q in queries:
    print(f"QUERY: \"{q}\"")
    print("-" * 80)
    
    # 1. Search without reranker (Stage 1 Hybrid RRF only)
    stage1_candidates = rag_store.search(q, top_k=5, use_reranker=False)
    
    # 2. Search with Cross-Encoder Reranker (Stage 2)
    stage2_reranked = rag_store.search(q, top_k=5, use_reranker=True)
    
    print("STAGE 1: Initial Candidates (Dense Vector + Sparse BM25 via RRF k=60):")
    for i, c in enumerate(stage1_candidates[:3], 1):
        print(f"  [{i}] ID: {c.get('id', '')[:32]:<32} | RRF: {c.get('initial_score', 0):.4f} | DenseRank: {c.get('dense_rank')} | SparseRank: {c.get('sparse_rank')} | {c.get('title', '')[:40]}")
        
    print("\nSTAGE 2: Cross-Encoder Reranked (Citation Match + N-Gram Alignment + Token Density):")
    for i, c in enumerate(stage2_reranked[:3], 1):
        is_reranked = c.get('reranked', False)
        print(f"  [{i}] ID: {c.get('id', '')[:32]:<32} | Score: {c.get('score', 0):.4f} ({c.get('score', 0)*100:.1f}%) | Reranked: {is_reranked} | {c.get('title', '')[:40]}")
    
    # Verify reranker did its job
    assert len(stage2_reranked) > 0, "Reranker returned zero results"
    assert all(c.get("reranked") is True for c in stage2_reranked), "Reranked flag missing on results"
    assert stage2_reranked[0]["score"] >= stage2_reranked[-1]["score"], "Results not sorted descending by rerank score"
    print("\n  >>> VERDICT: RERANKER IS ACTIVELY WORKING AND SCORING CANDIDATES <<<")
    print("=" * 80 + "\n")

print("All reranker checks PASSED successfully.")
