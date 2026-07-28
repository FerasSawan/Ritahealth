"""add_phone_number_field

Revision ID: a7971cf248bd
Revises: 3dc143da5555
Create Date: 2025-12-16 22:06:45.875297

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'a7971cf248bd'
down_revision: Union[str, None] = '3dc143da5555'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add phone_number field to users table
    op.add_column('users', sa.Column('phone_number', sa.String(), nullable=True))


def downgrade() -> None:
    # Remove phone_number field from users table
    op.drop_column('users', 'phone_number')


