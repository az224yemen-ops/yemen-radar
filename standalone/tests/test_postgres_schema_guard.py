from __future__ import annotations

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.engine import make_url

from scripts.init_postgres_test_schema import validate_target
from app.models import Base


def test_postgres_initializer_rejects_missing_or_nonlocal_target_without_connecting():
    with pytest.raises(ValueError, match="explicitly"):
        validate_target(None)
    with pytest.raises(ValueError, match="local loopback"):
        validate_target("postgresql://test-user@remote.example:5433/yosin_ar_schema_test")
    with pytest.raises(ValueError, match="named yosin_ar_schema_test"):
        validate_target("postgresql://test-user@127.0.0.1:5433/other_db")
    with pytest.raises(ValueError, match="PostgreSQL"):
        validate_target("sqlite:///./instance/yosin_local.sqlite3")
    with pytest.raises(ValueError, match="5433"):
        validate_target("postgresql://test-user@127.0.0.1:5432/yosin_ar_schema_test")


def test_models_compile_for_postgresql_without_database_connection():
    dialect = postgresql.dialect()
    ddl = [str(CreateTable(table).compile(dialect=dialect)) for table in Base.metadata.sorted_tables]
    assert len(ddl) == len(Base.metadata.tables)
    assert any("news_items" in statement for statement in ddl)
    assert all("CREATE TABLE" in statement for statement in ddl)
