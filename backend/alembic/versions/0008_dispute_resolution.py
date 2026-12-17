"""Решение спора поддержкой lalafo: в чью пользу и когда.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('bookings') as batch:
        batch.add_column(sa.Column('dispute_result', sa.String(length=8), nullable=False, server_default=''))
        batch.add_column(sa.Column('dispute_resolved_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('bookings') as batch:
        batch.drop_column('dispute_resolved_at')
        batch.drop_column('dispute_result')
