"""Manually create the ORM in a new, explicitly confirmed isolated PostgreSQL schema.

Never invoked by Docker or application startup. The public schema and its
objects are not adopted, migrated, or modified by this command.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", required=True, help="New isolated schema name (not public)")
    parser.add_argument(
        "--confirm-schema",
        required=True,
        help="Must exactly match --schema to authorize creation",
    )
    parser.add_argument(
        "--runtime-role",
        required=True,
        help="Existing application role that will receive access to the isolated schema",
    )
    args = parser.parse_args()

    if args.schema == "public" or args.confirm_schema != args.schema:
        raise SystemExit("PostgreSQL schema setup refused: explicit isolated-schema confirmation is required.")

    # Schema selection must happen before importing app.models / app.postgres_schema.
    os.environ["DB_SCHEMA"] = args.schema
    raw_url = os.environ.get("YOSIN_PG_SCHEMA_URL") or os.environ.get("DATABASE_URL")
    if raw_url:
        os.environ["DATABASE_URL"] = raw_url
    try:
        from app.postgres_schema import initialize_isolated_schema, validate_postgres_target

        url = validate_postgres_target(raw_url)
    except Exception:
        raise SystemExit("PostgreSQL schema setup refused: target validation failed; URL and credentials were not logged.")

    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        result = initialize_isolated_schema(
            engine,
            url,
            args.schema,
            confirmation=args.confirm_schema,
            runtime_role=args.runtime_role,
        )
    except Exception as exc:
        # SQLAlchemy normally hides URL passwords; explicitly scrub the raw URL too.
        detail = str(exc)
        if raw_url:
            detail = detail.replace(raw_url, "[database URL redacted]")
        safe_url = url.render_as_string(hide_password=True)
        detail = detail.replace(safe_url, "[database URL redacted]")
        print(
            f"PostgreSQL isolated-schema setup failed ({type(exc).__name__}): {detail[:1200]}",
            file=sys.stderr,
        )
        raise SystemExit(
            "No success was assumed; the transaction was rolled back where supported."
        )
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
