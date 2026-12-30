const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "..", "app", "static", "assets", "app.js"),
  "utf8",
);

function harness(fetchImpl = async () => { throw new Error("network unavailable"); }) {
  const groups = Object.fromEntries(["unified", "events", "earth"].map((id) => [id, {
    markers: [],
    clearLayers() { this.markers = []; },
  }]));
  const nodes = {
    "provider-results": { textContent: "", innerHTML: "" },
    state: { textContent: "", dataset: {}, removeAttribute(name) { delete this[name]; } },
    detail: { textContent: "" },
    records: { textContent: "" },
    valid: { textContent: "" },
    geographic: { textContent: "" },
    plotted: { textContent: "" },
    "map-library-state": { textContent: "", classList: { add() {}, remove() {} } },
    "layer-list": { innerHTML: "", querySelectorAll() { return []; } },
  };
  const card = { querySelector(selector) {
    return ({ "[data-provider-state]": nodes.state, "[data-provider-detail]": nodes.detail,
      "[data-source-records]": nodes.records, "[data-source-geographic]": nodes.geographic,
      "[data-source-valid]": nodes.valid,
      "[data-source-plotted]": nodes.plotted })[selector] || null;
  } };
  const context = {
    AbortController,
    URL,
    clearTimeout,
    setTimeout,
    fetch: fetchImpl,
    document: {
      addEventListener() {},
      getElementById(id) {
        if (id === "provider-results") return nodes["provider-results"];
        if (id === "map-library-state") return nodes["map-library-state"];
        if (id.startsWith("source-")) return card;
        if (id === "layer-search") return { value: "" };
        if (id === "visible-layer-count") return { textContent: "" };
        if (id === "layer-list") return nodes["layer-list"];
        return null;
      },
      querySelector() { return null; },
    },
    L: {
      circleMarker(coordinates) {
        return {
          coordinates,
          popup: "",
          bindPopup(value) { this.popup = value; return this; },
          addTo(group) { group.markers.push(this); return this; },
        };
      },
      geoJSON(geometry) {
        const validPolygon = geometry?.type === "Polygon" && geometry.coordinates?.[0]?.length >= 4;
        return { geometry, getLayers() { return validPolygon ? [{}] : []; },
          addTo(group) { group.markers.push(this); return this; } };
      },
    },
    window: { location: { origin: "https://preview.invalid" }, L: null },
  };
  vm.runInNewContext(`${source}\nglobalThis.__app = { state, plotProviderResult, renderProviderLayers, renderPublishedEventMarkers, renderLayers, watchBasemapTiles, loadProvider, stateLabel, coordinateForRecord };`, context);
  context.__app.state.overlays = groups;
  context.window.L = context.L;
  return { app: context.__app, groups, nodes };
}

test("maps a live provider response into Leaflet order and shows the catalog source details", async () => {
  const eventTime = 1798636849701;
  const payload = {
    provider: "usgs",
    state: "online",
    count: 1,
    fetched_at: "2026-12-30T16:00:00Z",
    records: [{
      title: "M 3.1 earthquake",
      magnitude: 3.1,
      time: eventTime,
      url: "https://earthquake.usgs.gov/earthquakes/eventpage/example",
      point: { longitude: -149.2, latitude: 57.6 },
    }],
  };
  const { app, groups, nodes } = harness(async () => ({ ok: true, json: async () => payload }));
  app.state.providers.usgs = { name: "USGS Earthquake Hazards" };
  await app.loadProvider("usgs", null);

  assert.deepEqual(Array.from(groups.unified.markers[0].coordinates), [57.6, -149.2]);
  assert.match(groups.unified.markers[0].popup, /USGS Earthquake Hazards/);
  assert.match(groups.unified.markers[0].popup, /توقيت المصدر:/);
  assert.ok(groups.unified.markers[0].popup.includes(new Date(eventTime).toLocaleString("ar")));
  assert.match(groups.unified.markers[0].popup, /https:\/\/earthquake\.usgs\.gov\/earthquakes\/eventpage\/example/);
  assert.equal(app.state.providerMetrics.usgs.received, 1);
  assert.equal(app.state.providerMetrics.usgs.geographic, 1);
  assert.equal(app.state.providerMetrics.usgs.plotted, 1);
  assert.equal(nodes.records.textContent, "1");
  assert.equal(nodes.geographic.textContent, "1");
  assert.equal(nodes.plotted.textContent, "1");
});

test("re-render clears previous overlays instead of duplicating earthquake and wildfire markers", () => {
  const { app, groups } = harness();
  app.state.providers.usgs = { name: "USGS Earthquake Hazards" };
  app.state.providers.nasa_eonet_wildfires = { name: "NASA EONET · wildfires" };
  app.state.layerEnabled = { usgs_earthquakes: true, wildfires_thermal: true };
  app.state.providerData = {
    usgs: { records: [{ point: { longitude: 44.2, latitude: 13.1 } }] },
    nasa_eonet_wildfires: { records: [{ point: { longitude: -95.3, latitude: 30.1 } }] },
  };

  app.renderProviderLayers();
  assert.equal(groups.unified.markers.length, 2);
  app.renderProviderLayers();
  assert.equal(groups.unified.markers.length, 2);
  assert.equal(groups.events.markers.length, 2);
  assert.equal(groups.earth.markers.length, 2);
  assert.deepEqual(Array.from(groups.unified.markers[0].coordinates), [13.1, 44.2]);
  assert.deepEqual(Array.from(groups.unified.markers[1].coordinates), [30.1, -95.3]);
});

