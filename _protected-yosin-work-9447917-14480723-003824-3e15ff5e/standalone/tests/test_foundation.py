from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from starlette.middleware.gzip import GZipMiddleware

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models import Base, Event, LayerSetting, NewsItem, ProviderStatus, SourceSetting, utc_now  # noqa: E402
from app.api.v1 import (health as api_health, layers as api_layers, public_analytics as api_analytics,
                        public_events as api_events, public_regions as api_regions, sources as api_sources)  # noqa: E402
from app.database import probe_database  # noqa: E402
from app.providers.catalog import clear_provider_status, provider_snapshot, record_provider_result  # noqa: E402
from app.security import hash_password, verify_password  # noqa: E402
from app.main import app as fastapi_app, country_page, map_page, sources_page, _response_cache_control  # noqa: E402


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
    active_by_default = {layer["key"] for layer in api_result["layers"] if layer["enabled"]}
    assert active_by_default == {"usgs_earthquakes", "civil_adsb", "wildfires_thermal"}
    wildfire = next(layer for layer in api_result["layers"] if layer["key"] == "wildfires_thermal")
    assert wildfire["category"] == "events"
    assert wildfire["provider"] == "NASA EONET · wildfires"
    assert wildfire["provider_id"] == "nasa_eonet_wildfires"
    assert all(not layer["is_live"] for layer in api_result["layers"])
    assert all(layer["health"] == "unconfigured" for layer in api_result["layers"])


def test_explicit_database_controls_override_default_live_layer_selection():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(LayerSetting(layer_key="usgs_earthquakes", is_enabled=False))
        db.add(SourceSetting(provider_id="adsb_lol", is_enabled=False))
        db.commit()
        api_result = api_layers(db)
    engine.dispose()
    active = {layer["key"] for layer in api_result["layers"] if layer["enabled"]}
    assert active == {"wildfires_thermal"}
    usgs = next(layer for layer in api_result["layers"] if layer["key"] == "usgs_earthquakes")
    adsb = next(layer for layer in api_result["layers"] if layer["key"] == "civil_adsb")
    assert usgs["connection_state"] == "available_on_demand"
    assert usgs["adapter_available"] is True
    assert usgs["enabled"] is False
    assert adsb["connection_state"] == "disabled_by_admin"
    assert adsb["adapter_available"] is True
    assert adsb["enabled"] is False
    assert adsb["is_live"] is False


def test_layers_expose_only_recorded_provider_health_and_live_state():
    clear_provider_status()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        checked = utc_now()
        with Session(engine) as db:
            db.add_all([
                ProviderStatus(provider_id="usgs", state="online", is_live=True, record_count=2,
                               last_checked_at=checked, last_success_at=checked),
                ProviderStatus(provider_id="adsb_lol", state="timeout", is_live=False, record_count=0,
                               last_checked_at=checked),
                ProviderStatus(provider_id="nasa_eonet_wildfires", state="invalid_response", is_live=False,
                               record_count=0, last_checked_at=checked),
            ])
            db.commit()
            record_provider_result({
                "provider": "usgs", "state": "online", "count": 2,
                "records": [{"point": {"latitude": 14.5, "longitude": 45.1}}, {"point": None}],
                "last_checked_at": checked.isoformat(), "fetched_at": checked.isoformat(),
            })
            record_provider_result({
                "provider": "adsb_lol", "state": "timeout", "count": 0,
                "records": [], "last_checked_at": checked.isoformat(),
            })
            record_provider_result({
                "provider": "nasa_eonet_wildfires", "state": "invalid_response", "count": 0,
                "records": [], "last_checked_at": checked.isoformat(),
            })
            api_result = api_layers(db)

        by_key = {layer["key"]: layer for layer in api_result["layers"]}
        assert by_key["usgs_earthquakes"]["health"] == "online"
        assert by_key["usgs_earthquakes"]["connection_state"] == "online"
        assert by_key["usgs_earthquakes"]["is_live"] is True
        assert by_key["usgs_earthquakes"]["record_count"] == 2
        assert by_key["usgs_earthquakes"]["geographic_record_count"] == 1
        assert by_key["civil_adsb"]["health"] == "timeout"
        assert by_key["civil_adsb"]["connection_state"] == "timeout"
        assert by_key["civil_adsb"]["is_live"] is False
        assert by_key["wildfires_thermal"]["health"] == "invalid_response"
        assert by_key["wildfires_thermal"]["connection_state"] == "invalid_response"
        assert by_key["wildfires_thermal"]["is_live"] is False
    finally:
        engine.dispose()
        clear_provider_status()


def test_old_success_does_not_make_a_layer_live():
    clear_provider_status()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        checked = utc_now() - timedelta(seconds=601)
        with Session(engine) as db:
            db.add(ProviderStatus(provider_id="usgs", state="online", is_live=True, record_count=1,
                                  last_checked_at=checked, last_success_at=checked))
            db.commit()
            record_provider_result({
                "provider": "usgs", "state": "online", "count": 1,
                "records": [{"point": {"latitude": 15, "longitude": 48}}],
                "last_checked_at": checked.isoformat(), "fetched_at": checked.isoformat(),
            })
            api_result = api_layers(db)
            sources_result = api_sources(db)
        usgs = next(layer for layer in api_result["layers"] if layer["key"] == "usgs_earthquakes")
        assert usgs["health"] == "online"
        assert usgs["connection_state"] == "stale"
        assert usgs["is_live"] is False
        assert usgs["last_checked_at"] is not None
        usgs_source = next(source for source in sources_result["sources"] if source["id"] == "usgs")
        assert usgs_source["connection_state"] == "stale"
        assert usgs_source["is_live"] is False
    finally:
        engine.dispose()
        clear_provider_status()


