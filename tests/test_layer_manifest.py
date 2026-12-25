import json
import tempfile
import unittest
from pathlib import Path

from app.maps.layer_guard import (
    EXPECTED_LAYER_COUNT, LayerManifestError, load_layer_manifest,
    verify_layers_integrity,
)


class LayerManifestTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).parents[1] / "config" / "map_layers_48.json"
        self.manifest = load_layer_manifest(self.path)

    def test_manifest_has_locked_inventory(self):
        self.assertEqual(len(self.manifest["layers"]), EXPECTED_LAYER_COUNT)
        self.assertEqual(len({x["key"] for x in self.manifest["layers"]}), 48)

    def test_integrity_accepts_identical_candidate(self):
        result = verify_layers_integrity(self.manifest, self.manifest["layers"])
        self.assertTrue(result["valid"])

    def test_integrity_rejects_deleted_layer(self):
        with self.assertRaises(LayerManifestError):
            verify_layers_integrity(self.manifest, self.manifest["layers"][:-1])

    def test_integrity_rejects_unapproved_category_change(self):
        candidate = [dict(x) for x in self.manifest["layers"]]
        candidate[0]["category"] = "aviation"
        with self.assertRaises(LayerManifestError):
            verify_layers_integrity(self.manifest, candidate)


if __name__ == "__main__":
    unittest.main()
