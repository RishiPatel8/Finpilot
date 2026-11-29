"""add counterparty and stmt_seq to transactions

Revision ID: b49d02ef6789
Revises: a38c91de5678
Create Date: 2026-11-29 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'b49d02ef6789'
down_revision = 'a38c91de5678'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == 'postgresql':
        op.execute("ALTER TABLE transactions ADD COLUMN IF NOT EXISTS counterparty_raw VARCHAR(255);")
        op.execute("ALTER TABLE transactions ADD COLUMN IF NOT EXISTS counterparty_norm VARCHAR(255);")
        op.execute("ALTER TABLE transactions ADD COLUMN IF NOT EXISTS stmt_seq INTEGER;")
        op.execute("CREATE INDEX IF NOT EXISTS ix_transactions_counterparty_norm ON transactions (counterparty_norm);")
    else:
        # SQLite / other dialects
        with op.batch_alter_table('transactions') as batch_op:
            batch_op.add_column(sa.Column('counterparty_raw', sa.String(255), nullable=True))
            batch_op.add_column(sa.Column('counterparty_norm', sa.String(255), nullable=True))
            batch_op.add_column(sa.Column('stmt_seq', sa.Integer(), nullable=True))
            batch_op.create_index('ix_transactions_counterparty_norm', ['counterparty_norm'])


def downgrade():
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == 'postgresql':
        op.execute("DROP INDEX IF EXISTS ix_transactions_counterparty_norm;")
        op.execute("ALTER TABLE transactions DROP COLUMN IF EXISTS stmt_seq;")
        op.execute("ALTER TABLE transactions DROP COLUMN IF EXISTS counterparty_norm;")
        op.execute("ALTER TABLE transactions DROP COLUMN IF EXISTS counterparty_raw;")
    else:
        with op.batch_alter_table('transactions') as batch_op:
            batch_op.drop_index('ix_transactions_counterparty_norm')
            batch_op.drop_column('stmt_seq')
            batch_op.drop_column('counterparty_norm')
            batch_op.drop_column('counterparty_raw')
