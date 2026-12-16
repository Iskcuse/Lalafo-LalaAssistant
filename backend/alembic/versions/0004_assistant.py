"""Помощник Lala AI: лента сообщений и отслеживание дат.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [sa.Column('created_at', sa.DateTime(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        'assistant_messages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.String(length=10), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('links', sa.JSON(), nullable=False),
        sa.Column('is_read', sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("role IN ('user','assistant','event')", name='ck_assistant_role'),
    )
    op.create_index('ix_assistant_messages_user_id', 'assistant_messages', ['user_id'])
    op.create_table(
        'date_watches',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('listing_id', sa.Integer(), sa.ForeignKey('listings.id', ondelete='CASCADE'), nullable=False),
        sa.Column('property_id', sa.Integer(), sa.ForeignKey('properties.id', ondelete='CASCADE'), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('nights', sa.Integer(), nullable=False),
        sa.Column('guests', sa.Integer(), nullable=False),
        sa.Column('auto', sa.Boolean(), nullable=False),
        sa.Column('state', sa.String(length=5), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("state IN ('free','busy')", name='ck_watch_state'),
    )
    op.create_index('ix_date_watches_user_id', 'date_watches', ['user_id'])
    op.create_index('ix_date_watches_property_id', 'date_watches', ['property_id'])


def downgrade() -> None:
    op.drop_table('date_watches')
    op.drop_table('assistant_messages')
