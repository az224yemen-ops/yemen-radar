"""Strict integrity checks for the isolated 48-layer preview manifest."""
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field

EXPECTED_LAYER_COUNT = 48
EXPECTED_CATEGORIES = {
    "events": ["yemen_governorates", "geopolitical_incidents", "security_deployments", "diplomatic_missions", "areas_of_interest", "verified_field_reports"],
    "aviation": ["civil_adsb", "military_aviation_feed", "air_corridors", "airports_hubs", "flight_delays_notam", "aviation_density_grid"],
    "maritime": ["red_sea_ais", "bab_el_mandeb_ais", "gulf_of_aden_ais", "arabian_sea_gulf_ais", "ports_terminals", "suez_chokepoints"],
    "seismic": ["usgs_earthquakes", "volcanic_activity", "tsunami_advisories", "wildfires_thermal", "floods_storms", "fault_lines_ref"],
    "cams": ["public_webcams_yemen_reg", "port_cams_verified", "traffic_cams_public", "weather_cams", "news_broadcast_nodes", "stream_health_overlay"],
    "satellite": ["tle_recon_sat", "weather_sat_tracks", "optical_imagery_index", "sar_radar_footprints", "ground_stations", "orbit_coverage_belts"],
    "threats": ["maritime_risk_zones", "geo_alerts_feed", "sanctions_restrictions", "infrastructure_exposure", "cyber_comms_advisories", "escalation_heatmap"],
    "markets": ["oil_terminals_ref", "lng_pipelines_ref", "refineries_hubs", "bunker_fuel_ports", "freight_route_indices", "commodity_nodes"],
}
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = PACKAGE_ROOT / "config" / "map_layers_48.json"

class LayerCategory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    name: str
    layers: list[str] = Field(min_length=1)

class LayerManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: str
    locked_count: int
    categories: list[LayerCategory]

class LayerGuardReport(BaseModel):
    valid: bool
    expected_count: int
    actual_count: int
    errors: list[str] = Field(default_factory=list)

def load_layer_manifest(path: Path = MANIFEST_PATH) -> LayerManifest:
    return LayerManifest.model_validate_json(path.read_text(encoding="utf-8"))

def verify_layers_integrity(manifest: LayerManifest) -> LayerGuardReport:
    keys = [key for category in manifest.categories for key in category.layers]
    errors: list[str] = []
    if manifest.schema_version != "1.0.0":
        errors.append("schema_version must remain 1.0.0")
    if manifest.locked_count != EXPECTED_LAYER_COUNT:
        errors.append(f"locked_count must equal {EXPECTED_LAYER_COUNT}")
    if len(keys) != EXPECTED_LAYER_COUNT:
        errors.append(f"expected {EXPECTED_LAYER_COUNT} layers, found {len(keys)}")
    if len(set(keys)) != len(keys):
        errors.append("duplicate layer keys detected")
    if len(manifest.categories) != len(EXPECTED_CATEGORIES):
        errors.append("exactly 8 categories are required")
    actual = {category.key: category.layers for category in manifest.categories}
    if actual != EXPECTED_CATEGORIES:
        errors.append("category keys or their exact layer membership changed")
    return LayerGuardReport(valid=not errors, expected_count=EXPECTED_LAYER_COUNT, actual_count=len(keys), errors=errors)

def enforce_layers_on_startup() -> LayerManifest:
    manifest = load_layer_manifest()
    report = verify_layers_integrity(manifest)
    if not report.valid:
        raise RuntimeError("Layer manifest integrity failure: " + "; ".join(report.errors))
    return manifest
