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
  };
  const card = { querySelector(selector) { return selector === "[data-provider-state]" ? nodes.state : nodes.detail; } };
  const context = {
    AbortController,
    clearTimeout,
    setTimeout,
    fetch: fetchImpl,
    document: {
      addEventListener() {},
      getElementById(id) {
        if (id === "provider-results") return nodes["provider-results"];
        if (id.startsWith("source-")) return card;
        if (id === "layer-search") return { value: "" };
        if (id === "visible-layer-count") return { textContent: "" };
        if (id === "layer-list") return { innerHTML: "", querySelectorAll() { return []; } };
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
    },
    window: { location: { origin: "https://preview.invalid" } },
  };
  vm.runInNewContext(`${source}\nglobalThis.__app = { state, plotProviderResult, renderProviderLayers, loadProvider };`, context);
  context.__app.state.overlays = groups;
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
  const { app, groups } = harness(async () => ({ ok: true, json: async () => payload }));
  app.state.providers.usgs = { name: "USGS Earthquake Hazards" };
  await app.loadProvider("usgs", null);

  assert.deepEqual(Array.from(groups.unified.markers[0].coordinates), [57.6, -149.2]);
  assert.match(groups.unified.markers[0].popup, /USGS Earthquake Hazards/);
  assert.match(groups.unified.markers[0].popup, /توقيت المصدر:/);
  assert.ok(groups.unified.markers[0].popup.includes(new Date(eventTime).toLocaleString("ar")));
  assert.match(groups.unified.markers[0].popup, /https:\/\/earthquake\.usgs\.gov\/earthquakes\/eventpage\/example/);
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

test("a failed source refresh clears only that source's old map points", async () => {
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

  assert.equal(app.state.providerData.usgs, undefined);
  assert.equal(app.state.layerEnabled.usgs_earthquakes, false);
  assert.equal(groups.unified.markers.length, 1);
  assert.deepEqual(Array.from(groups.unified.markers[0].coordinates), [30, -95]);
  assert.equal(nodes["provider-results"].textContent, "تعذر استكمال طلب المصدر عبر API.");
});
