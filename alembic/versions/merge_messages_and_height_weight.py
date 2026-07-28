"""merge_messages_and_height_weight

Revision ID: merge_messages_and_height_weight
Revises: b55df663ebf7, cf11b0ddfd34
Create Date: 2025-12-17 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'merge_messages_and_height_weight'
down_revision: Union[str, None] = ('b55df663ebf7', 'cf11b0ddfd34')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # This is a merge migration - both branches are already applied
    # No changes needed, just merging the branches
    pass


def downgrade() -> None:
    # This is a merge migration - no changes to revert
    pass

