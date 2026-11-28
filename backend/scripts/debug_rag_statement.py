import sys
from pathlib import Path
import sqlite3

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

conn = sqlite3.connect(backend_dir / 'finpilot.db')
c = conn.cursor()

print("=== 1. STATEMENT IMPORT BATCHES ===")
c.execute("SELECT id, user_id, filename, total_rows, imported_rows, total_credits, total_debits, bank_name, closing_balance, created_at FROM statement_import_batches")
batches = c.fetchall()
print(f"Total batches: {len(batches)}")
for b in batches[-5:]:
    print(f"  Batch {b[0][:8]} | File: {b[2]} | Imported: {b[4]}/{b[3]} | Cr: {b[5]} | Dr: {b[6]} | Bank: {b[7]} | Bal: {b[8]}")

print("\n=== 2. TRANSACTIONS ===")
c.execute("SELECT COUNT(*) FROM transactions")
print(f"Total transactions: {c.fetchone()[0]}")
c.execute("SELECT date, amount, type, category, description, source_file FROM transactions ORDER BY date DESC LIMIT 10")
for t in c.fetchall():
    print(f"  {t[0]} | Rs.{t[1]} | {t[2]} | {t[3]} | {t[4]} | File: {t[5]}")

print("\n=== 3. RAG CHUNKS IN DB ===")
c.execute("SELECT COUNT(*) FROM rag_chunks")
total_chunks = c.fetchone()[0]
print(f"Total chunks in rag_chunks table: {total_chunks}")

c.execute("SELECT id, title, topic, source_type, citation, content FROM rag_chunks WHERE source_type='user_statement'")
stmt_chunks = c.fetchall()
print(f"User statement chunks in DB: {len(stmt_chunks)}")
for ch in stmt_chunks:
    print(f"\n  Chunk ID: {ch[0]}")
    print(f"  Title:    {ch[1]}")
    print(f"  Topic:    {ch[2]}")
    print(f"  Citation: {ch[4]}")
    print(f"  Content:\n{ch[5][:200]}...")

conn.close()

print("\n=== 4. TEST RAG RETRIEVAL FOR STATEMENT QUERIES ===")
from app.rag.knowledge import KnowledgeRetriever
from app.rag.store import rag_store

print(f"Active in-memory rag_store.chunks count: {len(rag_store.chunks)}")
for query in [
    "What is my bank balance?",
    "How much did I spend in my statement?",
    "Show me my salary from the bank statement",
    "What are my transactions in January?"
]:
    results = KnowledgeRetriever.search(query, top_k=3)
    print(f"\nQuery: '{query}' -> Found {len(results)} chunks:")
    for i, r in enumerate(results, 1):
        print(f"  {i}. [{r.get('source_type')}] {r.get('title')} ({r.get('citation')})")
        print(f"     Excerpt: {r.get('content', '')[:100]}...")
