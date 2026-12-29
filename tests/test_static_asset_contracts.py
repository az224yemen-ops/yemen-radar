import json
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"


class InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            self.active = not bool(dict(attrs).get("src"))
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script":
            source = "".join(self.parts)
            if self.active and source.strip():
                self.scripts.append(source)
            self.active = False
            self.parts = []


class StaticAssetContractTests(unittest.TestCase):
    def test_map_manifest_is_valid_and_keeps_48_layers(self):
        manifest = json.loads((ROOT / "config" / "map_layers_48.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["locked_count"], 48)
        self.assertEqual(len(manifest["layers"]), 48)

    def test_yosin_live_map_bridge_is_included_by_public_page(self):
        page = (STATIC / "index-v3.html").read_text(encoding="utf-8")
        self.assertIn('/static/yosin-v1-live.js', page)
        self.assertIn('addLayer(current)', page)

    def test_javascript_files_and_inline_page_scripts_parse(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is unavailable; JavaScript syntax check was not run")
        sources = list(STATIC.rglob("*.js"))
        temp_paths = []
        with tempfile.TemporaryDirectory(prefix="yosin-static-js-") as temp_dir:
            for page_name in ("index-v3.html", "admin-v5.html", "admin.html", "index-v2.html"):
                parser = InlineScripts()
                parser.feed((STATIC / page_name).read_text(encoding="utf-8"))
                parser.close()
                for index, source in enumerate(parser.scripts):
                    target = Path(temp_dir) / f"{Path(page_name).stem}-{index}.js"
                    target.write_text(source, encoding="utf-8")
                    temp_paths.append(target)
            for source in [*sources, *temp_paths]:
                result = subprocess.run(
                    [node, "--check", str(source)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    msg=f"JavaScript syntax error in {source}:\n{result.stderr}",
                )


if __name__ == "__main__":
    unittest.main()
