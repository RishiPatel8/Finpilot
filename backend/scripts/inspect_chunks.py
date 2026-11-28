"""
FinPilot RAG Chunk Inspector CLI.

Usage:
    python scripts/inspect_chunks.py
    python scripts/inspect_chunks.py --topic tax
    python scripts/inspect_chunks.py --id doc-tax-115bac
    python scripts/inspect_chunks.py --detail
"""

import sys
import argparse
from pathlib import Path

backend_root = Path(__file__).resolve().parent.parent
if str(backend_root) not in sys.path:
    sys.path.insert(0, str(backend_root))

from app.db.session import SessionLocal, engine
from app.models.rag import RAGChunk


def inspect_chunks(topic=None, chunk_id=None, show_detail=False, show_vectors=False):
    db = SessionLocal()
    try:
        q = db.query(RAGChunk)
        if topic:
            q = q.filter(RAGChunk.topic == topic)
        if chunk_id:
            q = q.filter(RAGChunk.document_id.like(f"%{chunk_id}%"))

        chunks = q.order_by(RAGChunk.document_id, RAGChunk.chunk_index).all()

        print("\n" + "=" * 90)
        print(f"FINPILOT RAG CHUNKS INSPECTOR (Database: {engine.url.drivername} - {engine.url.database})")
        print(f"Found {len(chunks)} chunk(s)" + (f" for topic='{topic}'" if topic else "") + (f" for id='{chunk_id}'" if chunk_id else ""))
        print("=" * 90)

        for i, c in enumerate(chunks, 1):
            tokens = len(c.content.split()) * 4 // 3  # approx tokens
            vec = c.embedding or []
            print(f"\n[{i:02d}] ID: {c.id}")
            print(f"     Document ID     : {c.document_id} (Chunk {c.chunk_index + 1}/{c.total_chunks})")
            print(f"     Section Heading : {c.section_heading}")
            print(f"     Source / Pub    : {c.source}")
            print(f"     Financial Year  : {c.fy} | Effective: {c.effective_date} | Topic: {c.topic}")
            print(f"     Content Hash    : {c.content_hash}")
            print(f"     Embedding Model : {c.embedding_model} (dim: {len(vec)})")

            if show_vectors and vec:
                import math
                norm = math.sqrt(sum(x * x for x in vec))
                preview_floats = ", ".join(f"{x:+.6f}" for x in vec[:8])
                print(f"     Vector Norm     : {norm:.4f} (unit normalized)")
                print(f"     Vector [0..7]   : [{preview_floats}, ...]")
                print(f"     Vector Min / Max: {min(vec):+.6f} / {max(vec):+.6f}")

            if show_detail:
                print("     --- CONTENT START ---")
                for line in c.content.split("\n"):
                    print(f"     {line}")
                print("     --- CONTENT END ---")
            else:
                preview = c.content.replace("\n", " ")[:140]
                print(f"     Preview         : {preview}...")

        print("\n" + "=" * 90)
        print("Tip: Run with '--show-vectors' to display vector dimensions, float samples, and norm.")
        print("     Run with '--detail' to view the full chunk body text.")
        print("=" * 90 + "\n")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inspect RAG chunks stored in the database.")
    parser.add_argument("--topic", help="Filter chunks by topic (tax, banking, investment, retirement, debt)")
    parser.add_argument("--id", help="Filter by document ID (e.g. 115bac, dicgc, liquid)")
    parser.add_argument("--detail", action="store_true", help="Show full content text for each chunk")
    parser.add_argument("--show-vectors", action="store_true", help="Display vector embedding floats and norm")
    args = parser.parse_args()

    inspect_chunks(topic=args.topic, chunk_id=args.id, show_detail=args.detail, show_vectors=args.show_vectors)
