"""add_nutrition_tracking

Revision ID: 346319e1f5fb
Revises: a7971cf248bd
Create Date: 2025-12-17 12:54:23.160763

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '346319e1f5fb'
down_revision: Union[str, None] = 'a7971cf248bd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Check if food_logs table exists, if so drop it first (old version)
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if 'food_logs' in tables:
        op.drop_index(op.f('ix_food_logs_id'), table_name='food_logs', if_exists=True)
        op.drop_table('food_logs')

    # Create food_logs table
    op.create_table(
        'food_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('food_name', sa.String(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('calories', sa.Integer(), nullable=False),
        sa.Column('protein_g', sa.Float(), nullable=False),
        sa.Column('fat_g', sa.Float(), nullable=False),
        sa.Column('carbs_g', sa.Float(), nullable=False),
        sa.Column('fiber_g', sa.Float(), nullable=True),
        sa.Column('sugar_g', sa.Float(), nullable=True),
        sa.Column('serving_size', sa.String(), nullable=True),
        sa.Column('serving_amount', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('meal_type', sa.String(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_food_logs_id'), 'food_logs', ['id'], unique=False)

    # Create nutrition_settings table (only if it doesn't exist)
    if 'nutrition_settings' not in tables:
        op.create_table(
            'nutrition_settings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('daily_calorie_goal', sa.Integer(), nullable=False),
            sa.Column('daily_protein_goal', sa.Integer(), nullable=False),
            sa.Column('daily_fat_goal', sa.Integer(), nullable=False),
            sa.Column('daily_carb_goal', sa.Integer(), nullable=False),
            sa.Column('preferred_units', sa.String(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('user_id')
        )
        op.create_index(op.f('ix_nutrition_settings_id'), 'nutrition_settings', ['id'], unique=False)


def downgrade() -> None:
    # Drop nutrition_settings table
    op.drop_index(op.f('ix_nutrition_settings_id'), table_name='nutrition_settings')
    op.drop_table('nutrition_settings')

    # Drop food_logs table
    op.drop_index(op.f('ix_food_logs_id'), table_name='food_logs')
    op.drop_table('food_logs')


