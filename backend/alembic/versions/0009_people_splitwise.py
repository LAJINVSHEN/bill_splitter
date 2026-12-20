"""streamlined people + Splitwise: a friend request can carry a placeholder, personal friend
links, Splitwise connections / people mapping / OAuth states, and a bill's Splitwise copy

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-20 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ROLES = ("anon", "authenticated")
NEW_TABLES = ("splitwise_connections", "splitwise_people", "splitwise_oauth_states")


def _for_existing_roles(statement: str) -> str:
    """Same guard as 0001: only touch Supabase's API roles where they exist."""
    checks = "\n".join(
        f"  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN EXECUTE '{statement.format(role=role)}'; END IF;"
        for role in API_ROLES
    )
    return f"DO $$\nBEGIN\n{checks}\nEND\n$$;"


def _now(name: str = 'created_at') -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)


def upgrade() -> None:
    # ---------------------------------------------------------------- one request, one accept
    op.add_column('friendships', sa.Column('person_id', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_friendships_person_id_people'), 'friendships', 'people', ['person_id'], ['id'],
                          ondelete='SET NULL')
    # the placeholder was named from what was typed (an email): take the account's name on accept
    op.add_column('friendships', sa.Column('rename_on_accept', sa.Boolean(), server_default=sa.text('false'),
                                           nullable=False))

    # ---------------------------------------------------------------- personal friend links
    op.add_column('profiles', sa.Column('friend_token', sa.Text(), nullable=True))
    op.create_index('uq_profiles_friend_token', 'profiles', ['friend_token'], unique=True,
                    postgresql_where=sa.text('friend_token IS NOT NULL'))

    # ---------------------------------------------------------------- a bill's Splitwise copy
    op.add_column('bills', sa.Column('splitwise_expense_id', sa.BigInteger(), nullable=True))
    op.add_column('bills', sa.Column('splitwise_group_id', sa.BigInteger(), nullable=True))
    op.add_column('bills', sa.Column('splitwise_version', sa.Integer(), nullable=True))
    op.add_column('bills', sa.Column('splitwise_sent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('bills', sa.Column('splitwise_sent_by', sa.UUID(), nullable=True))
    op.create_foreign_key(op.f('fk_bills_splitwise_sent_by_profiles'), 'bills', 'profiles', ['splitwise_sent_by'],
                          ['id'], ondelete='SET NULL')
    op.add_column('groups', sa.Column('splitwise_group_id', sa.BigInteger(), nullable=True))

    op.create_table(
        'splitwise_connections',
        sa.Column('profile_id', sa.UUID(), nullable=False),
        sa.Column('sw_user_id', sa.BigInteger(), nullable=False),
        sa.Column('sw_name', sa.Text(), nullable=False),
        sa.Column('sw_email', sa.Text(), nullable=True),
        sa.Column('token_enc', sa.Text(), nullable=False),  # Fernet(SPLITWISE_TOKEN_KEY)
        _now('connected_at'),
        sa.Column('needs_reconnect_at', sa.DateTime(timezone=True), nullable=True),  # Splitwise said 401
        sa.ForeignKeyConstraint(['profile_id'], ['profiles.id'], name=op.f('fk_splitwise_connections_profile_id_profiles'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('profile_id', name=op.f('pk_splitwise_connections')),
    )
    op.create_table(
        'splitwise_people',
        sa.Column('person_id', sa.UUID(), nullable=False),
        sa.Column('owner_id', sa.UUID(), nullable=False),
        sa.Column('sw_user_id', sa.BigInteger(), nullable=False),
        sa.Column('sw_name', sa.Text(), nullable=False),
        _now('updated_at'),
        sa.ForeignKeyConstraint(['person_id'], ['people.id'], name=op.f('fk_splitwise_people_person_id_people'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_id'], ['profiles.id'], name=op.f('fk_splitwise_people_owner_id_profiles'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('person_id', name=op.f('pk_splitwise_people')),
    )
    op.create_index('ix_splitwise_people_owner_id', 'splitwise_people', ['owner_id'])
    op.create_table(
        'splitwise_oauth_states',
        sa.Column('nonce', sa.Text(), nullable=False),
        sa.Column('profile_id', sa.UUID(), nullable=False),
        sa.Column('next', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['profile_id'], ['profiles.id'], name=op.f('fk_splitwise_oauth_states_profile_id_profiles'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('nonce', name=op.f('pk_splitwise_oauth_states')),
    )
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(_for_existing_roles(f"REVOKE ALL ON TABLE public.{table} FROM {{role}}"))


def downgrade() -> None:
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    op.drop_column('groups', 'splitwise_group_id')
    op.drop_constraint(op.f('fk_bills_splitwise_sent_by_profiles'), 'bills', type_='foreignkey')
    for col in ('splitwise_sent_by', 'splitwise_sent_at', 'splitwise_version', 'splitwise_group_id',
                'splitwise_expense_id'):
        op.drop_column('bills', col)
    op.drop_index('uq_profiles_friend_token', table_name='profiles')
    op.drop_column('profiles', 'friend_token')
    op.drop_column('friendships', 'rename_on_accept')
    op.drop_constraint(op.f('fk_friendships_person_id_people'), 'friendships', type_='foreignkey')
    op.drop_column('friendships', 'person_id')
