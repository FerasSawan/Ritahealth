"""Run alembic migrations at startup so deploys are always on the latest schema."""
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import settings


def get_alembic_config():
    alembic_cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.DATABASE_URL)
    return alembic_cfg


def ensure_database_schema():
    """Upgrade the db to the latest migration. Crashes on failure on purpose,
    better than serving requests against a stale schema."""
    print("Running database migrations...")
    command.upgrade(get_alembic_config(), "head")
    print("Database schema is up to date.")
