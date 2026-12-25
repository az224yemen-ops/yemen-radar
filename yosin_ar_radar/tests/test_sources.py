import asyncio
from fastapi.testclient import TestClient
from app.main import app
from app.maps.layer_guard import load_layer_manifest
from app.maps.sources import LAYER_BINDINGS, PROVIDERS, check_provider

def test_every_locked_layer_has_an_explicit_source_disposition():
    manifest = load_layer_manifest()
    keys = [key for category in manifest.categories for key in category.layers]
    assert len(keys) == 48
    assert set(LAYER_BINDINGS) == set(keys)
    assert all(item["mode"] and item["label"] and isinstance(item["sources"], list) for item in LAYER_BINDINGS.values())

def test_source_registry_is_read_only_and_complete():
    with TestClient(app) as client:
        response = client.get("/api/v1/maps/sources")
        assert response.status_code == 200
        payload = response.json()
        assert payload["count"] == len(PROVIDERS)
        assert {"osm_tiles", "gdelt_doc", "usgs_quakes", "nasa_gibs", "celestrak_gp", "adsb_lol"} <= {p["key"] for p in payload["providers"]}

def test_source_check_does_not_claim_live_data_for_reachability():
    async def fake_check():
        return [{"key":"usgs_quakes","reachable":True,"live_data_confirmed":False}]
    import app.maps.router as router_module
    original = router_module.check_all_providers
    router_module.check_all_providers = fake_check
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/maps/sources/check")
            assert response.status_code == 200
            assert response.json()["reachable"] == 1
            assert response.json()["live_data_confirmed"] == 0
    finally:
        router_module.check_all_providers = original

def test_provider_without_check_endpoint_is_not_marked_reachable():
    provider = next(item for item in PROVIDERS if item["key"] == "openwaters")
    result = asyncio.run(check_provider(provider, None))
    assert result["reachable"] is False
    assert result["live_data_confirmed"] is False
    assert result["status"] == "integration_required"

def test_live_geojson_normalizers_reject_invalid_coordinates():
    from datetime import datetime, timezone
    from app.maps.live_data import normalize_usgs, normalize_adsb
    usgs = normalize_usgs({"features":[
        {"id":"valid","geometry":{"coordinates":[48.1,15.2,10]},"properties":{"time":1700000000000,"mag":3.2,"place":"test"}},
        {"id":"invalid","geometry":{"coordinates":[300,15,0]},"properties":{"time":1700000000000}}
    ]})
    assert len(usgs["features"]) == 1
    assert usgs["features"][0]["geometry"]["coordinates"][:2] == [48.1,15.2]
    adsb = normalize_adsb({"now":1700000000000,"ac":[
        {"hex":"abc123","lat":15.1,"lon":48.2,"flight":"TEST1 ","seen_pos":15},
        {"hex":"bad","lat":120,"lon":48,"seen_pos":2}
    ]}, fetched_at=datetime(2026,1,1,tzinfo=timezone.utc))
    assert len(adsb["features"]) == 1
    assert adsb["meta"]["fresh_positions"] == 1

def test_live_data_endpoint_refuses_unintegrated_layers():
    with TestClient(app) as client:
        unknown = client.get("/api/v1/maps/layers/not_a_layer/data")
        pending = client.get("/api/v1/maps/layers/geopolitical_incidents/data")
        assert unknown.status_code == 404
        assert pending.status_code == 409
