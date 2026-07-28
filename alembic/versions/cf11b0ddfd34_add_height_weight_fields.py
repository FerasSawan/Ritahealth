"""add_height_weight_fields

Revision ID: cf11b0ddfd34
Revises: fa3aae527a3d
Create Date: 2025-12-17 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cf11b0ddfd34'
down_revision: Union[str, None] = 'fa3aae527a3d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add height and weight fields to users table
    op.add_column('users', sa.Column('height_cm', sa.Float(), nullable=True))
    op.add_column('users', sa.Column('weight_kg', sa.Float(), nullable=True))


def downgrade() -> None:
    # Remove height and weight fields from users table
    op.drop_column('users', 'weight_kg')
    op.drop_column('users', 'height_cm')

