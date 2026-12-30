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

    def test_spaceflight_feed_states_with_local_fetch_mocks(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is unavailable; behavioral feed test was not run")

        parser = InlineScripts()
        parser.feed((STATIC / "index-v3.html").read_text(encoding="utf-8"))
        parser.close()
        script = next(source for source in parser.scripts if "function loadSpaceflightFeed()" in source)

        def section(start, end):
            start_at = script.index(start)
            end_at = script.index(end, start_at)
            return script[start_at:end_at]

        fetch_json = section("  function fetchJSON(", "\n  function fetchText(")
        render_feeds = section("  function renderFeeds()", "\n\n  /* ================= TICKERS ================= */")
        load_spaceflight = section("  function loadSpaceflightFeed()", "\n\n  if (document.readyState")
        harness = r'''const assert = require("node:assert/strict");
const state = {
  live: { usgs: [{ properties: { mag: 3.2, place: "Local mocked USGS item", url: "", time: 0 } }], eonet: [], spaceflight: [] },
  spaceflightFeedStatus: "loading", spaceflightFeedError: ""
};
const S = { spaceflight: { url: "https://mock.invalid/spaceflight" } };
const elements = { feedList: { innerHTML: "جارٍ تحميل الخلاصات…" }, feedCount: { textContent: "" } };
const document = { getElementById: (id) => elements[id] };
const t = (key) => key === "noData" ? "لا توجد بيانات" : key;
const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, "_");
const fmtDate = () => "date";
const fmtTime = () => "time";
const renderTickers = () => {};
const warnings = [];
const console = { warn: (...values) => warnings.push(values.join(" ")) };
'''+fetch_json+"\n"+render_feeds+"\n"+load_spaceflight+r'''
function setFetch(handler) { global.fetch = handler; }
function response(body, options = {}) {
  return { ok: options.ok !== false, status: options.status || 200, json: async () => body };
}
function reset() {
  state.live.usgs = [{ properties: { mag: 3.2, place: "Local mocked USGS item", url: "", time: 0 } }];
  state.live.eonet = [];
  state.live.spaceflight = [];
  state.spaceflightFeedStatus = "loading";
  state.spaceflightFeedError = "";
  elements.feedList.innerHTML = "جارٍ تحميل الخلاصات…";
  elements.feedCount.textContent = "";
}
async function run() {
  reset();
  setFetch(async () => { throw new TypeError("mock network failure"); });
  await loadSpaceflightFeed();
  assert.equal(state.spaceflightFeedStatus, "error");
  assert.match(elements.feedList.innerHTML, /فشل الشبكة/);
  assert.match(elements.feedList.innerHTML, /Local mocked USGS item/);
  assert.equal(state.live.usgs.length, 1, "spaceflight failure must preserve other source data");

  reset();
  const nativeSetTimeout = global.setTimeout;
  global.setTimeout = (callback) => nativeSetTimeout(callback, 1);
  setFetch((_url, options) => new Promise((_resolve, reject) => {
    options.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
  }));
  await loadSpaceflightFeed();
  global.setTimeout = nativeSetTimeout;
  assert.equal(state.spaceflightFeedStatus, "error");
  assert.match(elements.feedList.innerHTML, /انتهت مهلة/);

  reset();
  setFetch(async () => response({}, { ok: false, status: 503 }));
  await loadSpaceflightFeed();
  assert.match(elements.feedList.innerHTML, /HTTP غير ناجحة/);

  reset();
  setFetch(async () => ({ ok: true, json: async () => { throw new SyntaxError("invalid JSON"); } }));
  await loadSpaceflightFeed();
  assert.match(elements.feedList.innerHTML, /ليست JSON صالحاً/);

  reset();
  setFetch(async () => response({ data: [] }));
  await loadSpaceflightFeed();
  assert.equal(state.spaceflightFeedStatus, "error");
  assert.match(elements.feedList.innerHTML, /استجابة خلاصة الفضاء غير متوقعة/);
  assert.doesNotMatch(elements.feedList.innerHTML, /لا توجد بيانات/);

  reset();
  state.live.usgs = [];
  setFetch(async () => response({ results: [] }));
  await loadSpaceflightFeed();
  assert.equal(state.spaceflightFeedStatus, "empty");
  assert.match(elements.feedList.innerHTML, /لا توجد بيانات/);
  assert.doesNotMatch(elements.feedList.innerHTML, /تعذر|غير متوقعة|انتهت مهلة/);

  reset();
  setFetch(async () => response({ results: [{ title: "Local mocked spaceflight item", url: "", news_site: "Mock", published_at: "2026-01-01" }] }));
  await loadSpaceflightFeed();
  assert.equal(state.spaceflightFeedStatus, "loaded");
  assert.match(elements.feedList.innerHTML, /Local mocked spaceflight item/);
  assert.equal(String(elements.feedCount.textContent), "2");
  process.stdout.write("SPACEFLIGHT_BEHAVIOR_OK\n");
}
run().catch((error) => { process.stderr.write(String(error.stack || error) + "\n"); process.exitCode = 1; });
'''
        result = subprocess.run(
            [node, "-e", harness], capture_output=True, text=True, check=False, timeout=10
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("SPACEFLIGHT_BEHAVIOR_OK", result.stdout)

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
