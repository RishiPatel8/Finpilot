"""add rag and vector tables

Revision ID: e14a89bc2345
Revises: d03f52189b34
Create Date: 2026-11-27 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'e14a89bc2345'
down_revision = 'd03f52189b34'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    is_postgres = bind.dialect.name == 'postgresql'

    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # 1. rag_documents table
    op.create_table(
        'rag_documents',
        sa.Column('id', sa.String(length=64), primary_key=True),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('source', sa.String(length=255), nullable=False),
        sa.Column('publisher', sa.String(length=255), nullable=True),
        sa.Column('citation', sa.String(length=255), nullable=True),
        sa.Column('url', sa.String(length=512), nullable=True),
        sa.Column('jurisdiction', sa.String(length=10), nullable=False, server_default='IN'),
        sa.Column('topic', sa.String(length=64), nullable=False),
        sa.Column('source_type', sa.String(length=32), nullable=False, server_default='statute'),
        sa.Column('effective_date', sa.String(length=32), nullable=True),
        sa.Column('valid_from', sa.String(length=32), nullable=True),
        sa.Column('review_by', sa.String(length=32), nullable=True),
        sa.Column('superseded_by', sa.String(length=64), nullable=True),
        sa.Column('verification', sa.String(length=64), nullable=True),
        sa.Column('fy', sa.String(length=32), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('tags', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False)
    )
    op.create_index('ix_rag_documents_topic', 'rag_documents', ['topic'])

    # 2. rag_chunks table
    if is_postgres:
        try:
            from pgvector.sqlalchemy import Vector
            embedding_col = Vector(768)
        except ImportError:
            embedding_col = postgresql.ARRAY(sa.Float())
        tsv_col = postgresql.TSVECTOR()
    else:
        embedding_col = sa.JSON()
        tsv_col = sa.Text()

    op.create_table(
        'rag_chunks',
        sa.Column('id', sa.String(length=64), primary_key=True),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('document_id', sa.String(length=64), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_chunks', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('section_heading', sa.String(length=255), nullable=False),
        sa.Column('source', sa.String(length=255), nullable=False),
        sa.Column('publisher', sa.String(length=255), nullable=False),
        sa.Column('citation', sa.String(length=255), nullable=False),
        sa.Column('url', sa.String(length=512), nullable=True),
        sa.Column('fy', sa.String(length=32), nullable=True),
        sa.Column('topic', sa.String(length=64), nullable=False),
        sa.Column('source_type', sa.String(length=32), nullable=False, server_default='statute'),
        sa.Column('effective_date', sa.String(length=32), nullable=True),
        sa.Column('review_by', sa.String(length=32), nullable=True),
        sa.Column('jurisdiction', sa.String(length=10), nullable=False, server_default='IN'),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('tags', sa.JSON(), nullable=False),
        sa.Column('embedding', embedding_col, nullable=True),
        sa.Column('embedding_model', sa.String(length=64), nullable=False, server_default='text-embedding-004'),
        sa.Column('tsv', postgresql.TSVECTOR() if is_postgres else sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), nullable=False)
    )
    op.create_index('ix_rag_chunks_content_hash', 'rag_chunks', ['content_hash'], unique=True)
    op.create_index('ix_rag_chunks_document_id', 'rag_chunks', ['document_id'])
    op.create_index('ix_rag_chunks_topic', 'rag_chunks', ['topic'])
    op.create_index('ix_rag_chunks_is_active', 'rag_chunks', ['is_active'])

    if is_postgres:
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

    # 3. rag_misses table
    op.create_table(
        'rag_misses',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('query', sa.Text(), nullable=False),
        sa.Column('max_cosine', sa.String(length=32), nullable=True),
        sa.Column('filter_topic', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False)
    )

    # 4. usage_log table
    op.create_table(
        'usage_log',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('user_id', sa.String(length=64), nullable=True),
        sa.Column('model', sa.String(length=64), nullable=False),
        sa.Column('tokens_in', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('tokens_out', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('cached_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('latency_ms', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False)
    )
    op.create_index('ix_usage_log_user_id', 'usage_log', ['user_id'])


def downgrade():
    bind = op.get_bind()
    is_postgres = bind.dialect.name == 'postgresql'

    op.drop_table('usage_log')
    op.drop_table('rag_misses')
    op.drop_table('rag_chunks')
    op.drop_table('rag_documents')
