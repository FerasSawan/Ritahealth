#!/usr/bin/env python3
"""Quick check that the venv has everything before starting the server."""
import importlib
import sys

MODULES = ["fastapi", "sqlalchemy", "alembic", "openai", "langgraph", "apscheduler"]


def main():
    missing = []
    for name in MODULES:
        try:
            importlib.import_module(name)
            print("ok:", name)
        except ImportError as e:
            missing.append(f"{name}: {e}")

    try:
        from app.core import config  # noqa: F401
        print("ok: app config")
    except Exception as e:
        print(f"app config not loadable yet ({e}), fine if .env isn't set up")

    if missing:
        print("missing:")
        for m in missing:
            print(" ", m)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
