from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.dialects.postgresql import dialect as PostgreSQLDialect
from sqlalchemy.schema import CreateTable
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models import AuditEntry, Base, Event, NewsItem, ProviderStatus, SourceSetting, User
from app.postgres_schema import (
    LOCAL_TEST_DATABASE,
    RENDER_TEST_DATABASE,
    postgres_schema_state,
    schema_differences,
    validate_postgres_target,
    verify_postgres_identity,
)
from scripts.migrate_sqlite_to_postgres import (
    REQUIRED_SQLITE_TABLES,
    _converted_row,
    migrate_snapshot,
    open_sqlite_snapshot,
    transfer_rows,
    validate_sqlite_snapshot,
)
from scripts.prepare_preview_database import PREVIEW_SQLITE_URL, prepare_preview_database


def _file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_postgres_target_validation_rejects_wrong_engines_hosts_ports_and_databases():
    with pytest.raises(ValueError, match="explicit"):
        validate_postgres_target(None)
    with pytest.raises(ValueError, match="PostgreSQL"):
        validate_postgres_target("sqlite:///temporary.sqlite3")
    with pytest.raises(ValueError, match="named"):
        validate_postgres_target("postgresql://tester@127.0.0.1:5433/production_db")
    with pytest.raises(ValueError, match="loopback port 5433"):
        validate_postgres_target(f"postgresql://tester@localhost:5432/{LOCAL_TEST_DATABASE}")
    with pytest.raises(ValueError, match="Render PostgreSQL"):
        validate_postgres_target(f"postgresql://tester@public.example:5432/{RENDER_TEST_DATABASE}")
    assert validate_postgres_target(f"postgresql://tester@127.0.0.1:5433/{LOCAL_TEST_DATABASE}").database == LOCAL_TEST_DATABASE
    assert validate_postgres_target(f"postgresql://tester@db.oregon-postgres.render.com:5432/{RENDER_TEST_DATABASE}").database == RENDER_TEST_DATABASE


def test_preview_dispatch_allows_isolated_postgres_without_connecting_or_running_ddl():
    assert prepare_preview_database(
        "preview", f"postgresql://tester@127.0.0.1:5433/{LOCAL_TEST_DATABASE}"
    ) == "postgres-manual-schema-required"
    with pytest.raises(RuntimeError, match="not an approved"):
        prepare_preview_database("preview", "postgresql://tester@db.example/production")


def test_preview_dispatch_preserves_existing_sqlite_bootstrap(monkeypatch):
    from scripts import init_preview_schema

    calls = []
    monkeypatch.setattr(init_preview_schema, "main", lambda: calls.append("sqlite"))
    assert prepare_preview_database("preview", PREVIEW_SQLITE_URL) == "sqlite-initialized"
    assert calls == ["sqlite"]


def test_current_models_compile_for_postgresql_without_weakening_timezone_types():
    dialect = PostgreSQLDialect()
    compiled = "\n".join(str(CreateTable(table).compile(dialect=dialect)) for table in Base.metadata.sorted_tables)
    assert 'TIMESTAMP WITH TIME ZONE' in compiled
    assert 'VARCHAR(700)' in compiled
    assert 'FOREIGN KEY' in compiled
    assert 'UNIQUE' in compiled


def test_schema_inspection_accepts_exact_models_and_rejects_drift_without_migration():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        with engine.connect() as connection:
            assert schema_differences(inspect(connection), connection.dialect, schema=None, check_indexes=False) == []
            connection.execute(text("CREATE TABLE unreviewed_table (id INTEGER PRIMARY KEY)"))
            issues = schema_differences(inspect(connection), connection.dialect, schema=None, check_indexes=False)
            assert any("table set differs" in issue for issue in issues)
    finally:
        engine.dispose()


def _make_source(path):
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    now = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)
    with Session(engine) as session:
        user = User(username="migration-test-admin", password_hash="test-hash", role="admin", is_active=True)
        session.add(user)
        session.flush()
        session.add_all([
            Event(title="source event", summary="", latitude=15.0, longitude=47.0,
                  status="published", source_url="https://example.test/event", reviewed_by=user.id, created_at=now),
            NewsItem(title="source news", source_name="example.test", source_url="https://example.test/news",
                     summary="", status="published", published_at=now, received_at=now, reviewed_by=user.id),
            AuditEntry(actor_id=user.id, action="test", target_type="event", target_id="1", detail="", created_at=now),
            SourceSetting(provider_id="usgs", is_enabled=True, updated_by=user.id, updated_at=now),
            ProviderStatus(provider_id="usgs", state="online", is_live=True, record_count=1,
                           message="", last_checked_at=now, last_success_at=now),
        ])
        session.commit()
    engine.dispose()


def _make_legacy_four_table_source(path):
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    for table in Base.metadata.sorted_tables:
        if table.name in REQUIRED_SQLITE_TABLES:
            table.create(engine)
    now = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)
    with Session(engine) as session:
        user = User(username="legacy-admin", password_hash="test-hash", role="admin", is_active=True)
        session.add(user)
        session.flush()
        session.add(Event(title="legacy event", summary="", latitude=15.0, longitude=47.0,
                          status="published", source_url="https://example.test/legacy", reviewed_by=user.id,
                          created_at=now))
        session.commit()
    engine.dispose()


