from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models import Base  # noqa: E402
from app.api.v1 import health as api_health, layers as api_layers  # noqa: E402
from app.database import probe_database  # noqa: E402
from app.providers.catalog import provider_snapshot  # noqa: E402
from app.security import hash_password, verify_password  # noqa: E402


def test_manifest_is_the_complete_48_layer_contract():
    manifest = json.loads((ROOT / "config" / "layers.json").read_text(encoding="utf-8"))
    assert manifest["locked_count"] == 48
    assert len(manifest["layers"]) == 48
    assert len({layer["key"] for layer in manifest["layers"]}) == 48
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        api_result = api_layers(db)
    engine.dispose()
    assert api_result["count"] == 48
    enabled = {layer["key"] for layer in api_result["layers"] if layer["adapter_available"]}
    assert enabled == {"usgs_earthquakes", "civil_adsb", "wildfires_thermal"}
    wildfire = next(layer for layer in api_result["layers"] if layer["key"] == "wildfires_thermal")
    assert wildfire["category"] == "events"
    assert wildfire["provider"] == "NASA EONET · wildfires"
    assert wildfire["provider_id"] == "nasa_eonet_wildfires"


def test_provider_catalog_does_not_claim_live_data():
    sources = provider_snapshot()
    assert sources
    assert all(source["is_live"] is False for source in sources)
    assert all(source["last_success_at"] is None for source in sources)


def test_password_hash_is_salted_and_verifies():
    one = hash_password("a-long-local-test-passphrase")
    two = hash_password("a-long-local-test-passphrase")
    assert one != two
    assert verify_password("a-long-local-test-passphrase", one)
    assert not verify_password("not-the-password", one)


def test_metadata_can_initialize_an_isolated_in_memory_database():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    names = set(inspect(engine).get_table_names())
    assert {"users", "events", "news_items", "audit_entries"} <= names
    engine.dispose()


def test_database_probe_reports_missing_schema_without_creating_it():
    engine = create_engine("sqlite://")
    try:
        result = probe_database(engine)
        assert result["database"] == "connected"
        assert result["schema"] == "incomplete"
        assert set(result["missing_tables"]) == set(Base.metadata.tables)
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_database_probe_confirms_initialized_schema_and_constraints():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        result = probe_database(engine)
        assert result["database"] == "connected"
        assert result["schema"] == "ready"
        assert result["missing_tables"] == []
        assert result["missing_columns"] == {}
        assert result["missing_foreign_keys"] == []
        assert result["missing_unique_constraints"] == []
        assert result["missing_indexes"] == []
    finally:
        engine.dispose()


def test_api_health_reports_connected_database_and_complete_schema(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        from app.api import v1

        monkeypatch.setattr(v1, "database_engine", engine)
        result = api_health()
        assert result["database"] == "connected"
        assert result["schema"] == "ready"
        assert result["ok"] is True
    finally:
        engine.dispose()


def test_import_does_not_create_database_or_run_ddl(tmp_path):
    database = tmp_path / "must-not-exist.sqlite3"
    env = os.environ.copy()
    env.update({
        "PYTHON_DOTENV_DISABLED": "1",
        "DATABASE_URL": f"sqlite:///{database.as_posix()}",
        "ENVIRONMENT": "development",
        "SECRET_KEY": "isolated-import-test-secret",
    })
    subprocess.run(
        [sys.executable, "-c", "import app.main"], cwd=ROOT, env=env,
        check=True, capture_output=True, text=True, timeout=10,
    )
    assert not database.exists()
