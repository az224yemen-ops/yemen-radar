import json
import unittest
from pathlib import Path

from app.maps.provider_bindings import (
    PROVIDER_BINDINGS, get_layer_provider_binding,
    validate_manifest_provider_bindings,
)


class ProviderBindingContractTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parents[1] / "config" / "map_layers_48.json"
        self.manifest = json.loads(path.read_text(encoding="utf-8"))

    def test_every_named_manifest_provider_has_an_explicit_disposition(self):
        validate_manifest_provider_bindings(self.manifest)
        named = {x["provider"] for x in self.manifest["layers"] if x.get("provider")}
        self.assertEqual(named, set(PROVIDER_BINDINGS))

    def test_public_adsb_and_ais_adapters_do_not_require_private_keys(self):
        by_key = {x["key"]: x for x in self.manifest["layers"]}
        for key in ("civil_adsb", "red_sea_ais", "bab_el_mandeb_ais", "gulf_of_aden_ais", "arabian_sea_gulf_ais"):
            binding = get_layer_provider_binding(by_key[key])
            self.assertFalse(binding["requires_key"])
            self.assertTrue(binding["map_adapter_available"])

    def test_gdelt_is_context_only_not_a_live_incident_map(self):
        by_key = {x["key"]: x for x in self.manifest["layers"]}
        binding = get_layer_provider_binding(by_key["geopolitical_incidents"])
        self.assertEqual(binding["state"], "context_only")
        self.assertFalse(binding["map_adapter_available"])

    def test_usgs_is_not_mislabeled_as_a_live_map_adapter(self):
        by_key = {x["key"]: x for x in self.manifest["layers"]}
        binding = get_layer_provider_binding(by_key["usgs_earthquakes"])
        self.assertEqual(binding["state"], "ingest_only")
        self.assertFalse(binding["map_adapter_available"])

    def test_null_provider_stays_unconfigured(self):
        layer = {"key": "port_cams_verified", "provider": None, "requires_key": False}
        binding = get_layer_provider_binding(layer)
        self.assertEqual(binding["state"], "unconfigured")
        self.assertFalse(binding["map_adapter_available"])


if __name__ == "__main__":
    unittest.main()
