from fastapi.testclient import TestClient
from app.main import app
from app.maps.layer_guard import load_layer_manifest, verify_layers_integrity

def test_health_and_layer_catalog():
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["layers"] == 48
        assert health.json()["live_providers"] == []
        layers = client.get("/api/v1/maps/layers")
        assert layers.status_code == 200
        assert layers.json()["locked_count"] == 48
        assert sum(len(c["layers"]) for c in layers.json()["categories"]) == 48

def test_manifest_is_locked_and_unique():
    manifest = load_layer_manifest()
    report = verify_layers_integrity(manifest)
    assert report.valid, report.errors
    keys = [key for cat in manifest.categories for key in cat.layers]
    assert len(keys) == len(set(keys)) == 48

def test_category_rename_is_rejected():
    manifest = load_layer_manifest()
    changed = manifest.model_copy(update={
        "categories": [manifest.categories[0].model_copy(update={"key": "renamed"})] + manifest.categories[1:]
    })
    report = verify_layers_integrity(changed)
    assert not report.valid
    assert any("membership changed" in error for error in report.errors)

def test_layer_moved_between_categories_is_rejected():
    manifest = load_layer_manifest()
    categories = list(manifest.categories)
    first = categories[0].model_copy(update={"layers": categories[0].layers[:-1] + ["civil_adsb"]})
    second = categories[1].model_copy(update={"layers": ["yemen_governorates"] + categories[1].layers[1:]})
    changed = manifest.model_copy(update={"categories": [first, second] + categories[2:]})
    assert not verify_layers_integrity(changed).valid

def test_toggle_does_not_mutate_without_auth_contract():
    with TestClient(app) as client:
        response = client.post("/api/v1/maps/layers/yemen_governorates/toggle")
        assert response.status_code == 501
