"""add financial year to tax records

Revision ID: f23b89cd4567
Revises: e14a89bc2345
Create Date: 2026-11-28 11:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f23b89cd4567'
down_revision = 'e14a89bc2345'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('tax_records', schema=None) as batch_op:
        batch_op.add_column(sa.Column('financial_year', sa.String(length=20), nullable=True))
        batch_op.create_index(batch_op.f('ix_tax_records_financial_year'), ['financial_year'], unique=False)


def downgrade():
    with op.batch_alter_table('tax_records', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tax_records_financial_year'))
        batch_op.drop_column('financial_year')
