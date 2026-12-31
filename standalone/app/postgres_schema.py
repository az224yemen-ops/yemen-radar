"""Guarded PostgreSQL schema inspection and empty-database initialization.

This module is deliberately not imported by the application startup path.
It creates tables only after a read-only identity/privilege/schema inspection
proves that an approved test database has no existing user objects.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.schema import CreateSchema
from sqlalchemy.engine import Connection, Engine, URL, make_url
from sqlalchemy.inspection import inspect
from sqlalchemy.sql.sqltypes import Boolean, DateTime, Float, Integer, String, Text

from app.models import Base


LOCAL_TEST_DATABASE = "yosin_ar_schema_test"
RENDER_TEST_DATABASE = "yosin_ar_test_db"
LOCAL_TEST_HOSTS = {"localhost", "127.0.0.1", "::1"}


def validate_postgres_target(raw_url: str | None) -> URL:
    """Validate an explicitly named test target without opening a connection."""
    if not raw_url:
        raise ValueError("Set an explicit PostgreSQL test target URL")
    # Render may expose its internal PostgreSQL URL with the legacy postgres://
    # scheme. SQLAlchemy requires postgresql://; normalize before validation.
    normalized_url = raw_url.strip()
    if normalized_url.startswith("postgres://"):
        normalized_url = "postgresql://" + normalized_url[len("postgres://"):]
    try:
        url = make_url(normalized_url)
    except Exception as exc:
        raise ValueError("PostgreSQL target URL is malformed") from exc
    if not url.drivername.startswith("postgresql"):
        raise ValueError("PostgreSQL target required")
    if not url.username or not url.host:
        raise ValueError("A host and dedicated database role are required")

    host = url.host.lower().rstrip(".")
    if url.database == LOCAL_TEST_DATABASE:
        if host not in LOCAL_TEST_HOSTS or url.port != 5433:
            raise ValueError("The local schema test target must use loopback port 5433")
    elif url.database == RENDER_TEST_DATABASE:
        if not host.endswith(".render.com") or url.port not in (None, 5432):
            raise ValueError("The Render test target must use its Render PostgreSQL host")
    else:
        raise ValueError("Only the explicitly named YOSIN test databases are allowed")
    return url


def verify_postgres_identity(connection: Connection, url: URL) -> dict[str, str]:
    """Read server identity and reject URL/database/user mismatches."""
    row = connection.execute(text(
        "SELECT current_database(), current_user, inet_server_addr()::text, "
        "current_setting('server_version')"
    )).one()
    database_name, username, server_address, server_version = row
    if database_name != url.database or username != url.username:
        raise RuntimeError("Connected PostgreSQL identity did not match the explicit target")
    return {
        "database": str(database_name),
        "user": str(username),
        "server_address": str(server_address or "local socket"),
        "server_version": str(server_version),
    }


def verify_non_elevated_role(connection: Connection) -> None:
    elevated = connection.execute(text("""
        SELECT EXISTS (
            SELECT 1 FROM pg_roles AS role
            WHERE (role.rolname = current_user OR pg_has_role(current_user, role.oid, 'MEMBER'))
              AND (role.rolsuper OR role.rolcreatedb OR role.rolcreaterole
                   OR role.rolreplication OR role.rolbypassrls)
        )
    """)).scalar_one()
    if elevated:
        raise RuntimeError("Refusing an elevated PostgreSQL role")


def _type_signature(value: Any, dialect: Any | None = None) -> tuple[Any, ...]:
    if isinstance(value, Boolean):
        return ("boolean",)
    if isinstance(value, Integer):
        return ("integer",)
    if isinstance(value, Float):
        return ("float",)
    if isinstance(value, DateTime):
        timezone = bool(value.timezone) if getattr(dialect, "name", None) != "sqlite" else None
        return ("datetime", timezone)
    if isinstance(value, Text):
        return ("text",)
    if isinstance(value, String):
        return ("string", value.length)
    return (value.__class__.__name__.lower(),)


def schema_differences(inspector: Any, dialect: Any, schema: str | None = "public", *, check_indexes: bool = True) -> list[str]:
    """Compare reflected tables, columns, keys, constraints, and indexes to ORM metadata."""
    issues: list[str] = []
    expected_tables = {table.name for table in Base.metadata.tables.values()}
    actual_tables = set(inspector.get_table_names(schema=schema))
    if actual_tables != expected_tables:
        issues.append("table set differs from ORM metadata")

    for table_name, table in Base.metadata.tables.items():
        if table_name not in actual_tables:
            continue
        reflected = {column["name"]: column for column in inspector.get_columns(table_name, schema=schema)}
        expected_columns = set(table.columns.keys())
        if set(reflected) != expected_columns:
            issues.append(f"{table_name}: column set differs")
            continue
        for column in table.columns:
            current = reflected[column.name]
            if bool(current["nullable"]) != bool(column.nullable):
                issues.append(f"{table_name}.{column.name}: nullability differs")
            if _type_signature(current["type"], dialect) != _type_signature(column.type, dialect):
                issues.append(f"{table_name}.{column.name}: type differs")

        expected_pk = tuple(column.name for column in table.primary_key.columns)
        reflected_pk = tuple((inspector.get_pk_constraint(table_name, schema=schema) or {}).get("constrained_columns") or ())
        if reflected_pk != expected_pk:
            issues.append(f"{table_name}: primary key differs")

        expected_fks = {
            tuple((element.parent.name, element.column.table.name, element.column.name)
                  for element in constraint.elements)
            for constraint in table.foreign_key_constraints
        }
        actual_fks = {
            tuple((local, fk.get("referred_table"), remote)
                  for local, remote in zip(fk.get("constrained_columns") or (), fk.get("referred_columns") or ()))
            for fk in inspector.get_foreign_keys(table_name, schema=schema)
        }
        if actual_fks != expected_fks:
            issues.append(f"{table_name}: foreign keys differ")

        expected_uniques = {
            tuple(column.name for column in constraint.columns)
            for constraint in table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }
        actual_uniques = {
            tuple(item.get("column_names") or ())
            for item in inspector.get_unique_constraints(table_name, schema=schema)
        }
        if actual_uniques != expected_uniques:
            issues.append(f"{table_name}: unique constraints differ")

        actual_checks = inspector.get_check_constraints(table_name, schema=schema)
        if actual_checks:
            issues.append(f"{table_name}: unexpected check constraints exist")

        if check_indexes:
            expected_indexes = {
                (tuple(column.name for column in index.columns), bool(index.unique))
                for index in table.indexes
            }
            actual_indexes = {
                (tuple(item.get("column_names") or ()), bool(item.get("unique")))
                for item in inspector.get_indexes(table_name, schema=schema)
                if not item.get("duplicates_constraint")
            }
            if actual_indexes != expected_indexes:
                issues.append(f"{table_name}: indexes differ")
    return issues


def _postgres_object_inventory(connection: Connection) -> dict[str, set[str]]:
    inspector = inspect(connection)
    other_schemas = {
        name for name in inspector.get_schema_names()
        if name not in {"public", "pg_catalog", "information_schema"}
        and not name.startswith(("pg_toast", "pg_temp_"))
    }
    return {
        "other_schemas": other_schemas,
        "tables": set(inspector.get_table_names(schema="public")),
        "views": set(inspector.get_view_names(schema="public")),
        "materialized_views": set(inspector.get_materialized_view_names(schema="public")),
        "foreign_tables": set(inspector.get_foreign_table_names(schema="public")),
        "sequences": set(inspector.get_sequence_names(schema="public")),
        "enums": {item["name"] for item in inspector.get_enums(schema="public")},
        "domains": {item["name"] for item in inspector.get_domains(schema="public")},
    }


def _expected_sequence_names(connection: Connection) -> set[str]:
    names: set[str] = set()
    for table in Base.metadata.sorted_tables:
        for column in table.primary_key.columns:
            if isinstance(column.type, Integer) and column.autoincrement is not False:
                sequence = connection.execute(
                    text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                    {"table_name": f"public.{table.name}", "column_name": column.name},
                ).scalar_one_or_none()
                if sequence:
                    names.add(str(sequence).split(".")[-1].strip('"'))
    return names


def postgres_schema_state(connection: Connection) -> tuple[str, list[str]]:
    """Return empty, ready, or incompatible after read-only catalog inspection."""
    inventory = _postgres_object_inventory(connection)
    public_object_keys = ("tables", "views", "materialized_views", "foreign_tables", "sequences", "enums", "domains")
    is_empty = not inventory["other_schemas"] and not any(inventory[key] for key in public_object_keys)
    if is_empty:
        return "empty", []

    issues: list[str] = []
    if inventory["other_schemas"]:
        issues.append("unexpected non-system schemas exist")
    for key in ("views", "materialized_views", "foreign_tables", "enums", "domains"):
        if inventory[key]:
            issues.append(f"unexpected {key.replace('_', ' ')} exist")
    issues.extend(schema_differences(inspect(connection), connection.dialect, "public", check_indexes=True))
    expected_sequences = _expected_sequence_names(connection)
    if inventory["sequences"] != expected_sequences:
        issues.append("sequence set differs from ORM metadata")
    return ("ready", []) if not issues else ("incompatible", issues)


def initialize_empty_postgres(engine: Engine, url: URL) -> dict[str, Any]:
    """Initialize only a fully empty approved database; never upgrade an existing schema."""
    with engine.begin() as connection:
        identity = verify_postgres_identity(connection, url)
        verify_non_elevated_role(connection)
        connection.execute(text("SELECT pg_advisory_xact_lock(741294928342::bigint)"))
        state, issues = postgres_schema_state(connection)
        if state == "incompatible":
            raise RuntimeError("Existing PostgreSQL schema is incompatible and requires a reviewed migration")
        if state == "empty":
            can_create = connection.execute(text("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")).scalar_one()
            if not can_create:
                raise RuntimeError("The PostgreSQL role cannot create tables in public")
            Base.metadata.create_all(connection, checkfirst=False)
            state, issues = postgres_schema_state(connection)
            if state != "ready":
                raise RuntimeError("New PostgreSQL schema did not match ORM metadata")
            created = True
        else:
            created = False
    return {"database": identity["database"], "tables": len(Base.metadata.tables), "created": created, "schema": "ready"}



def initialize_isolated_schema(
    engine: Engine,
    url: URL,
    schema: str,
    *,
    confirmation: str,
    runtime_role: str,
) -> dict[str, Any]:
    """Create the app ORM in a new, explicitly confirmed non-public schema.

    Existing schemas (including public) are inspected but never modified.
    All DDL is transactional on PostgreSQL; any failure rolls back the schema
    and its tables. This function is only called by the manual CLI.
    """
    import re

    if schema == "public" or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", schema):
        raise ValueError("An isolated non-public schema name is required")
    if confirmation != schema:
        raise ValueError("Explicit schema confirmation did not match")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", runtime_role):
        raise ValueError("A valid runtime database role name is required")
    if Base.metadata.schema != schema:
        raise ValueError("DB_SCHEMA must match the explicitly confirmed schema")
    if engine.dialect.name != "postgresql":
        raise ValueError("The isolated schema initializer requires PostgreSQL")

    with engine.begin() as connection:
        identity = verify_postgres_identity(connection, url)
        verify_non_elevated_role(connection)
        connection.execute(text("SELECT pg_advisory_xact_lock(741294928343::bigint)"))

        inspector = inspect(connection)
        if schema in set(inspector.get_schema_names()):
            raise RuntimeError("Target schema already exists; refusing to modify or adopt it")

        can_create = connection.execute(
            text("SELECT has_database_privilege(current_user, current_database(), 'CREATE')")
        ).scalar_one()
        if not can_create:
            raise RuntimeError("The PostgreSQL role lacks CREATE privilege on this database")
        runtime_role_exists = connection.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :role_name"),
            {"role_name": runtime_role},
        ).scalar_one_or_none()
        if runtime_role_exists is None:
            raise RuntimeError("The configured runtime database role does not exist")

        connection.execute(CreateSchema(schema))
        Base.metadata.create_all(connection, checkfirst=False)

        inspector = inspect(connection)
        actual_tables = set(inspector.get_table_names(schema=schema))
        expected_tables = {table.name for table in Base.metadata.tables.values()}
        if actual_tables != expected_tables:
            raise RuntimeError("Created schema table inventory did not match ORM metadata")
        issues = schema_differences(inspector, connection.dialect, schema, check_indexes=True)
        if issues:
            raise RuntimeError("Created schema did not match ORM metadata")

        unexpected_objects = (
            set(inspector.get_view_names(schema=schema))
            | set(inspector.get_materialized_view_names(schema=schema))
            | set(inspector.get_foreign_table_names(schema=schema))
        )
        if unexpected_objects:
            raise RuntimeError("Unexpected objects appeared in the isolated schema")

        preparer = connection.dialect.identifier_preparer
        quoted_schema = preparer.quote(schema)
        quoted_runtime_role = preparer.quote(runtime_role)
        quoted_initializer_role = preparer.quote(identity["user"])
        connection.exec_driver_sql(
            f"GRANT USAGE ON SCHEMA {quoted_schema} TO {quoted_runtime_role}"
        )
        connection.exec_driver_sql(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {quoted_schema} TO {quoted_runtime_role}"
        )
        connection.exec_driver_sql(
            f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA {quoted_schema} TO {quoted_runtime_role}"
        )
        connection.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_initializer_role} IN SCHEMA {quoted_schema} "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted_runtime_role}"
        )
        connection.exec_driver_sql(
            f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_initializer_role} IN SCHEMA {quoted_schema} "
            f"GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {quoted_runtime_role}"
        )

    return {
        "database": identity["database"],
        "schema": schema,
        "runtime_role": runtime_role,
        "tables": len(Base.metadata.tables),
        "created": True,
        "schema_status": "ready",
        "public_schema_modified": False,
    }
