"""Explicit reconciliation between the locked layer manifest and real provider adapters.

This registry describes implementation capability, not provider health. A layer stays
unconfigured until a separate runtime health/freshness check confirms usable records.
"""
from __future__ import annotations

from typing import Any

# source_key names the actual source integration; adapter names an existing API path.
# "candidate" and "context_only" must never be presented as plotted live positions.
PROVIDER_BINDINGS: dict[str, dict[str, Any]] = {
    "geo_admin_yemen": {"source_key": None, "adapter": None, "state": "reference_only", "requires_key": False},
    "gdelt_events": {"source_key": "gdelt_doc", "adapter": "news_context_only", "state": "context_only", "requires_key": False},
    "rss_security": {"source_key": "rss_ingestion", "adapter": "editorial_review", "state": "review_pipeline_only", "requires_key": False},
    "gdelt_diplomacy": {"source_key": "gdelt_doc", "adapter": "news_context_only", "state": "context_only", "requires_key": False},
    "aoi_registry": {"source_key": None, "adapter": None, "state": "reference_only", "requires_key": False},
    "editorial_feed": {"source_key": None, "adapter": "editorial_review", "state": "editorial_only", "requires_key": False},
    "adsb_civil": {"source_key": "adsb_lol", "adapter": "aviation_tracks", "state": "adapter_available", "requires_key": False},
    "adsb_mil": {"source_key": None, "adapter": None, "state": "not_integrated", "requires_key": True},
    "airspace_ref": {"source_key": None, "adapter": None, "state": "reference_pending", "requires_key": False},
    "airports_open": {"source_key": None, "adapter": None, "state": "not_integrated", "requires_key": False},
    "notam_public": {"source_key": None, "adapter": None, "state": "not_integrated", "requires_key": False},
    "adsb_agg": {"source_key": "adsb_lol", "adapter": None, "state": "derived_pending", "requires_key": True},
    "ais_red_sea": {"source_key": "openwaters", "adapter": "maritime_tracks:red_sea", "state": "adapter_available", "requires_key": False},
    "ais_mandeb": {"source_key": "openwaters", "adapter": "maritime_tracks:bab_mandeb", "state": "adapter_available", "requires_key": False},
    "ais_gulf_aden": {"source_key": "openwaters", "adapter": "maritime_tracks:gulf_aden", "state": "adapter_available", "requires_key": False},
    "ais_arabian_sea": {"source_key": "openwaters", "adapter": "maritime_tracks:arabian_sea", "state": "adapter_available", "requires_key": False},
    "usgs": {"source_key": "usgs_quakes", "adapter": "editorial_ingest_only", "state": "ingest_only", "requires_key": False},
}


def get_layer_provider_binding(layer: dict[str, Any]) -> dict[str, Any]:
    """Return a safe, serializable binding descriptor for one manifest layer."""
    provider = layer.get("provider")
    binding = PROVIDER_BINDINGS.get(provider) if isinstance(provider, str) else None
    if binding is None:
        return {
            "provider_id": provider,
            "source_key": None,
            "adapter": None,
            "state": "unconfigured",
            "requires_key": bool(layer.get("requires_key")),
            "map_adapter_available": False,
        }
    return {
        "provider_id": provider,
        **binding,
        "map_adapter_available": binding["adapter"] in {
            "aviation_tracks", "maritime_tracks:red_sea", "maritime_tracks:bab_mandeb",
            "maritime_tracks:gulf_aden", "maritime_tracks:arabian_sea"
        },
    }


def validate_manifest_provider_bindings(manifest: dict[str, Any]) -> None:
    """Fail closed if a named provider is missing an explicit disposition."""
    layers = manifest.get("layers")
    if not isinstance(layers, list):
        raise ValueError("manifest layers must be a list")
    unknown = sorted({
        item.get("provider")
        for item in layers
        if isinstance(item, dict)
        and isinstance(item.get("provider"), str)
        and item.get("provider") not in PROVIDER_BINDINGS
    })
    if unknown:
        raise ValueError("unmapped layer providers: " + ", ".join(unknown))
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("each manifest layer must be an object")
        binding = get_layer_provider_binding(layer)
        if bool(layer.get("requires_key")) != bool(binding["requires_key"]):
            raise ValueError(
                f"requires_key mismatch for {layer.get('key')}: "
                f"manifest={layer.get('requires_key')} binding={binding['requires_key']}"
            )
