from __future__ import annotations

import os
import subprocess
import sys

import pytest

from app.config import Settings


def test_postgres_schema_defaults_to_public_and_can_be_overridden(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", "postgresql://tester@example.invalid/yosin_test")
    monkeypatch.delenv("DB_SCHEMA", raising=False)
    assert Settings.from_env().database_schema == "public"

    monkeypatch.setenv("DB_SCHEMA", "yosin_ar_app")
    assert Settings.from_env().database_schema == "yosin_ar_app"


@pytest.mark.parametrize("invalid", ["public; DROP SCHEMA public", "a.b", "has space", ""])
def test_invalid_schema_names_are_rejected(monkeypatch, invalid):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", "postgresql://tester@example.invalid/yosin_test")
    monkeypatch.setenv("DB_SCHEMA", invalid)
    with pytest.raises(RuntimeError, match="DB_SCHEMA"):
        Settings.from_env()


def test_configured_schema_is_applied_to_all_orm_tables_and_foreign_keys():
    code = """
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from app.models import Base, Event
assert Base.metadata.schema == "yosin_ar_app"
assert all(table.schema == "yosin_ar_app" for table in Base.metadata.tables.values())
ddl = str(CreateTable(Event.__table__).compile(dialect=postgresql.dialect()))
assert "CREATE TABLE yosin_ar_app.events" in ddl
assert "REFERENCES yosin_ar_app.users" in ddl
"""
    env = os.environ.copy()
    env.update({
        "DATABASE_URL": "postgresql://tester@example.invalid/yosin_test",
        "DB_SCHEMA": "yosin_ar_app",
    })
    completed = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_production_postgres_refuses_implicit_or_public_schema(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://tester@example.invalid/yosin_test")
    monkeypatch.delenv("DB_SCHEMA", raising=False)
    monkeypatch.setenv("SECRET_KEY", "x" * 48)
    with pytest.raises(RuntimeError, match="isolated DB_SCHEMA"):
        Settings.from_env()

    monkeypatch.setenv("DB_SCHEMA", "public")
    with pytest.raises(RuntimeError, match="public is protected"):
        Settings.from_env()

    monkeypatch.setenv("DB_SCHEMA", "yosin_ar_app")
    assert Settings.from_env().database_schema == "yosin_ar_app"


def test_isolated_initializer_refuses_public_and_unconfirmed_targets_before_connecting():
    from types import SimpleNamespace

    from app.postgres_schema import initialize_isolated_schema

    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
    with pytest.raises(ValueError, match="non-public"):
        initialize_isolated_schema(engine, None, "public", confirmation="public", runtime_role="app_role")
    with pytest.raises(ValueError, match="confirmation"):
        initialize_isolated_schema(engine, None, "yosin_ar_app", confirmation="wrong", runtime_role="app_role")
    with pytest.raises(ValueError, match="DB_SCHEMA"):
        initialize_isolated_schema(engine, None, "yosin_ar_app", confirmation="yosin_ar_app", runtime_role="app_role")


def test_sqlite_preview_remains_schema_less_even_if_db_schema_is_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./instance/preview.sqlite3")
    monkeypatch.setenv("DB_SCHEMA", "yosin_ar_app")
    assert Settings.from_env().database_schema is None
