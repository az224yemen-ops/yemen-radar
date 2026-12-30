"""Monitored, one-shot copy from a verified SQLite snapshot to an empty PG test DB.

The source is opened read-only. The target must already have the exact ORM
schema and zero rows in every application table. One PostgreSQL transaction
copies all rows and sequence positions; no startup hook invokes this script.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import and_, create_engine, func, select, text
from sqlalchemy.dialects.sqlite import dialect as SQLiteDialect
from sqlalchemy.engine import Connection, Engine, URL
from sqlalchemy.sql.sqltypes import Boolean, DateTime, Integer

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models import Base  # noqa: E402
from app.postgres_schema import (  # noqa: E402
    postgres_schema_state,
    validate_postgres_target,
    verify_non_elevated_role,
    verify_postgres_identity,
)

REQUIRED_SQLITE_TABLES = {"users", "events", "news_items", "audit_entries"}


def open_sqlite_snapshot(path: str | Path) -> sqlite3.Connection:
    source_path = Path(path).expanduser().resolve(strict=True)
    if not source_path.is_file() or source_path.stat().st_size == 0:
        raise ValueError("SQLite source must be an existing non-empty file")
    source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    source.execute("BEGIN")
    if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        source.close()
        raise ValueError("SQLite integrity check failed")
    if source.execute("PRAGMA foreign_key_check").fetchall():
        source.close()
        raise ValueError("SQLite foreign-key check failed")
    return source


def validate_sqlite_snapshot(source: sqlite3.Connection) -> dict[str, int]:
    objects = source.execute("""
        SELECT type, name FROM sqlite_master
        WHERE name NOT LIKE 'sqlite_%' AND type IN ('table', 'view', 'trigger')
        ORDER BY type, name
    """).fetchall()
    actual_tables = {row["name"] for row in objects if row["type"] == "table"}
    expected_tables = set(Base.metadata.tables)
    if not REQUIRED_SQLITE_TABLES.issubset(actual_tables) or not actual_tables.issubset(expected_tables):
        raise ValueError("SQLite source table set differs from current ORM metadata")
    if any(row["type"] != "table" for row in objects):
        raise ValueError("SQLite source has unexpected views or triggers")

    counts: dict[str, int] = {}
    sqlite_dialect = SQLiteDialect()
    for table in Base.metadata.sorted_tables:
        if table.name not in actual_tables:
            # These three settings/status tables were added after the original
            # four-table SQLite schema. Their absence is an explicitly
            # supported legacy shape; unknown or missing core tables are not.
            counts[table.name] = 0
            continue
        quoted_table = '"' + table.name.replace('"', '""') + '"'
        info = source.execute(f"PRAGMA table_info({quoted_table})").fetchall()
        columns = {row["name"]: row for row in info}
        if set(columns) != set(table.columns.keys()):
            raise ValueError(f"SQLite source columns differ for table {table.name}")
        for column in table.columns:
            reflected = columns[column.name]
            expected_type = column.type.compile(dialect=sqlite_dialect).upper()
            actual_type = str(reflected["type"]).upper()
            if actual_type != expected_type:
                raise ValueError(f"SQLite source type differs for {table.name}.{column.name}")
            # SQLite reports INTEGER PRIMARY KEY as notnull=0 even though the
            # primary key enforces non-null values. Compare nullability for
            # ordinary columns and let the PK check below cover primary keys.
            if not column.primary_key and bool(reflected["notnull"]) == bool(column.nullable):
                raise ValueError(f"SQLite source nullability differs for {table.name}.{column.name}")
        expected_primary = tuple(column.name for column in table.primary_key.columns)
        actual_primary = tuple(row["name"] for row in sorted(info, key=lambda row: row["pk"]) if row["pk"])
        if actual_primary != expected_primary:
            raise ValueError(f"SQLite source primary key differs for table {table.name}")

        expected_fks = {
            (element.parent.name, element.column.table.name, element.column.name)
            for constraint in table.foreign_key_constraints for element in constraint.elements
        }
        reflected_fks = source.execute(f"PRAGMA foreign_key_list({quoted_table})").fetchall()
        actual_fks = {(row["from"], row["table"], row["to"]) for row in reflected_fks}
        if actual_fks != expected_fks:
            raise ValueError(f"SQLite source foreign keys differ for table {table.name}")

        expected_index_shapes = {
            (tuple(column.name for column in index.columns), bool(index.unique))
            for index in table.indexes
        }
        expected_index_shapes.update(
            (tuple(column.name for column in constraint.columns), True)
            for constraint in table.constraints if constraint.__class__.__name__ == "UniqueConstraint"
        )
        actual_index_shapes: set[tuple[tuple[str, ...], bool]] = set()
        for index in source.execute(f"PRAGMA index_list({quoted_table})").fetchall():
            if index["origin"] == "pk":
                continue
            index_name = '"' + index["name"].replace('"', '""') + '"'
            index_columns = source.execute(f"PRAGMA index_info({index_name})").fetchall()
            actual_index_shapes.add((tuple(row["name"] for row in index_columns), bool(index["unique"])))
        if actual_index_shapes != expected_index_shapes:
            raise ValueError(f"SQLite source indexes or unique constraints differ for table {table.name}")

        counts[table.name] = int(source.execute(f"SELECT COUNT(*) FROM {quoted_table}").fetchone()[0])
    return counts


def _target_counts(connection: Connection) -> dict[str, int]:
    return {
        table.name: int(connection.execute(select(func.count()).select_from(table)).scalar_one())
        for table in Base.metadata.sorted_tables
    }


def _converted_row(table, source_row: sqlite3.Row) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for column in table.columns:
        value = source_row[column.name]
        if value is not None and isinstance(column.type, DateTime) and isinstance(value, str):
            value = datetime.fromisoformat(value)
        elif value is not None and isinstance(column.type, Boolean):
            value = bool(value)
        result[column.name] = value
    return result


def _assert_foreign_keys(connection: Connection) -> None:
    for table in Base.metadata.sorted_tables:
        for constraint in table.foreign_key_constraints:
            child = table.alias(f"{table.name}_fk_check")
            parent_table = next(iter(constraint.elements)).column.table
            parent = parent_table.alias(f"{parent_table.name}_fk_parent")
            pairs = [(element.parent.name, element.column.name) for element in constraint.elements]
            join_condition = and_(*(child.c[local] == parent.c[remote] for local, remote in pairs))
            non_null = and_(*(child.c[local].is_not(None) for local, _ in pairs))
            missing_parent = and_(*(parent.c[remote].is_(None) for _, remote in pairs))
            statement = select(func.count()).select_from(child.outerjoin(parent, join_condition)).where(non_null, missing_parent)
            if int(connection.execute(statement).scalar_one()) != 0:
                raise RuntimeError(f"Foreign-key verification failed for {table.name}")


def transfer_rows(source: sqlite3.Connection, target: Connection, *, batch_size: int = 500) -> dict[str, int]:
    """Copy to a transaction-bound, exact-schema, empty target; caller owns transaction."""
    source_counts = validate_sqlite_snapshot(source)
    initial_target_counts = _target_counts(target)
    if any(initial_target_counts.values()):
        raise RuntimeError("PostgreSQL target contains rows; refusing duplicate or merge behavior")

    copied: dict[str, int] = {}
    source_tables = {
        row["name"] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    for table in Base.metadata.sorted_tables:
        if table.name not in source_tables:
            copied[table.name] = 0
            continue
        columns = [column.name for column in table.columns]
        quoted_table = '"' + table.name.replace('"', '""') + '"'
        order_by = ", ".join('"' + column.name.replace('"', '""') + '"' for column in table.primary_key.columns)
        cursor = source.execute(f"SELECT * FROM {quoted_table} ORDER BY {order_by}")
        total = 0
        while True:
            batch = cursor.fetchmany(batch_size)
            if not batch:
                break
            mappings = [_converted_row(table, row) for row in batch]
            target.execute(table.insert(), mappings)
            total += len(mappings)
        copied[table.name] = total

    final_target_counts = _target_counts(target)
    if copied != source_counts or final_target_counts != source_counts:
        raise RuntimeError("Source, inserted, and target row counts differ; transaction must roll back")
    _assert_foreign_keys(target)
    return copied


def _reset_postgres_sequences(connection: Connection) -> None:
    for table in Base.metadata.sorted_tables:
        for column in table.primary_key.columns:
            if not isinstance(column.type, Integer) or column.autoincrement is False:
                continue
            sequence = connection.execute(
                text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                {"table_name": f"public.{table.name}", "column_name": column.name},
            ).scalar_one_or_none()
            if not sequence:
                continue
            highest = connection.execute(select(func.max(column)).select_from(table)).scalar_one()
            if highest is not None:
                connection.execute(
                    text("SELECT setval(CAST(:sequence_name AS regclass), :next_value, true)"),
                    {"sequence_name": sequence, "next_value": int(highest)},
                )


def migrate_snapshot(source_path: str | Path, engine: Engine, url: URL) -> dict[str, Any]:
    source = open_sqlite_snapshot(source_path)
    try:
        counts = validate_sqlite_snapshot(source)
        if not any(counts.values()):
            raise RuntimeError("SQLite snapshot contains no rows; refusing an unprovable repeatable empty migration")
        with engine.begin() as connection:
            identity = verify_postgres_identity(connection, url)
            verify_non_elevated_role(connection)
            state, _issues = postgres_schema_state(connection)
            if state != "ready":
                raise RuntimeError("PostgreSQL target schema is not an exact, ready schema")
            table_list = ", ".join(f'public."{table.name}"' for table in Base.metadata.sorted_tables)
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            connection.execute(text(f"LOCK TABLE {table_list} IN SHARE ROW EXCLUSIVE MODE"))
            # Recheck after acquiring locks so neither schema nor target counts
            # can race between preflight and the first insert.
            state, _issues = postgres_schema_state(connection)
            if state != "ready":
                raise RuntimeError("PostgreSQL target schema changed during preflight")
            copied = transfer_rows(source, connection)
            final_counts = _target_counts(connection)
            if final_counts != counts or copied != counts:
                raise RuntimeError("Final PostgreSQL counts differ; transaction must roll back")
            # This is intentionally the last validation step: PostgreSQL
            # sequence setval calls are not rolled back like table DML.
            _reset_postgres_sequences(connection)
        return {"database": identity["database"], "schema": "ready", "copied_counts": counts, "rows_total": sum(counts.values())}
    finally:
        source.close()


def main() -> None:
    source_path = os.environ.get("YOSIN_SOURCE_SQLITE_PATH", "")
    raw_url = os.environ.get("YOSIN_PG_TARGET_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not source_path:
        raise SystemExit("Migration refused: set YOSIN_SOURCE_SQLITE_PATH to a verified SQLite snapshot file.")
    try:
        url = validate_postgres_target(raw_url)
    except Exception:
        raise SystemExit("Migration refused: target validation failed; URL and credentials were not logged.")
    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        result = migrate_snapshot(source_path, engine, url)
    except Exception:
        raise SystemExit("Migration failed or preflight rejected the source/target. Transaction rolled back; no success was assumed.")
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
