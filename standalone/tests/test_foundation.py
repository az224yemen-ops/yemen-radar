from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models import Base  # noqa: E402
from app.api.v1 import layers as api_layers  # noqa: E402
from app.main import _database_ready  # noqa: E402
from app.providers.catalog import provider_snapshot  # noqa: E402
from app.security import hash_password, verify_password  # noqa: E402


def test_manifest_is_the_complete_48_layer_contract():
    manifest = json.loads((ROOT / "config" / "layers.json").read_text(encoding="utf-8"))
    assert manifest["locked_count"] == 48
    assert len(manifest["layers"]) == 48
    assert len({layer["key"] for layer in manifest["layers"]}) == 48
    api_result = api_layers()
    assert api_result["count"] == 48
    enabled = {layer["key"] for layer in api_result["layers"] if layer["adapter_available"]}
    assert enabled == {"usgs_earthquakes", "civil_adsb"}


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


def test_readiness_executes_read_only_select_on_supplied_engine():
    engine = create_engine("sqlite://")
    assert _database_ready(engine) is True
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
