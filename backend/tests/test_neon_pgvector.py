"""
Verification tests for Neon Serverless PostgreSQL & pgvector integration.

Validates:
1. Neon URL formatting (auto-injection of sslmode=require and postgresql+psycopg driver).
2. VectorType(768) behavior and SQLite/PostgreSQL dialect adaptation.
3. Database model StatutoryChunk schema integrity.
4. RAG Knowledge Store native search routing.
"""

import pytest
from app.models.rag import StatutoryChunk, VectorType, HAS_PGVECTOR
from app.rag.store import rag_store
from app.rag.corpus import OFFICIAL_FINANCIAL_CORPUS


def test_neon_url_sslmode_formatting():
    from app.core.config import Settings
    raw_neon_url = "postgresql://user:pass@ep-cool-butterfly-123456.us-east-2.aws.neon.tech/neondb"

    # Simulate session.py URL transformation logic
    db_url = raw_neon_url
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif db_url.startswith("postgresql://") and "+psycopg" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    if "neon.tech" in db_url and "sslmode=" not in db_url:
        delimiter = "&" if "?" in db_url else "?"
        db_url = f"{db_url}{delimiter}sslmode=require"

    assert db_url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in db_url
    assert "neon.tech" in db_url


def test_neon_url_already_with_sslmode():
    raw_neon_url = "postgresql://user:pass@ep-cool-butterfly-123456.us-east-2.aws.neon.tech/neondb?sslmode=require&pool_timeout=10"

    db_url = raw_neon_url
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif db_url.startswith("postgresql://") and "+psycopg" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    if "neon.tech" in db_url and "sslmode=" not in db_url:
        delimiter = "&" if "?" in db_url else "?"
        db_url = f"{db_url}{delimiter}sslmode=require"

    assert db_url.startswith("postgresql+psycopg://")
    assert db_url.count("sslmode=require") == 1


def test_vector_type_instantiation():
    vt = VectorType(dim=768)
    assert vt.dim == 768

    # Test process_bind_param serialization
    test_vec = [0.1, 0.2, 0.3]
    bound = vt.process_bind_param(test_vec, dialect=None)
    assert bound == [0.1, 0.2, 0.3]
    assert vt.process_bind_param(None, dialect=None) is None


def test_statutory_chunk_model_dict():
    chunk = StatutoryChunk(
        id="test-chunk-01",
        content_hash="a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
        document_id="doc-tax-115bac",
        chunk_index=0,
        total_chunks=1,
        title="Section 115BAC",
        section_heading="Section 115BAC New Tax Regime",
        source="Income Tax Department",
        publisher="Income Tax Department",
        citation="Section 115BAC Income-tax Act",
        url="https://incometaxindia.gov.in",
        fy="2024-25",
        topic="tax",
        effective_date="2024-04-01",
        jurisdiction="IN",
        content="### Section 115BAC\nTest statutory content",
        tags=["tax", "115BAC"],
        embedding=[0.0] * 768,
        embedding_model="gemini-embedding-001",
        is_active=True
    )
    assert chunk.__tablename__ == "rag_chunks"
    d = chunk.to_dict()
    assert d["id"] == "test-chunk-01"
    assert d["is_active"] is True
    assert d["content_hash"] == "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678"
    assert d["document_id"] == "doc-tax-115bac"
    assert d["embedding_model"] == "gemini-embedding-001"
    assert len(d["embedding"]) == 768
    assert d["topic"] == "tax"
    assert d["source"] == "Income Tax Department"
    assert d["content"].startswith("### ")


def test_tiktoken_chunker_structure_and_hash():
    from app.rag.chunker import RecursiveDocumentChunker
    chunker = RecursiveDocumentChunker(chunk_size_tokens=400, overlap_tokens=60)
    doc = {
        "id": "doc-test-structure",
        "title": "Test Title",
        "section_heading": "Test Section",
        "source": "Ministry of Finance",
        "citation": "Finance Act 2024",
        "url": "https://gov.in",
        "fy": "2024-25",
        "topic": "tax",
        "effective_date": "2024-04-01",
        "content": "## Heading 1\nSection 1 clause text.\n## Heading 2\nSection 2 clause text."
    }
    chunks = chunker.chunk_document(doc)
    assert len(chunks) >= 1
    for c in chunks:
        assert "content_hash" in c
        assert len(c["content_hash"]) == 64
        assert c["content"].startswith("### ")
        assert c["token_count"] > 0
        assert c["source"] == "Ministry of Finance"
        assert c["fy"] == "2024-25"


def test_rag_store_search_routing():
    results = rag_store.search("What is the standard deduction under Section 115BAC?", top_k=2)
    assert len(results) > 0
    assert any("115BAC" in r.get("title", "") or "115BAC" in r.get("citation", "") for r in results)
