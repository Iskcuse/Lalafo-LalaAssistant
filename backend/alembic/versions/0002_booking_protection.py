"""Защита брони: кто отменил, спор гостя.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('cancelled_by', sa.String(length=5), nullable=False, server_default=''))
        batch.add_column(sa.Column('dispute', sa.Text(), nullable=False, server_default=''))
        batch.add_column(sa.Column('dispute_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('bookings') as batch:
        batch.drop_column('dispute_at')
        batch.drop_column('dispute')
        batch.drop_column('cancelled_by')
