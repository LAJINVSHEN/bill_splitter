"""even → Splitwise payments: the Splitwise payment behind each "Paid" on a sent bill

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('bill_participants', sa.Column('splitwise_payment_id', sa.BigInteger(), nullable=True))
    # what Splitwise has been told, in the bill's currency; differs from what even says = still to send
    op.add_column('bill_participants', sa.Column('splitwise_paid_cents', sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column('bill_participants', 'splitwise_paid_cents')
    op.drop_column('bill_participants', 'splitwise_payment_id')
