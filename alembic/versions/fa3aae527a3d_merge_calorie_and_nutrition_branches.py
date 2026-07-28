"""merge_calorie_and_nutrition_branches

Revision ID: fa3aae527a3d
Revises: 002, 346319e1f5fb
Create Date: 2025-12-17 16:36:02.266977

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fa3aae527a3d'
down_revision: Union[str, None] = ('002', '346319e1f5fb')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass


