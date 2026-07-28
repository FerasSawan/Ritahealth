"""Add calorie tracking

Revision ID: 002
Revises: 001
Create Date: 2024-01-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '002'
down_revision: Union[str, None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create calorie_settings table
    op.create_table(
        'calorie_settings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('daily_goal_calories', sa.Integer(), nullable=False),
        sa.Column('daily_goal_protein_g', sa.Float(), nullable=False),
        sa.Column('daily_goal_fat_g', sa.Float(), nullable=False),
        sa.Column('daily_goal_carbs_g', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id')
    )
    op.create_index(op.f('ix_calorie_settings_id'), 'calorie_settings', ['id'], unique=False)

    # Create calorie_logs table
    op.create_table(
        'calorie_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('food_name', sa.String(), nullable=True),
        sa.Column('calories', sa.Integer(), nullable=False),
        sa.Column('protein_g', sa.Float(), nullable=False),
        sa.Column('fat_g', sa.Float(), nullable=False),
        sa.Column('carbs_g', sa.Float(), nullable=False),
        sa.Column('estimated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_calorie_logs_id'), 'calorie_logs', ['id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_calorie_logs_id'), table_name='calorie_logs')
    op.drop_table('calorie_logs')
    op.drop_index(op.f('ix_calorie_settings_id'), table_name='calorie_settings')
    op.drop_table('calorie_settings')


