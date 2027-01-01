"""Safely dispatch preview database startup without implicit PostgreSQL DDL."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.postgres_schema import validate_postgres_target  # noqa: E402

PREVIEW_SQLITE_URL = "sqlite:////tmp/yosin-ar-preview.sqlite3"


def prepare_preview_database(environment: str, database_url: str) -> str:
    """Keep SQLite bootstrap; only validate, never connect to or initialize PG."""
    if environment.strip().lower() != "preview":
        raise RuntimeError("Preview database preparation is only allowed in preview mode")
    if database_url == PREVIEW_SQLITE_URL:
        from scripts.init_preview_schema import main as initialize_preview_sqlite

        initialize_preview_sqlite()
        return "sqlite-initialized"
    try:
        validate_postgres_target(database_url)
    except Exception as exc:
        raise RuntimeError("Preview database target is not an approved SQLite or isolated PostgreSQL target") from exc
    return "postgres-manual-schema-required"


def main() -> None:
    try:
        result = prepare_preview_database(
            os.environ.get("ENVIRONMENT", ""),
            os.environ.get("DATABASE_URL", ""),
        )
    except Exception:
        raise SystemExit("Preview database target refused; no PostgreSQL URL or error details were logged.")
    if result == "postgres-manual-schema-required":
        print("Approved PostgreSQL target selected; automatic connection and DDL are disabled. Run the guarded schema initializer separately.")


if __name__ == "__main__":
    main()
