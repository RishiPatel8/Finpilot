"""ensure pgvector embedding and indexes

Revision ID: a38c91de5678
Revises: f23b89cd4567
Create Date: 2026-11-28 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'a38c91de5678'
down_revision = 'f23b89cd4567'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name != 'postgresql':
        return

    # Check PostgreSQL pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # Idempotent column check: if embedding is float array or not vector, convert to vector(768)
    conn = bind.connect() if hasattr(bind, 'connect') else bind
    try:
        result = conn.exec_driver_sql("""
            SELECT udt_name 
            FROM information_schema.columns 
            WHERE table_name = 'rag_chunks' AND column_name = 'embedding';
        """).fetchone()

        if result and result[0] != 'vector':
            op.execute("""
                ALTER TABLE rag_chunks 
                ALTER COLUMN embedding TYPE vector(768) 
                USING embedding::vector(768);
            """)
    except Exception as e:
        # In case information_schema is not queryable or table doesn't exist
        pass

    # Ensure HNSW vector index and GIN tsvector index exist with IF NOT EXISTS
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw 
        ON rag_chunks 
        USING hnsw (embedding vector_cosine_ops);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_rag_chunks_tsv_gin 
        ON rag_chunks 
        USING gin(to_tsvector('english', coalesce(title, '') || ' ' || coalesce(citation, '') || ' ' || coalesce(content, '')));
    """)


def downgrade():
    pass
