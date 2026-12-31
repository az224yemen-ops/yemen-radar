from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models import Base  # noqa: E402


TARGET_DATABASE = "yosin_ar_restore_check_20261231"
MIGRATION_VERSION = "20261231_01"
LEGACY_REQUIRED_TABLES = {
    "events",
    "event_sources",
    "sources",
    "audit",
    "verifications",
}
NEW_TABLES = {
    "users",
    "news_items",
    "audit_entries",
    "source_settings",
    "layer_settings",
    "provider_status",
}
EVENT_REQUIRED_COLUMNS = {
    "id",
    "title",
    "summary",
    "latitude",
    "longitude",
    "status",
    "source_url",
    "created_at",
    "reviewed_by",
}
NUMERIC_PATTERN = r"^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Safely migrate the restored local YOSIN Ar PostgreSQL schema. "
            "Dry-run is the default; this script never targets Render."
        )
    )
    parser.add_argument(
        "--target-database",
        required=True,
        help=f"Must exactly equal {TARGET_DATABASE!r}.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration. Without this flag, perform preflight only.",
    )
    parser.add_argument(
        "--backup-confirmed",
        action="store_true",
        help="Confirm that a pg_dump backup of the restored local database exists.",
    )
    return parser.parse_args()


def fail(message: str) -> None:
    raise SystemExit(f"REFUSED: {message}")


def preflight(connection, url) -> tuple[set[str], set[str]]:
    if url.drivername not in {"postgresql", "postgresql+psycopg2"}:
        fail("Only PostgreSQL is supported.")
    if url.database != TARGET_DATABASE:
        fail(f"Connected database is {url.database!r}, not the approved local restore.")
    if url.host not in {None, "", "localhost", "127.0.0.1", "::1"}:
        fail("Only a loopback/local PostgreSQL server is allowed; remote hosts are refused.")

    inspector = inspect(connection)
    tables = set(inspector.get_table_names(schema="public"))
    missing_legacy = sorted(LEGACY_REQUIRED_TABLES - tables)
    if missing_legacy:
        fail(f"Expected legacy tables are absent: {', '.join(missing_legacy)}")

    event_columns = {column["name"]: column for column in inspector.get_columns("events", schema="public")}
    missing_columns = sorted(EVENT_REQUIRED_COLUMNS - set(event_columns))
    if missing_columns:
        fail(f"Unexpected legacy events schema; missing columns: {', '.join(missing_columns)}")

    for column_name in ("latitude", "longitude", "reviewed_by"):
        column_type = event_columns[column_name]["type"].__class__.__name__.lower()
        if "varchar" not in column_type and "text" not in column_type and "string" not in column_type:
            fail(
                f"Unexpected type for events.{column_name} ({column_type}); "
                "no automatic conversion was attempted."
            )

    existing_new = sorted(NEW_TABLES & tables)
    if existing_new:
        fail(
            "Some destination tables already exist; refusing to guess whether they contain data: "
            + ", ".join(existing_new)
        )

    if "schema_migrations" in tables:
        migration_columns = {column["name"] for column in inspector.get_columns("schema_migrations", schema="public")}
        if not {"version", "applied_at"}.issubset(migration_columns):
            fail("Existing schema_migrations table has an unknown shape.")
        applied = connection.execute(
            text("SELECT version FROM public.schema_migrations WHERE version = :version"),
            {"version": MIGRATION_VERSION},
        ).scalar()
        if applied:
            print(f"Migration {MIGRATION_VERSION} is already recorded; no changes required.")
            return tables, set()

    return tables, NEW_TABLES


