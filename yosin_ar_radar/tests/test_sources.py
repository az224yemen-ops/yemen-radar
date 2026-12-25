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
