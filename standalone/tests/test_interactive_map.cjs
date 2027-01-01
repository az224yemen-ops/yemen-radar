const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "app", "static", "assets", "map.js"), "utf8");
function harness() {
  const context = { URL, Date, Number, String, Map, Set, AbortController, setTimeout, clearTimeout,
    document: { addEventListener() {} }, window: { location: { href: "https://local.invalid/map" } } };
  vm.runInNewContext(`${source}\nglobalThis.__map = { mapEventSourceName, mapTimeValue, mapWithinWindow, mapCoordinates, mapGeometryEnvelope, mapShareState, mapReadShare, mapRecordMatches, mapProviderGeographicCount, mapProviderIsFresh, mapProviderAgeLabel, selectedMapProviderIds, mapState };`, context);
  return context.__map;
}

test("map coordinates preserve GeoJSON longitude/latitude ordering and reject invalid positions", () => {
  const map = harness();
  assert.deepEqual(Array.from(map.mapCoordinates({ point: { longitude: 47.2, latitude: 15.4 } })), [15.4, 47.2]);
  assert.deepEqual(Array.from(map.mapCoordinates({ geometry: { type: "Point", coordinates: [44.1, 13.3] } })), [13.3, 44.1]);
  assert.equal(map.mapCoordinates({ latitude: 95, longitude: 44 }), null);
  assert.equal(map.mapCoordinates({ latitude: null, longitude: null }), null);
  assert.equal(map.mapCoordinates({ geometry: { type: "Polygon", coordinates: [] } }), null);
});

test("event provenance label uses a validated source name or HTTP source host", () => {
  const map = harness();
  assert.equal(map.mapEventSourceName({ source_name: "USGS" }), "USGS");
  assert.equal(map.mapEventSourceName({ source_url: "https://earthquake.usgs.gov/event/1" }), "earthquake.usgs.gov");
  assert.equal(map.mapEventSourceName({ source_url: "javascript:alert(1)" }), "المصدر غير مسمى");
});

test("time windows use source timestamps and do not treat missing time as current", () => {
  const map = harness(), now = Date.parse("2026-12-30T12:00:00Z");
  assert.equal(map.mapWithinWindow({ time: now - 1200000 }, "1h", now), true);
  assert.equal(map.mapWithinWindow({ time: now - 7200000 }, "1h", now), false);
  assert.equal(map.mapWithinWindow({ title: "no source time" }, "24h", now), false);
  assert.equal(map.mapWithinWindow({ title: "no source time" }, "all", now), true);
});

test("share URL preserves region, filters, selected layers and map view", () => {
  const map = harness();
  const shared = map.mapShareState("https://local.invalid/map?discard=yes", {
    regionId: "red-sea", window: "7d", query: "quake", selectedLayerKeys: new Set(["usgs_earthquakes"]),
    category: "seismic", selectedItemKey: "event:42", basemap: "osm",
    latitude: 15.25, longitude: 43.5, zoom: 6,
  });
  const restored = map.mapReadShare(shared);
  assert.equal(restored.regionId, "red-sea");
  assert.equal(restored.window, "7d");
  assert.equal(restored.query, "quake");
  assert.equal(restored.category, "seismic");
  assert.equal(restored.selectedItemKey, "event:42");
  assert.equal(restored.basemap, "osm");
  assert.equal(restored.selectedLayerKeys.has("usgs_earthquakes"), true);
  assert.equal(restored.latitude, 15.25);
  assert.equal(restored.longitude, 43.5);
  assert.equal(restored.zoom, 6);
});

test("missing or invalid view coordinates stay unset instead of moving the map to Null Island", () => {
  const map = harness();
  const defaults = map.mapReadShare("https://local.invalid/map");
  assert.equal(defaults.latitude, null);
  assert.equal(defaults.longitude, null);
  assert.equal(defaults.zoom, null);
  const invalid = map.mapReadShare("https://local.invalid/map?lat=bad&lng=200&z=99");
  assert.equal(invalid.latitude, null);
  assert.equal(invalid.longitude, null);
  assert.equal(invalid.zoom, null);
});

test("provider geographic metric accepts the adapter contract without inventing a count", () => {
  const map = harness();
  assert.equal(map.mapProviderGeographicCount({ geographic_count: 7 }), 7);
  assert.equal(map.mapProviderGeographicCount({ geographic_record_count: 4 }), 4);
  assert.equal(map.mapProviderGeographicCount({ geographic_count: "7" }), null);
  assert.equal(map.mapProviderGeographicCount({}), null);
});

