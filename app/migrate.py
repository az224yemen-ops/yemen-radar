"""Run the database schema migration explicitly during a maintenance window.

Usage:
    python -m app.migrate

This command is intentionally separate from the FastAPI startup path.
It does not seed demo events or start background collectors.
"""
from app.main import run_schema_migrations


def main() -> None:
    run_schema_migrations()
    print("YOSIN Ar database schema migration completed.")


if __name__ == "__main__":
    main()
