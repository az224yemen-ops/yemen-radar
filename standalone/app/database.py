from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import UniqueConstraint

from app.config import settings
from app.models import Base


_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def probe_database(target_engine) -> dict[str, object]:
    """Read-only connection and ORM-schema probe; never creates or migrates objects."""
    schema = settings.database_schema if target_engine.dialect.name == "postgresql" else None
    try:
        with target_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            inspector = inspect(connection)
            existing_tables = set(inspector.get_table_names(schema=schema))
            expected_tables = {table.name: table for table in Base.metadata.tables.values()}
            missing_tables = sorted(set(expected_tables) - existing_tables)
            missing_columns: dict[str, list[str]] = {}
            missing_foreign_keys: list[str] = []
            missing_unique_constraints: list[str] = []
            missing_indexes: list[str] = []

            for table_name, table in expected_tables.items():
                if table_name not in existing_tables:
                    continue
                actual_columns = {
                    column["name"] for column in inspector.get_columns(table_name, schema=schema)
                }
                absent_columns = sorted(set(table.columns.keys()) - actual_columns)
                if absent_columns:
                    missing_columns[table_name] = absent_columns

                actual_fks = {
                    (tuple(fk.get("constrained_columns") or ()), fk.get("referred_table"),
                     tuple(fk.get("referred_columns") or ()))
                    for fk in inspector.get_foreign_keys(table_name, schema=schema)
                }
                for constraint in table.foreign_key_constraints:
                    expected = (
                        tuple(column.name for column in constraint.columns),
                        next(iter(constraint.elements)).column.table.name,
                        tuple(element.column.name for element in constraint.elements),
                    )
                    if expected not in actual_fks:
                        missing_foreign_keys.append(f"{table_name}:{','.join(expected[0])}")

                actual_unique = {
                    tuple(item.get("column_names") or ())
                    for item in inspector.get_unique_constraints(table_name, schema=schema)
                }
                for constraint in table.constraints:
                    if isinstance(constraint, UniqueConstraint):
                        expected_columns = tuple(column.name for column in constraint.columns)
                        if expected_columns not in actual_unique:
                            missing_unique_constraints.append(f"{table_name}:{','.join(expected_columns)}")

                actual_indexes = {
                    tuple(item.get("column_names") or ())
                    for item in inspector.get_indexes(table_name, schema=schema)
                    if not item.get("unique")
                }
                for index in table.indexes:
                    expected_columns = tuple(column.name for column in index.columns)
                    if not index.unique and expected_columns not in actual_indexes:
                        missing_indexes.append(f"{table_name}:{','.join(expected_columns)}")

            schema_complete = not any((missing_tables, missing_columns, missing_foreign_keys,
                                       missing_unique_constraints, missing_indexes))
            return {
                "database": "connected",
                "database_engine": target_engine.dialect.name,
                "database_schema": schema or "default",
                "schema": "ready" if schema_complete else "incomplete",
                "missing_tables": missing_tables,
                "missing_columns": missing_columns,
                "missing_foreign_keys": sorted(missing_foreign_keys),
                "missing_unique_constraints": sorted(missing_unique_constraints),
                "missing_indexes": sorted(missing_indexes),
            }
    except SQLAlchemyError:
        # Do not expose connection URLs, driver errors, or credentials in health responses.
        return {"database": "unavailable", "schema": "unknown"}


def get_session() -> Generator[Session, None, None]:
    """Yield a session. Creating the engine above does not connect or run DDL."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
