"""add message notify trigger

Revision ID: 54c7548659e9
Revises: merge_messages_and_height_weight
Create Date: 2026-07-27 19:57:10.689278

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '54c7548659e9'
down_revision: Union[str, None] = 'merge_messages_and_height_weight'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # function fires on every new message row, sends the row's user_id + id
    # as a small json payload on the rita_messages channel
    op.execute(
        """
        CREATE OR REPLACE FUNCTION notify_new_message() RETURNS trigger AS $$
        BEGIN
            PERFORM pg_notify(
                'rita_messages',
                json_build_object('user_id', NEW.user_id, 'id', NEW.id)::text
            );
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER messages_notify_trigger
        AFTER INSERT ON messages
        FOR EACH ROW
        EXECUTE FUNCTION notify_new_message();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS messages_notify_trigger ON messages;")
    op.execute("DROP FUNCTION IF EXISTS notify_new_message();")



