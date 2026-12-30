from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models import Base

ALLOWED_DATABASE = "yosin_ar_schema_test"
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
ALLOWED_PORT = 5433


def validate_target(raw_url: str | None) -> URL:
    """Validate a local, dedicated empty-test-DB URL without connecting."""
    if not raw_url:
        raise ValueError("Set YOSIN_TEST_DATABASE_URL explicitly")
    url = make_url(raw_url)
    if not url.drivername.startswith("postgresql"):
        raise ValueError("PostgreSQL URL required")
    if url.database != ALLOWED_DATABASE:
        raise ValueError(f"Database must be named {ALLOWED_DATABASE}")
    if (url.host or "").lower() not in ALLOWED_HOSTS:
        raise ValueError("Only a local loopback PostgreSQL host is accepted")
    if url.port != ALLOWED_PORT:
        raise ValueError(f"Only the isolated PostgreSQL test port {ALLOWED_PORT} is accepted")
    if not url.username:
        raise ValueError("A dedicated non-superuser test role is required")
    return url


def initialize_test_schema(url: URL) -> None:
    engine = create_engine(url, pool_pre_ping=True)
    try:
        # Identity check and schema creation share one transaction. PostgreSQL
        # DDL is transactional, so a failed create_all rolls back as a unit.
        with engine.begin() as connection:
            identity = connection.execute(text("SELECT current_database(), current_user")).one()
            if identity[0] != ALLOWED_DATABASE or identity[1] != url.username:
                raise RuntimeError("Connected database identity does not match the explicit test target")
            has_elevated_membership = connection.execute(text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_roles AS role
                    WHERE (role.rolname = current_user OR pg_has_role(current_user, role.oid, 'MEMBER'))
                      AND (role.rolsuper OR role.rolcreatedb OR role.rolcreaterole
                           OR role.rolreplication OR role.rolbypassrls)
                )
            """)).scalar_one()
            if has_elevated_membership:
                raise RuntimeError("Refusing an elevated test role")
            inspector = inspect(connection)
            existing = (
                inspector.get_table_names(schema="public")
                + inspector.get_view_names(schema="public")
                + inspector.get_materialized_view_names(schema="public")
                + inspector.get_foreign_table_names(schema="public")
                + inspector.get_sequence_names(schema="public")
            )
            if existing:
                raise RuntimeError("Refusing a database with existing public schema objects")
            Base.metadata.create_all(connection, checkfirst=False)
            inspector = inspect(connection)
            actual_tables = set(inspector.get_table_names(schema="public"))
            expected_tables = set(Base.metadata.tables)
            if actual_tables != expected_tables:
                raise RuntimeError("Created table set does not match SQLAlchemy metadata")
            for table in Base.metadata.sorted_tables:
                actual_columns = {column["name"] for column in inspector.get_columns(table.name, schema="public")}
                expected_columns = {column.name for column in table.columns}
                if actual_columns != expected_columns:
                    raise RuntimeError("Created column set does not match SQLAlchemy metadata")
    finally:
        engine.dispose()


def main() -> None:
    try:
        target = validate_target(os.environ.get("YOSIN_TEST_DATABASE_URL"))
        initialize_test_schema(target)
    except Exception:
        # Do not expose driver error text, which can contain URL details.
        raise SystemExit("PostgreSQL test schema was not initialized; target validation or transaction failed. No success was assumed.")
    print("Initialized the empty local PostgreSQL test database. URL and credentials were not printed.")


if __name__ == "__main__":
    main()
