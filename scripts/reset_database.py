"""Reset the postgres database: drop every table, rerun migrations from scratch."""
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import text, inspect
from app.db.session import SessionLocal, engine
from app.core.config import settings
from alembic import command
from alembic.config import Config


def reset_database():
    host = settings.DATABASE_URL.split("@")[1] if "@" in settings.DATABASE_URL else "local"
    answer = input(f"This deletes ALL data in {host}. Continue? (yes/no): ")
    if answer.lower() != "yes":
        print("aborted")
        return

    db = SessionLocal()
    try:
        tables = inspect(engine).get_table_names()
        # replica mode turns off FK checks so drop order doesn't matter
        db.execute(text("SET session_replication_role = 'replica';"))
        for table in tables:
            db.execute(text(f'DROP TABLE IF EXISTS "{table}" CASCADE;'))
        db.execute(text("SET session_replication_role = 'origin';"))
        db.commit()
        print(f"dropped {len(tables)} tables")

        cfg = Config(str(project_root / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", settings.DATABASE_URL)
        command.upgrade(cfg, "head")

        print("migrations done, tables now:", ", ".join(sorted(inspect(engine).get_table_names())))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    try:
        reset_database()
    except KeyboardInterrupt:
        print("\naborted")
        sys.exit(1)
