"""Manually initialize or verify an approved, isolated YOSIN PostgreSQL DB.

This script is not called by Docker or application startup. It only creates
tables after identity, role, and all-schema object checks establish emptiness.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.postgres_schema import initialize_empty_postgres, validate_postgres_target  # noqa: E402


def main() -> None:
    raw_url = os.environ.get("YOSIN_PG_SCHEMA_URL") or os.environ.get("DATABASE_URL")
    try:
        url = validate_postgres_target(raw_url)
    except Exception:
        raise SystemExit("PostgreSQL schema setup refused: target validation failed; URL and credentials were not logged.")

    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        result = initialize_empty_postgres(engine, url)
    except Exception:
        raise SystemExit("PostgreSQL schema setup failed or found an existing incompatible schema. No success was assumed.")
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