def test_recent_non_geographic_provider_records_are_not_map_live_and_unbound_layers_stay_unavailable():
    clear_provider_status()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    try:
        Base.metadata.create_all(engine)
        checked = utc_now()
        with Session(engine) as db:
            db.add(ProviderStatus(provider_id="usgs", state="online", is_live=True, record_count=1,
                                  last_checked_at=checked, last_success_at=checked))
            db.commit()
            record_provider_result({
                "provider": "usgs", "state": "online", "count": 1,
                "records": [{"title": "No coordinates", "point": None}],
                "last_checked_at": checked.isoformat(), "fetched_at": checked.isoformat(),
            })
            api_result = api_layers(db)
        by_key = {layer["key"]: layer for layer in api_result["layers"]}
        assert by_key["usgs_earthquakes"]["record_count"] == 1
        assert by_key["usgs_earthquakes"]["geographic_record_count"] == 0
        assert by_key["usgs_earthquakes"]["is_live"] is False
        assert by_key["military_aviation_feed"]["adapter_available"] is False
        assert by_key["military_aviation_feed"]["enabled"] is False
        assert by_key["military_aviation_feed"]["connection_state"] == "not_connected"
    finally:
        engine.dispose()
        clear_provider_status()


def test_provider_catalog_does_not_claim_live_data():
    sources = provider_snapshot()
    assert sources
    assert all(source["is_live"] is False for source in sources)
    assert all(source["last_success_at"] is None for source in sources)


def test_region_and_analytics_api_use_only_published_database_records():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add_all([
                Event(title="Published Yemen event", summary="", latitude=15.0, longitude=47.0,
                      status="published", source_url="https://source.example/yemen"),
                Event(title="Review event is not public", summary="", latitude=15.0, longitude=47.0,
                      status="review", source_url="https://source.example/review"),
                Event(title="Invalid location is not geolocated", summary="", latitude=95.0, longitude=47.0,
                      status="published", source_url="https://source.example/invalid"),
                NewsItem(title="Published report", source_name="Source", source_url="https://source.example/news",
                         status="published"),
                NewsItem(title="Review item is private", source_name="Source", source_url="https://source.example/private",
                         status="review"),
            ])
            db.commit()
            public_events = api_events(db)
            regions = api_regions(db)
            analytics = api_analytics(db)
        by_id = {row["id"]: row for row in regions["regions"]}
        assert regions["count"] == 4
        assert by_id["yemen"]["published_event_count"] == 1
        assert by_id["gulf-of-aden"]["published_event_count"] == 1
        assert by_id["red-sea"]["scope_type"] == "map_viewport"
        assert public_events["events"][0]["source_name"] == "source.example"
        assert analytics["published_events"] == 2
        assert analytics["geolocated_published_events"] == 1
        assert analytics["published_news"] == 1
        assert "لا تستنتج كثافة" in analytics["note"]
    finally:
        engine.dispose()


def test_primary_navigation_links_resolve_to_existing_sections():
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    nav = html.split('<aside class="rail"', 1)[1].split("</aside>", 1)[0]
    targets = re.findall(r'href="#([^"]+)"', nav)
    section_ids = set(re.findall(r'<(?:section|div)\b[^>]*\bid="([^"]+)"', html))
    assert {"overview", "map-room", "news-room", "timeline-room", "sources-room", "regions-room", "analytics-room"}.issubset(set(targets))
    assert set(targets).issubset(section_ids)


def test_interactive_map_route_uses_its_own_static_page():
    paths = {route.path for route in fastapi_app.routes}
    assert {"/map", "/map/"}.issubset(paths)
    response = map_page()
    assert Path(response.path) == ROOT / "app" / "static" / "map.html"
    html = (ROOT / "app" / "static" / "map.html").read_text(encoding="utf-8")
    assert 'src="/assets/map.js"' in html
    assert 'href="/assets/map.css"' in html
    assert 'href="/map"' in (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")


def test_sources_methodology_route_uses_its_own_static_page():
    paths = {route.path for route in fastapi_app.routes}
    assert {"/sources", "/sources/"}.issubset(paths)
    response = sources_page()
    assert Path(response.path) == ROOT / "app" / "static" / "sources.html"
    html = (ROOT / "app" / "static" / "sources.html").read_text(encoding="utf-8")
    assert 'src="/assets/sources.js"' in html
    assert 'href="/assets/sources.css"' in html


def test_yemen_country_observatory_has_real_api_backed_template():
    paths = {route.path for route in fastapi_app.routes}
    assert "/countries/{country_code}" in paths
    response = country_page("ye")
    assert Path(response.path) == ROOT / "app" / "static" / "country.html"
    html = (ROOT / "app" / "static" / "country.html").read_text(encoding="utf-8")
    assert 'src="/assets/country.js"' in html
    assert "نافذة المشاهدة" in html
    assert "لا تُنسب الأخبار إلى اليمن" in html


def test_http_compression_and_cache_policy_are_configured_safely():
    assert any(item.cls is GZipMiddleware and item.kwargs.get("minimum_size") == 1024
               and item.kwargs.get("compresslevel") == 5 for item in fastapi_app.user_middleware)
    assert _response_cache_control("/assets/app.js") == "public, max-age=300, must-revalidate"
    assert _response_cache_control("/api/v1/providers/usgs/snapshot") == "private, no-store"
    assert _response_cache_control("/api/v1/admin/overview") == "private, no-store"
    assert _response_cache_control("/api/v1/auth/login") == "private, no-store"
    assert _response_cache_control("/api/v1/auth/me") == "private, no-store"
    assert _response_cache_control("/admin") == "no-cache, max-age=0, must-revalidate"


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