def apply_migration(connection) -> None:
    # Preserve the exact legacy strings before converting coordinates and reviewer IDs.
    connection.execute(text(
        "ALTER TABLE public.events "
        "ADD COLUMN latitude_legacy TEXT, "
        "ADD COLUMN longitude_legacy TEXT, "
        "ADD COLUMN reviewed_by_legacy TEXT"
    ))
    connection.execute(text(
        "UPDATE public.events SET "
        "latitude_legacy = latitude::text, "
        "longitude_legacy = longitude::text, "
        "reviewed_by_legacy = reviewed_by::text"
    ))

    latitude_sql = f"""
        ALTER TABLE public.events
        ALTER COLUMN latitude TYPE DOUBLE PRECISION
        USING CASE
            WHEN btrim(latitude) ~ '{NUMERIC_PATTERN}'
                 AND btrim(latitude)::double precision BETWEEN -90 AND 90
            THEN btrim(latitude)::double precision
            ELSE NULL
        END
    """
    longitude_sql = f"""
        ALTER TABLE public.events
        ALTER COLUMN longitude TYPE DOUBLE PRECISION
        USING CASE
            WHEN btrim(longitude) ~ '{NUMERIC_PATTERN}'
                 AND btrim(longitude)::double precision BETWEEN -180 AND 180
            THEN btrim(longitude)::double precision
            ELSE NULL
        END
    """
    connection.execute(text(latitude_sql))
    connection.execute(text(longitude_sql))

    # The old reviewer field contains free-form text, not a users.id relationship.
    # Its original value remains in reviewed_by_legacy; the new FK starts as NULL.
    connection.execute(text(
        "ALTER TABLE public.events "
        "ALTER COLUMN reviewed_by TYPE INTEGER USING NULL::integer"
    ))

    # Create the six missing tables and all model-declared indexes/unique constraints.
    Base.metadata.create_all(bind=connection, checkfirst=True)

    connection.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_events_status ON public.events (status)"
    ))
    connection.execute(text(
        "ALTER TABLE public.events "
        "ADD CONSTRAINT fk_events_reviewed_by_users "
        "FOREIGN KEY (reviewed_by) REFERENCES public.users(id) ON DELETE SET NULL"
    ))
    connection.execute(text(
        "CREATE TABLE IF NOT EXISTS public.schema_migrations ("
        "version VARCHAR(80) PRIMARY KEY, "
        "applied_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    ))
    connection.execute(
        text("INSERT INTO public.schema_migrations (version) VALUES (:version)"),
        {"version": MIGRATION_VERSION},
    )


def verify_schema(connection) -> None:
    inspector = inspect(connection)
    existing = set(inspector.get_table_names(schema="public"))
    missing_tables = sorted(set(Base.metadata.tables) - existing)
    if missing_tables:
        raise RuntimeError(f"Post-migration tables are missing: {', '.join(missing_tables)}")

    event_columns = {column["name"]: column for column in inspector.get_columns("events", schema="public")}
    expected_types = {"latitude": "DOUBLE PRECISION", "longitude": "DOUBLE PRECISION", "reviewed_by": "INTEGER"}
    for name, expected in expected_types.items():
        actual = str(event_columns[name]["type"]).upper()
        if expected not in actual:
            raise RuntimeError(f"events.{name} has unexpected type after migration: {actual}")

    fks = inspector.get_foreign_keys("events", schema="public")
    reviewer_fk = any(
        fk.get("referred_table") == "users"
        and fk.get("constrained_columns") == ["reviewed_by"]
        and fk.get("referred_columns") == ["id"]
        for fk in fks
    )
    if not reviewer_fk:
        raise RuntimeError("events.reviewed_by foreign key to users.id was not created.")


def main() -> None:
    args = parse_args()
    if args.target_database != TARGET_DATABASE:
        fail(f"--target-database must be exactly {TARGET_DATABASE!r}.")
    if args.apply and not args.backup_confirmed:
        fail("Before --apply, create and verify a pg_dump backup, then pass --backup-confirmed.")

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        fail("DATABASE_URL is not set. Do not paste credentials into chat or commit them.")

    try:
        url = make_url(database_url)
    except Exception:
        fail("DATABASE_URL could not be parsed.")

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            tables, pending = preflight(connection, url)
            if not pending:
                return
            print(f"Connected to approved local database: {url.database}")
            print(f"Legacy tables found: {', '.join(sorted(tables))}")
            print(f"Tables to create: {', '.join(sorted(pending))}")
            print("Legacy coordinate/reviewer values will be preserved in *_legacy columns.")
            if not args.apply:
                print("DRY RUN ONLY: no database objects or rows were changed.")
                print("After taking a pg_dump backup, rerun with --apply --backup-confirmed.")
                return

        with engine.begin() as connection:
            _, pending = preflight(connection, url)
            if not pending:
                return
            apply_migration(connection)
            verify_schema(connection)

        print(f"Migration {MIGRATION_VERSION} applied and verified successfully.")
    except (SQLAlchemyError, RuntimeError) as exc:
        print(f"Migration failed; transaction rolled back: {exc}", file=sys.stderr)
        raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