test("shared map layers request only distinct, enabled providers with implemented adapters", () => {
  const map = harness();
  map.mapState.layers = [
    { key: "usgs_earthquakes", provider_id: "usgs", adapter_available: true },
    { key: "usgs_secondary", provider_id: "usgs", adapter_available: true },
    { key: "civil_adsb", provider_id: "adsb_lol", adapter_available: true },
    { key: "ais_vessels", provider_id: "ais", adapter_available: false },
    { key: "opensky", provider_id: "opensky", adapter_available: true, connection_state: "disabled_by_admin" },
  ];
  map.mapState.sources.set("usgs", { enabled: true });
  map.mapState.sources.set("adsb_lol", { enabled: false });
  map.mapState.sources.set("opensky", { enabled: true });
  map.mapState.selectedLayerKeys = new Set(["usgs_earthquakes", "usgs_secondary", "civil_adsb", "ais_vessels", "opensky"]);
  assert.deepEqual(Array.from(map.selectedMapProviderIds()), ["usgs"]);
});

test("map source freshness expires by each provider window and labels retained data as delayed", () => {
  const map = harness();
  const now = Date.parse("2026-12-30T12:00:00Z");
  const recent = { is_live: true, last_success_at: "2026-12-30T11:59:00Z", freshness_seconds: 180 };
  const stale = { ...recent, last_success_at: "2026-12-30T11:55:00Z" };
  assert.equal(map.mapProviderIsFresh(recent, now), true);
  assert.match(map.mapProviderAgeLabel(recent, now), /^حديثة ·/);
  assert.equal(map.mapProviderIsFresh(stale, now), false);
  assert.match(map.mapProviderAgeLabel(stale, now), /^متأخرة ·/);
  assert.equal(map.mapProviderIsFresh({ ...recent, is_live: false }, now), false);
  assert.equal(map.mapProviderIsFresh({ is_live: true }, now), false);
});

test("regional and text filters select only records matching API-derived bounds", () => {
  const map = harness();
  map.mapState.regions = [{ id: "yemen", south: 11, north: 20, west: 42, east: 56 }];
  map.mapState.regionId = "yemen";
  map.mapState.query = "quake";
  map.mapState.window = "all";
  assert.equal(map.mapRecordMatches({ title: "Quake report", point: { latitude: 15, longitude: 47 } }), true);
  assert.equal(map.mapRecordMatches({ title: "Quake report", point: { latitude: 30, longitude: 47 } }), false);
  assert.equal(map.mapRecordMatches({ title: "Flood report", point: { latitude: 15, longitude: 47 } }), false);
  assert.equal(map.mapRecordMatches({ title: "Quake report", geometry: { type: "Polygon", coordinates: [[[43, 12], [44, 12], [44, 13], [43, 12]]] } }), true);
  assert.equal(map.mapRecordMatches({ title: "Quake report", geometry: { type: "Polygon", coordinates: [[[20, 2], [21, 2], [21, 3], [20, 2]]] } }), false);
});

test("source page status distinguishes known, adapter, disabled and actually live states", () => {
  const source = fs.readFileSync(path.join(__dirname, "..", "app", "static", "assets", "sources.js"), "utf8");
  const context = { URL, Date, String, Set, Map, document: { addEventListener() {} } };
  vm.runInNewContext(`${source}\nglobalThis.__sources = { sourceStatus, sourceStatusText, sourcePassesFilter, sourceMetrics, sourceLayerNames, sourceLayerMapUrl };`, context);
  const api = context.__sources;
  assert.equal(api.sourceStatus({ adapter_available: false, enabled: true, state: "not_connected" }), "not_connected");
  assert.equal(api.sourceStatus({ adapter_available: true, enabled: false, connection_state: "disabled_by_admin" }), "disabled_by_admin");
  assert.match(api.sourceStatusText({ adapter_available: true, enabled: true, state: "online", connection_state: "online", is_live: false }), /لا يثبت وحده/);
  assert.equal(api.sourcePassesFilter({ id: "usgs", name: "USGS", adapter_available: true, enabled: true, state: "not_connected" }, "adapter", ""), true);
  assert.equal(api.sourcePassesFilter({ id: "usgs", name: "USGS", adapter_available: true, enabled: true, is_live: false }, "live", ""), false);
  assert.match(api.sourceMetrics({ received_count: 8, valid_count: 6, geographic_record_count: 4, latency_ms: 120 }), /المستلم: 8 · الصالح: 6 · الجغرافي: 4 · الزمن: 120 ms/);
  assert.equal(api.sourceLayerMapUrl("usgs_earthquakes"), "/map?layers=usgs_earthquakes");
  assert.equal(api.sourceLayerMapUrl("layer with space"), "/map?layers=layer%20with%20space");
});