test("a failed source refresh preserves its last good markers and other providers", async () => {
  const { app, groups, nodes } = harness(async () => { throw new Error("network unavailable"); });
  app.state.providers.usgs = { name: "USGS Earthquake Hazards" };
  app.state.layerEnabled = { usgs_earthquakes: true, wildfires_thermal: true };
  app.state.providerData = {
    usgs: { records: [{ point: { longitude: 40, latitude: 12 } }] },
    nasa_eonet_wildfires: { records: [{ point: { longitude: -95, latitude: 30 } }] },
  };
  app.renderProviderLayers();
  assert.equal(groups.unified.markers.length, 2);

  await app.loadProvider("usgs", null);

  assert.ok(app.state.providerData.usgs);
  assert.equal(app.state.layerEnabled.usgs_earthquakes, true);
  assert.equal(app.state.providerMetrics.usgs.received, 1);
  assert.equal(app.state.providerMetrics.usgs.geographic, 1);
  assert.equal(app.state.providerMetrics.usgs.plotted, 1);
  assert.equal(groups.unified.markers.length, 2);
  assert.deepEqual(Array.from(groups.unified.markers[0].coordinates), [12, 40]);
  assert.deepEqual(Array.from(groups.unified.markers[1].coordinates), [30, -95]);
  assert.match(nodes["provider-results"].textContent, /آخر بيانات ناجحة ظاهرة/);
});

test("NASA EONET polygon geometry is passed to Leaflet without a fabricated point", () => {
  const geometry = { type: "Polygon", coordinates: [[[45, 14], [46, 14], [46, 15], [45, 14]]] };
  const { app, groups } = harness();
  app.state.providers.nasa_eonet_wildfires = { name: "NASA EONET · wildfires" };
  app.state.layerEnabled = { wildfires_thermal: true };
  app.state.providerData = { nasa_eonet_wildfires: { records: [{ id: "eonet-1", title: "Fire polygon", geometry }] } };
  app.renderProviderLayers();
  assert.equal(groups.unified.markers.length, 1);
  assert.deepEqual(groups.unified.markers[0].geometry, geometry);
  assert.equal(app.state.providerMetrics.nasa_eonet_wildfires.geographic, 1);
  assert.equal(app.state.providerMetrics.nasa_eonet_wildfires.plotted, 1);
});

test("empty Leaflet GeoJSON layers are not counted as plotted records", () => {
  const { app, groups } = harness();
  app.state.providers.nasa_eonet_wildfires = { name: "NASA EONET · wildfires" };
  app.state.layerEnabled = { wildfires_thermal: true };
  app.state.providerData = { nasa_eonet_wildfires: { records: [{ id: "invalid", geometry: { type: "Polygon", coordinates: [] } }] } };
  app.renderProviderLayers();
  assert.equal(groups.unified.markers.length, 0);
  assert.equal(app.state.providerMetrics.nasa_eonet_wildfires.plotted, 0);
});

test("invalid coordinates are not counted as geographic or plotted records", async () => {
  const payload = { provider: "usgs", state: "online", count: 1,
    records: [{ title: "Invalid point", point: { latitude: 95, longitude: 44 } }] };
  const { app, groups } = harness(async () => ({ ok: true, json: async () => payload }));
  app.state.providers.usgs = { name: "USGS Earthquake Hazards" };
  await app.loadProvider("usgs", null);
  assert.equal(groups.unified.markers.length, 0);
  assert.equal(app.state.providerMetrics.usgs.received, 1);
  assert.equal(app.state.providerMetrics.usgs.geographic, 0);
  assert.equal(app.state.providerMetrics.usgs.plotted, 0);
});

test("administratively disabled providers have an explicit user-facing status", () => {
  const { app, nodes } = harness();
  assert.match(app.stateLabel("disabled_by_admin"), /معطل إداريًا/);
  app.state.layers = [{ key: "civil_adsb", category: "aviation", adapter_available: true,
    enabled: false, connection_state: "disabled_by_admin", provider: "ADSB.lol" }];
  app.renderLayers();
  assert.match(nodes["layer-list"].innerHTML, /disabled/);
  assert.match(nodes["layer-list"].innerHTML, /معطلة إداريًا/);
});

test("published geolocated events appear in unified and event maps without duplicates", () => {
  const { app, groups } = harness();
  app.state.eventOverlays = { unified: groups.unified, events: groups.events };
  app.state.events = [
    { id: 1, title: "زلزال موثق", latitude: 13.2, longitude: 44.1, source_url: "https://earthquake.usgs.gov/item/1", created_at: "2026-12-30T00:00:00Z" },
    { id: 2, title: "خبر بلا إحداثيات", latitude: null, longitude: null, source_url: "https://example.org/2" },
  ];
  assert.equal(app.renderPublishedEventMarkers(), 1);
  assert.equal(groups.unified.markers.length, 1);
  assert.equal(groups.events.markers.length, 1);
  assert.match(groups.unified.markers[0].popup, /زلزال موثق/);
  assert.match(groups.events.markers[0].popup, /earthquake\.usgs\.gov/);
  assert.equal(app.renderPublishedEventMarkers(), 1);
  assert.equal(groups.unified.markers.length, 1);
  assert.equal(groups.events.markers.length, 1);
});

test("map status does not claim tiles are ready until a tileload event arrives", () => {
  const { app, nodes } = harness();
  const listeners = {};
  const layer = { on(name, callback) { listeners[name] = callback; } };
  app.state.activeMap = "unified";
  app.state.basemaps.unified = { layer };
  nodes["map-library-state"].textContent = "الخريطة مهيأة · ننتظر استجابة بلاطات Esri Hybrid";
  app.watchBasemapTiles(layer, "unified", "hybrid");
  assert.match(nodes["map-library-state"].textContent, /ننتظر استجابة/);
  listeners.tileload();
  assert.match(nodes["map-library-state"].textContent, /وصلت بلاطة حقيقية/);
});
