"""Lala AI: непонятые вопросы и фразы, размеченные командой в пульте, — дообучение без деплоя.

Обе таблицы без user_id: только текст, без привязки к человеку. Сброс демо их не стирает.
users.ai_training — человек может запретить использовать свои вопросы для обучения.

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'learned_phrases',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('text', sa.String(600), nullable=False),
        sa.Column('intent', sa.String(40), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )


    op.create_table(
        'ai_questions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('text', sa.String(600), nullable=False),
        sa.Column('guess', sa.String(60), nullable=False, server_default=''),
        sa.Column('intent', sa.String(40), nullable=False, server_default=''),
        sa.Column('confidence', sa.Float(), nullable=False, server_default='0'),
        sa.Column('unknown', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table('users') as batch:
        batch.add_column(sa.Column('ai_training', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.drop_column('ai_training')
    op.drop_table('ai_questions')
    op.drop_table('learned_phrases')
