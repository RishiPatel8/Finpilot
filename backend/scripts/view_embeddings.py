"""
FinPilot Vector Embeddings Viewer CLI.
Run this script to inspect live vector embeddings for any financial chunk or text query.

Usage:
    python scripts/view_embeddings.py                  # Views top statutory chunk vectors
    python scripts/view_embeddings.py "tax on 15 LPA"  # Embeds and shows similarity for a custom query
"""

import sys
import math
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from app.rag.embeddings import get_embedding_provider
from app.rag.store import RAGKnowledgeStore

def l2_norm(vec):
    return math.sqrt(sum(x * x for x in vec))

def cosine_sim(v1, v2):
    dot = sum(a * b for a, b in zip(v1, v2))
    n1, n2 = l2_norm(v1), l2_norm(v2)
    return dot / (n1 * n2) if n1 > 0 and n2 > 0 else 0.0

def main():
    query_text = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else None

    provider = get_embedding_provider()
    store = RAGKnowledgeStore(embedding_provider=provider)
    store.ingest_corpus()

    print("=" * 70)
    print("FINPILOT VECTOR EMBEDDING INSPECTOR")
    print(f"Model: {provider.model_name} | Vector Length: {getattr(provider, 'dim', 768)} dimensions")
    print(f"Total Stored Statutory Chunks: {len(store.chunks)}")
    print("=" * 70)

    if query_text:
        print(f"\n[QUERY VECTOR]")
        print(f"Text: '{query_text}'")
        q_vec = provider.embed_text(query_text)
        print(f"Dimensions: {len(q_vec)}")
        print(f"First 12 floats: {[round(float(x), 5) for x in q_vec[:12]]}")
        print(f"Vector L2 Norm:  {l2_norm(q_vec):.4f}")

        print("\n" + "-" * 70)
        print("TOP 3 MOST SIMILAR CHUNKS BY COSINE SIMILARITY")
        print("-" * 70)
        scored = []
        for c in store.chunks:
            cos = cosine_sim(q_vec, c.get("embedding", []))
            scored.append((cos, c))
        scored.sort(key=lambda x: x[0], reverse=True)

        for rank, (score, c) in enumerate(scored[:3], 1):
            print(f"\n#{rank} [Cosine Similarity: {score:.4f}]")
            print(f"   Title:    {c.get('title')}")
            print(f"   Citation: {c.get('citation')}")
            print(f"   FY:       {c.get('fy')}")
            print(f"   Excerpt:  {c.get('content', '')[:130]}...")
    else:
        print("\n[SAMPLE STORED CHUNK EMBEDDINGS]")
        for i, c in enumerate(store.chunks[:3], 1):
            vec = c.get("embedding", [])
            print(f"\nChunk #{i}: {c.get('title')}")
            print(f"   Citation:        {c.get('citation')}")
            print(f"   Vector Dim:      {len(vec)} floats")
            print(f"   First 10 floats: {[round(float(x), 5) for x in vec[:10]]}")
            print(f"   Norm:            {l2_norm(vec):.4f}")

    print("\n" + "=" * 70)
    print("Tip: Full JSON export file available at: data/sample_embeddings.json")
    print("=" * 70)

if __name__ == "__main__":
    main()