test("interactive map draws only valid API events and requested provider records", () => {
  const nodes = {
    "map-event-list": { innerHTML: "", querySelectorAll() { return []; } },
    "map-visible-count": { textContent: "" },
    "map-visible-count-top": { textContent: "" },
    "map-count-detail": { textContent: "" },
    "map-built-at": { textContent: "" },
    "map-update-label": { textContent: "" },
    "map-adapter-count": { textContent: "" },
    "map-fresh-count": { textContent: "" },
  };
  const makeGroup = () => ({ markers: [], clearLayers() { this.markers = []; }, addTo() { return this; } });
  const context = {
    URL, Date, Number, String, Map, Set, AbortController, setTimeout, clearTimeout,
    document: { addEventListener() {}, getElementById(id) { return nodes[id]; } },
    window: { location: { href: "https://local.invalid/map" }, history: { replaceState() {} } },
    L: {
      circleMarker(point) { return { point, popup: "", bindPopup(value) { this.popup = value; return this; }, on(_name, callback) { this.onClick = callback; return this; }, addTo(group) { group.markers.push(this); return this; } }; },
      layerGroup() { return makeGroup(); },
      geoJSON() { return { getLayers() { return []; }, addTo(group) { group.markers.push(this); return this; } }; },
    },
  };
  vm.runInNewContext(`${source}\nglobalThis.__map = { mapState, renderMapData };`, context);
  const map = context.__map;
  map.mapState.mapReady = true;
  map.mapState.map = { getCenter() { return { lat: 17, lng: 18 }; }, getZoom() { return 4; } };
  map.mapState.eventsLayer = makeGroup();
  map.mapState.events = [
    { id: 1, title: "Published record", source_name: "Verified source", source_url: "https://source.example/1", latitude: 15, longitude: 47, created_at: "2026-12-30T11:00:00Z" },
    { id: 2, title: "Invalid coordinates", latitude: 95, longitude: 44 },
  ];
  map.mapState.sources.set("usgs", { id: "usgs", name: "USGS", received_count: 1, valid_count: 1, geographic_record_count: 1, is_live: true, last_success_at: new Date(Date.now() - 10000).toISOString(), freshness_seconds: 600 });
  map.mapState.layers = [{ key: "usgs_earthquakes", provider_id: "usgs", adapter_available: true }];
  map.mapState.providerData.set("usgs", { provider: "USGS", state: "online", records: [{ title: "Earthquake", point: { latitude: 16, longitude: 48 }, time: Date.parse("2026-12-30T11:20:00Z"), url: "https://earthquake.usgs.gov/event/1" }] });
  map.mapState.builtAt = "2026-12-30T12:00:00Z";
  map.renderMapData();
  assert.equal(map.mapState.eventsLayer.markers.length, 1);
  assert.equal(map.mapState.providerLayers.get("usgs").markers.length, 1);
  assert.equal(nodes["map-visible-count"].textContent, "2");
  assert.equal(nodes["map-visible-count-top"].textContent, "2");
  assert.match(nodes["map-count-detail"].textContent, /من 1 حدثاً منشوراً ذا إحداثيات صالحة/);
  assert.match(nodes["map-count-detail"].textContent, /1 عنصراً أضافته Leaflet/);
  assert.equal(nodes["map-adapter-count"].textContent, "1");
  assert.equal(nodes["map-fresh-count"].textContent, "1");
  assert.match(map.mapState.eventsLayer.markers[0].popup, /Verified source/);
  assert.match(map.mapState.providerLayers.get("usgs").markers[0].popup, /earthquake\.usgs\.gov/);
});

test("Yemen observatory filters to the API viewport and rejects invalid coordinates", () => {
  const countrySource = fs.readFileSync(path.join(__dirname, "..", "app", "static", "assets", "country.js"), "utf8");
  const context = { Number, String, Map, document: { addEventListener() {} } };
  vm.runInNewContext(`${countrySource}\nglobalThis.__country = { countryPoint, countryInViewport };`, context);
  const country = context.__country;
  const region = { south: 11.5, north: 19.5, west: 42, east: 55.5 };
  assert.equal(country.countryInViewport({ latitude: 15, longitude: 47 }, region), true);
  assert.equal(country.countryInViewport({ latitude: 25, longitude: 47 }, region), false);
  assert.equal(country.countryInViewport({ latitude: 95, longitude: 47 }, region), false);
  assert.equal(country.countryInViewport({ latitude: null, longitude: 47 }, region), false);
});