def test_sqlite_snapshot_is_read_only_validated_and_counted(tmp_path):
    path = tmp_path / "source.sqlite3"
    _make_source(path)
    source_hash = _file_sha256(path)
    source = open_sqlite_snapshot(path)
    try:
        counts = validate_sqlite_snapshot(source)
        assert counts["users"] == 1
        assert counts["events"] == 1
        assert counts["news_items"] == 1
        assert counts["audit_entries"] == 1
        assert counts["source_settings"] == 1
        assert counts["layer_settings"] == 0
        assert counts["provider_status"] == 1
        with pytest.raises(Exception):
            source.execute("CREATE TABLE must_not_write (id INTEGER)")
    finally:
        source.close()
    assert _file_sha256(path) == source_hash


def test_copy_to_empty_transaction_target_preserves_counts_relations_and_blocks_duplicates(tmp_path):
    path = tmp_path / "source.sqlite3"
    _make_source(path)
    source_hash = _file_sha256(path)
    source = open_sqlite_snapshot(path)
    target = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(target)
        with target.begin() as connection:
            counts = transfer_rows(source, connection)
        assert counts["events"] == 1 and counts["news_items"] == 1
        with target.begin() as connection:
            assert connection.execute(select(User.id)).scalar_one() == 1
            assert connection.execute(select(Event.reviewed_by)).scalar_one() == 1
            assert connection.execute(select(NewsItem.reviewed_by)).scalar_one() == 1
            assert connection.execute(select(AuditEntry.actor_id)).scalar_one() == 1
            assert connection.execute(select(SourceSetting.updated_by)).scalar_one() == 1
            assert connection.execute(select(ProviderStatus.is_live)).scalar_one() is True
        with pytest.raises(RuntimeError, match="contains rows"):
            with target.begin() as connection:
                transfer_rows(source, connection)
    finally:
        source.close()
        target.dispose()
    assert _file_sha256(path) == source_hash


def test_known_legacy_four_table_sqlite_schema_copies_without_losing_core_rows(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    _make_legacy_four_table_source(path)
    source_hash = _file_sha256(path)
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as legacy_read:
        before_tables = {row[0] for row in legacy_read.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    assert before_tables == REQUIRED_SQLITE_TABLES
    source = open_sqlite_snapshot(path)
    target = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        counts = validate_sqlite_snapshot(source)
        assert counts["users"] == 1 and counts["events"] == 1
        assert counts["source_settings"] == counts["layer_settings"] == counts["provider_status"] == 0
        Base.metadata.create_all(target)
        with target.begin() as connection:
            copied = transfer_rows(source, connection)
        assert copied == counts
        with target.connect() as connection:
            assert connection.execute(select(User.username)).scalar_one() == "legacy-admin"
            assert connection.execute(select(Event.title)).scalar_one() == "legacy event"
            for table_name in ("source_settings", "layer_settings", "provider_status"):
                assert table_name in inspect(connection).get_table_names()
                assert connection.execute(select(func.count()).select_from(Base.metadata.tables[table_name])).scalar_one() == 0
    finally:
        source.close()
        target.dispose()
    assert _file_sha256(path) == source_hash
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as legacy_read:
        after_tables = {row[0] for row in legacy_read.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    assert after_tables == before_tables


def test_failed_copy_rolls_back_every_prior_table_insert(tmp_path):
    path = tmp_path / "source.sqlite3"
    _make_source(path)
    source_hash = _file_sha256(path)
    source = open_sqlite_snapshot(path)
    target = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(target)
        with target.begin() as connection:
            connection.execute(text("CREATE TRIGGER fail_event_insert BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT, 'injected test failure'); END"))
        with pytest.raises(IntegrityError):
            with target.begin() as connection:
                transfer_rows(source, connection)
        with target.connect() as connection:
            for table in Base.metadata.sorted_tables:
                assert connection.execute(select(func.count()).select_from(table)).scalar_one() == 0
    finally:
        source.close()
        target.dispose()
    assert _file_sha256(path) == source_hash


def test_empty_sqlite_snapshot_is_refused_before_opening_postgres_target(tmp_path):
    path = tmp_path / "empty.sqlite3"
    source_engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(source_engine)
    source_engine.dispose()
    target = create_engine("sqlite://")
    try:
        url = validate_postgres_target(f"postgresql://tester@127.0.0.1:5433/{LOCAL_TEST_DATABASE}")
        with pytest.raises(RuntimeError, match="contains no rows"):
            migrate_snapshot(path, target, url)
        # Empty-snapshot rejection is a source preflight, before any target
        # identity query or write can be attempted.
        assert not inspect(target).get_table_names()
    finally:
        target.dispose()


def test_datetime_rows_are_converted_for_postgres_bind_parameters():
    value = "2026-01-02 03:04:00.000000+00:00"
    source_row = {column.name: None for column in NewsItem.__table__.columns}
    source_row.update({"published_at": value, "title": "x"})
    converted = _converted_row(NewsItem.__table__, source_row)
    assert isinstance(converted["published_at"], datetime)
    assert converted["published_at"].utcoffset() == timezone.utc.utcoffset(converted["published_at"])


@pytest.mark.skipif(not os.environ.get("YOSIN_LOCAL_PG_TEST_URL"), reason="dedicated local PostgreSQL test URL was not provided")
def test_local_postgres_identity_and_existing_schema_are_read_only():
    from sqlalchemy import create_engine

    url = validate_postgres_target(os.environ["YOSIN_LOCAL_PG_TEST_URL"])
    assert url.database == LOCAL_TEST_DATABASE
    assert url.host in {"localhost", "127.0.0.1", "::1"} and url.port == 5433
    engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            identity = verify_postgres_identity(connection, url)
            assert identity["database"] == LOCAL_TEST_DATABASE
            state, issues = postgres_schema_state(connection)
            assert state in {"empty", "ready"}, issues
    finally:
        engine.dispose()
