"""Strict integrity checks for the isolated 48-layer preview manifest."""
import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, ValidationError

EXPECTED_LAYER_COUNT = 48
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
    errors: list[str] = []

def load_layer_manifest(path: Path = MANIFEST_PATH) -> LayerManifest:
    return LayerManifest.model_validate_json(path.read_text(encoding="utf-8"))

def verify_layers_integrity(manifest: LayerManifest) -> LayerGuardReport:
    keys = [key for category in manifest.categories for key in category.layers]
    errors: list[str] = []
    if manifest.locked_count != EXPECTED_LAYER_COUNT:
        errors.append(f"locked_count must equal {EXPECTED_LAYER_COUNT}")
    if len(keys) != EXPECTED_LAYER_COUNT:
        errors.append(f"expected {EXPECTED_LAYER_COUNT} layers, found {len(keys)}")
    if len(set(keys)) != len(keys):
        errors.append("duplicate layer keys detected")
    if len(manifest.categories) != 8:
        errors.append("exactly 8 categories are required")
    if any(len(category.layers) != 6 for category in manifest.categories):
        errors.append("each category must contain exactly 6 layers")
    return LayerGuardReport(valid=not errors, expected_count=EXPECTED_LAYER_COUNT, actual_count=len(keys), errors=errors)

def enforce_layers_on_startup() -> LayerManifest:
    manifest = load_layer_manifest()
    report = verify_layers_integrity(manifest)
    if not report.valid:
        raise RuntimeError("Layer manifest integrity failure: " + "; ".join(report.errors))
    return manifest
