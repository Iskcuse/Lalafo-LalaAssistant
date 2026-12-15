"""Способ оплаты: карта VISA (симуляция).

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

NEW = "method IN ('qr','mbank','odengi','visa','cash','other')"
OLD = "method IN ('qr','mbank','odengi','cash','other')"


def upgrade() -> None:
    with op.batch_alter_table('payments') as batch:
        batch.drop_constraint('ck_payment_method', type_='check')
        batch.create_check_constraint('ck_payment_method', NEW)


def downgrade() -> None:
    with op.batch_alter_table('payments') as batch:
        batch.drop_constraint('ck_payment_method', type_='check')
        batch.create_check_constraint('ck_payment_method', OLD)
