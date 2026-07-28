"""add_authentication_fields

Revision ID: 3dc143da5555
Revises: 001
Create Date: 2025-12-16 21:22:00.979826

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3dc143da5555'
down_revision: Union[str, None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add authentication fields to users table
    op.add_column('users', sa.Column('username', sa.String(), nullable=True))
    op.add_column('users', sa.Column('password_hash', sa.String(), nullable=True))
    op.add_column('users', sa.Column('email', sa.String(), nullable=True))

    # Add onboarding fields
    op.add_column('users', sa.Column('name', sa.String(), nullable=True))
    op.add_column('users', sa.Column('onboarding_completed', sa.Boolean(), nullable=False, server_default='false'))
    op.add_column('users', sa.Column('onboarding_data', sa.Text(), nullable=True))

    # Make external_id nullable (for web users)
    op.alter_column('users', 'external_id', nullable=True)

    # Create indexes
    op.create_index(op.f('ix_users_username'), 'users', ['username'], unique=True)
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)


def downgrade() -> None:
    # Drop indexes
    op.drop_index(op.f('ix_users_email'), table_name='users')
    op.drop_index(op.f('ix_users_username'), table_name='users')

    # Make external_id not nullable again
    op.alter_column('users', 'external_id', nullable=False)

    # Remove onboarding fields
    op.drop_column('users', 'onboarding_data')
    op.drop_column('users', 'onboarding_completed')
    op.drop_column('users', 'name')

    # Remove authentication fields
    op.drop_column('users', 'email')
    op.drop_column('users', 'password_hash')
    op.drop_column('users', 'username')


