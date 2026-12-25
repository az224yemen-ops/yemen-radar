"""Integrity guard for the locked YOSIN Ar 48-layer manifest.

This module validates configuration only. It never activates a provider or invents
source health; missing health remains unconfigured.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

EXPECTED_LAYER_COUNT = 48
EXPECTED_CATEGORIES = {
    "events", "aviation", "maritime", "seismic",
    "cams", "satellite", "threats", "markets",
}


class LayerManifestError(ValueError):
    pass


def load_layer_manifest(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_layer_manifest(data)
    return data


def validate_layer_manifest(data: dict[str, Any]) -> None:
    if data.get("schema_version") != "1.0.0":
        raise LayerManifestError("unsupported schema_version")
    if data.get("locked_count") != EXPECTED_LAYER_COUNT:
        raise LayerManifestError("locked_count must remain 48")
    layers = data.get("layers")
    if not isinstance(layers, list) or len(layers) != EXPECTED_LAYER_COUNT:
        raise LayerManifestError("manifest must contain exactly 48 layers")
    keys: list[str] = []
    categories: set[str] = set()
    for item in layers:
        if not isinstance(item, dict):
            raise LayerManifestError("each layer must be an object")
        key, category = item.get("key"), item.get("category")
        if not isinstance(key, str) or not key.strip():
            raise LayerManifestError("layer key is required")
        if key in keys:
            raise LayerManifestError(f"duplicate layer key: {key}")
        keys.append(key)
        if category not in EXPECTED_CATEGORIES:
            raise LayerManifestError(f"invalid category for {key}: {category}")
        categories.add(category)
        provider = item.get("provider")
        if provider is not None and (not isinstance(provider, str) or not provider.strip()):
            raise LayerManifestError(f"provider must be a verified name or null for {key}")
        if not isinstance(item.get("default_enabled"), bool):
            raise LayerManifestError(f"default_enabled must be boolean for {key}")
        if not isinstance(item.get("requires_key"), bool):
            raise LayerManifestError(f"requires_key must be boolean for {key}")
        if item.get("health", "unconfigured") not in {
            "green", "yellow", "red", "unconfigured"
        }:
            raise LayerManifestError(f"invalid health for {key}")
    if categories != EXPECTED_CATEGORIES:
        raise LayerManifestError("all eight categories must be represented")


def verify_layers_integrity(
    baseline: dict[str, Any],
    candidate_layers: list[dict[str, Any]],
    *,
    allow_category_change: bool = False,
    change_justification: str | None = None,
) -> dict[str, Any]:
    """Compare candidate entries with a trusted, independently loaded baseline."""
    validate_layer_manifest(baseline)
    if len(candidate_layers) != EXPECTED_LAYER_COUNT:
        raise LayerManifestError("candidate must contain exactly 48 layers")
    baseline_by_key = {x["key"]: x for x in baseline["layers"]}
    candidate_by_key: dict[str, dict[str, Any]] = {}
    for item in candidate_layers:
        key = item.get("key")
        if not isinstance(key, str) or key in candidate_by_key:
            raise LayerManifestError(f"missing or duplicate candidate key: {key}")
        candidate_by_key[key] = item
    missing = sorted(set(baseline_by_key) - set(candidate_by_key))
    added = sorted(set(candidate_by_key) - set(baseline_by_key))
    if missing or added:
        raise LayerManifestError(f"locked inventory changed; missing={missing}, added={added}")
    category_changes = [
        key for key, old in baseline_by_key.items()
        if candidate_by_key[key].get("category") != old["category"]
    ]
    if category_changes and not (allow_category_change and change_justification and change_justification.strip()):
        raise LayerManifestError("category change requires privileged approval and audit justification")
    return {
        "valid": True,
        "count": EXPECTED_LAYER_COUNT,
        "category_changes": category_changes,
        "added": [],
        "missing": [],
    }
