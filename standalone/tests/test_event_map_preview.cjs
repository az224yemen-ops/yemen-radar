const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "..", "app", "static", "assets", "app.js"),
  "utf8",
);

function createHarness() {
  const nodes = new Map();
  const createdLinks = [];
  const makeNode = (id) => {
    if (!nodes.has(id)) nodes.set(id, {
      id, textContent: "", innerHTML: "", value: "", dataset: {}, hidden: false, open: false,
      attributes: {}, listeners: {}, classList: { add() {}, remove() {}, toggle() {} },
      addEventListener(name, listener) { this.listeners[name] = listener; },
      setAttribute(name, value) { this.attributes[name] = value; },
      removeAttribute(name) { delete this.attributes[name]; },
      scrollIntoView() {},
      showModal() { this.open = true; },
      close() { this.open = false; this.listeners.close?.(); },
    });
    return nodes.get(id);
  };
  const canvasCalls = { drawImage: 0, arcs: 0, text: [] };
  const canvasContext = {
    save() {}, restore() {}, translate() {}, beginPath() {}, fill() {},
    arc() { canvasCalls.arcs += 1; }, fillRect() {},
    drawImage() { canvasCalls.drawImage += 1; },
    fillText(value) { canvasCalls.text.push(value); },
  };
  const canvas = {
    width: 0, height: 0,
    getContext() { return canvasContext; },
    toBlob(callback, type) { callback(new Blob(["captured map tile and event marker"], { type })); },
  };
  const container = {
    clientWidth: 800,
    clientHeight: 500,
    getBoundingClientRect() { return { left: 100, top: 50, right: 900, bottom: 550, width: 800, height: 500 }; },
    querySelectorAll(selector) { return selector.includes("leaflet-tile") ? [tile] : []; },
  };
  const tile = {
    complete: true, naturalWidth: 256, naturalHeight: 256,
    getBoundingClientRect() { return { left: 100, top: 50, right: 356, bottom: 306, width: 256, height: 256 }; },
  };
  const map = {
    invalidateSize() {}, getZoom() { return 6; },
    getCenter() { return { lat: 10, lng: 20 }; },
    flyToCalls: [], setViewCalls: [],
    listeners: {},
    once(name, callback) { this.listeners[name] = callback; },
    flyTo(...args) { this.flyToCalls.push(args); this.listeners.moveend?.(); },
    setView(...args) { this.setViewCalls.push(args); },
    getContainer() { return container; },
    latLngToContainerPoint() { return { x: 400, y: 250 }; },
  };
  const marker = {
    popup: "", removed: false, opened: false,
    bindPopup(value) { this.popup = value; return this; },
    addTo(target) { this.target = target; return this; },
    openPopup() { this.opened = true; return this; },
    remove() { this.removed = true; },
  };
  const document = {
    body: { appendChild() {} },
    addEventListener() {},
    getElementById: makeNode,
    createElement(tag) {
      if (tag === "canvas") return canvas;
      const node = { href: "", download: "", clicked: false, click() { this.clicked = true; }, remove() {} };
      if (tag === "a") createdLinks.push(node);
      return node;
    },
    querySelectorAll() { return []; },
  };
  const context = {
    AbortController, Blob, URL, Date, Math, Number, String, Array, Object, Promise,
    setTimeout, clearTimeout,
    requestAnimationFrame: (callback) => callback(),
    document,
    window: { L: {}, getComputedStyle: () => ({ opacity: "1" }), indexedDB: null },
    L: {
      marker() { return marker; },
      circleMarker(coordinates) {
        return { coordinates, popup: "", bindPopup(value) { this.popup = value; return this; },
          addTo(target) { target.markers.push(this); return this; } };
      },
      divIcon(options) { return options; },
    },
    fetch: async () => ({ ok: true, json: async () => ({}) }),
  };
  vm.runInNewContext(`${source}\nglobalThis.__test = { state, window, renderEvents, renderEventRows, setupEventActions, eventCoordinates, eventPopup, previewEvent, waitForMapTiles, captureMapCanvas, captureEventSnapshot, saveSnapshotLocally, downloadSnapshot };`, context);
  context.__test.state.maps.events = map;
  context.__test.state.basemaps.events = { key: "hybrid", definitions: { hybrid: { credit: "Esri hybrid" } } };
  return { app: context.__test, nodes, map, marker, tile, canvasCalls, createdLinks };
}

const event = {
  id: 41,
  title: "حدث موثق",
  summary: "وصف من سجل الحدث",
  latitude: 15.3694,
  longitude: 44.1910,
  source_url: "https://example.org/events/41",
  created_at: "2026-12-30T11:15:00+00:00",
};

test("renders real event IDs and exposes map preview plus screenshot actions", () => {
  const { app, nodes } = createHarness();
  app.renderEvents([event]);
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="41"/);
  assert.match(nodes.get("event-list").innerHTML, /معاينة على الخريطة/);
  assert.match(nodes.get("event-list").innerHTML, /التقاط لقطة/);
  assert.match(nodes.get("event-list").innerHTML, /example\.org/);
});

test("previews the selected event at exact coordinates with source and recorded time", () => {
  const { app, map, marker, nodes } = createHarness();
  app.renderEvents([event]);
  assert.equal(app.previewEvent(41), true);
  assert.deepEqual(Array.from(map.flyToCalls[0][0]), [15.3694, 44.191]);
  assert.equal(map.flyToCalls[0][1], 8);
  assert.equal(marker.opened, true);
  assert.match(marker.popup, /حدث موثق/);
  assert.match(marker.popup, /example\.org/);
  assert.match(marker.popup, /وقت التسجيل/);
  assert.match(marker.popup, /15\.36940, 44\.19100/);
  assert.match(marker.popup, /https:\/\/example\.org\/events\/41/);
  assert.match(nodes.get("event-action-feedback").textContent, /تم تحديد الحدث 41/);
});

test("does not place an event with absent or invalid coordinates", () => {
  const { app, map, nodes } = createHarness();
  app.renderEvents([{ ...event, latitude: null, longitude: null }]);
  assert.equal(app.previewEvent(41), false);
  assert.equal(map.flyToCalls.length, 0);
  assert.match(nodes.get("event-action-feedback").textContent, /لا يمكن معاينة هذا الحدث/);

  app.renderEvents([{ ...event, latitude: 95 }]);
  assert.equal(app.previewEvent(41), false);
  assert.equal(map.flyToCalls.length, 0);
});

test("event search filters the real published-event rows and updates the count", () => {
  const { app, nodes } = createHarness();
  const second = { ...event, id: 42, title: "رصد ملاحي", source_name: "مصدر بحري" };
  app.renderEvents([event, second]);
  app.setupEventActions();
  nodes.get("event-search").listeners.input({ target: { value: "مصدر بحري" } });
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="42"/);
  assert.doesNotMatch(nodes.get("event-list").innerHTML, /data-event-id="41"/);
  assert.equal(nodes.get("event-list-count").textContent, "1 / 2");
});

test("location and time filters distinguish valid coordinates and recent real timestamps", () => {
  const { app, nodes } = createHarness();
  const olderGeo = { ...event, id: 41, created_at: "2020-01-01T00:00:00Z" };
  const recent = { ...event, id: 42, title: "حدث حديث", created_at: new Date().toISOString() };
  const oldNoGeo = { ...event, id: 43, title: "حدث قديم", latitude: null, longitude: null, created_at: "2020-01-01T00:00:00Z" };
  app.renderEvents([olderGeo, recent, oldNoGeo]);
  app.setupEventActions();
  nodes.get("event-location-filter").listeners.change({ target: { value: "geo" } });
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="41"/);
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="42"/);
  assert.doesNotMatch(nodes.get("event-list").innerHTML, /data-event-id="43"/);
  nodes.get("event-period-filter").listeners.change({ target: { value: "24h" } });
  assert.doesNotMatch(nodes.get("event-list").innerHTML, /data-event-id="41"/);
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="42"/);
  assert.equal(nodes.get("event-list-count").textContent, "1 / 3");
  nodes.get("event-location-filter").listeners.change({ target: { value: "no-geo" } });
  nodes.get("event-period-filter").listeners.change({ target: { value: "all" } });
  assert.match(nodes.get("event-list").innerHTML, /data-event-id="43"/);
  assert.doesNotMatch(nodes.get("event-list").innerHTML, /data-event-id="42"/);
});

test("event sort changes the displayed order without changing source event data", () => {
  const { app, nodes } = createHarness();
  const older = { ...event, id: 42, title: "قديم", created_at: "2021-01-01T00:00:00Z" };
  const newer = { ...event, id: 43, title: "حديث", created_at: "2025-01-01T00:00:00Z" };
  app.renderEvents([older, newer]);
  app.setupEventActions();
  assert.ok(nodes.get("event-list").innerHTML.indexOf('data-event-id="43"') < nodes.get("event-list").innerHTML.indexOf('data-event-id="42"'));
  nodes.get("event-sort").listeners.change({ target: { value: "oldest" } });
  assert.ok(nodes.get("event-list").innerHTML.indexOf('data-event-id="42"') < nodes.get("event-list").innerHTML.indexOf('data-event-id="43"'));
  assert.equal(app.state.events[0].id, 42);
  assert.equal(app.state.events[1].id, 43);
});

test("published event map markers follow the active feed filters and are rebuilt without duplicates", () => {
  const { app, nodes } = createHarness();
  const unified = { markers: [], clearLayers() { this.markers = []; } };
  const eventMap = { markers: [], clearLayers() { this.markers = []; } };
  app.state.eventOverlays = { unified, events: eventMap };
  const second = { ...event, id: 42, title: "حدث آخر", source_name: "مصدر آخر" };
  app.renderEvents([event, second]);
  assert.equal(unified.markers.length, 2);
  assert.equal(eventMap.markers.length, 2);
  app.setupEventActions();
  nodes.get("event-search").listeners.input({ target: { value: "حدث موثق" } });
  assert.equal(unified.markers.length, 1);
  assert.equal(eventMap.markers.length, 1);
  assert.match(unified.markers[0].popup, /حدث موثق/);
  app.state.eventFilters.query = "";
  app.renderEventRows();
  assert.equal(unified.markers.length, 2, "re-render replaces markers instead of duplicating them");
});

test("captures loaded real map tiles and event marker before opening the PNG preview", async () => {
  const { app, map, tile, nodes, canvasCalls } = createHarness();
  app.renderEvents([event]);
  app.state.eventPreview = { eventId: "41", item: event, coordinates: app.eventCoordinates(event), marker: {}, mapId: "events" };
  const captured = await app.captureEventSnapshot(41);
  assert.equal(tile.complete, true);
  assert.ok(canvasCalls.drawImage > 0, "the map screenshot must composite actual tile images");
  assert.ok(canvasCalls.arcs >= 3, "the event marker must be drawn on top of the map");
  assert.equal(captured.blob.type, "image/png");
  assert.ok(captured.blob.size > 0);
  assert.equal(nodes.get("snapshot-dialog").open, true);
  assert.equal(nodes.get("snapshot-image").src, captured.objectUrl);
  assert.equal(nodes.get("snapshot-coordinates").textContent, "15.36940, 44.19100");
  assert.equal(map.flyToCalls.length, 0, "capture itself must not change the map center");
});

test("refuses to produce a screenshot when map tiles have not loaded", async () => {
  const { app, tile } = createHarness();
  tile.complete = false;
  app.renderEvents([event]);
  app.state.eventPreview = { eventId: "41", item: event, coordinates: app.eventCoordinates(event), marker: {}, mapId: "events" };
  await assert.rejects(() => app.captureEventSnapshot(41, 100), /لم يكتمل تحميل بلاطات الخريطة/);
  assert.equal(app.state.snapshot, null);
});

test("restores the prior map view after a capture started directly from the event list", async () => {
  const { app, map } = createHarness();
  app.state.activeMap = "events";
  app.renderEvents([event]);
  await app.captureEventSnapshot(41, 100);
  assert.equal(map.flyToCalls.length, 1, "the map must center on the event to compose the image");
  assert.deepEqual(Array.from(map.setViewCalls.at(-1)[0]), [10, 20]);
  assert.equal(map.setViewCalls.at(-1)[1], 6);
});

test("stores the actual PNG blob in browser-local IndexedDB", async () => {
  const { app } = createHarness();
  let stored = null;
  const database = {
    objectStoreNames: { contains: () => true },
    transaction() {
      const transaction = {
        objectStore: () => ({ put(value) { stored = value; } }),
      };
      Object.defineProperty(transaction, "oncomplete", { set(callback) { setTimeout(callback, 0); } });
      return transaction;
    },
    close() {},
  };
  app.state.snapshot = { item: event, blob: new Blob(["png"], { type: "image/png" }), objectUrl: "blob:test", capturedAt: "2026-12-30T12:00:00.000Z" };
  const request = { result: database, onupgradeneeded: null, onsuccess: null, onerror: null };
  // This is a behavior test of the storage contract; the fake IndexedDB completes a real transaction path.
  const contextIndexedDb = {
    open() {
      setTimeout(() => request.onsuccess?.(), 0);
      return request;
    },
  };
  app.window.indexedDB = contextIndexedDb;
  await app.saveSnapshotLocally(app.state.snapshot);
  assert.equal(stored.eventId, 41);
  assert.equal(stored.image.type, "image/png");
  assert.equal(stored.sourceUrl, event.source_url);
});

test("download opens an anchor for the actual captured PNG object URL", () => {
  const { app, createdLinks } = createHarness();
  app.state.snapshot = { item: event, blob: new Blob(["png"], { type: "image/png" }), objectUrl: "blob:captured-png", capturedAt: "2026-12-30T12:00:00.000Z" };
  app.downloadSnapshot();
  assert.equal(createdLinks.length, 1);
  assert.equal(createdLinks[0].href, "blob:captured-png");
  assert.match(createdLinks[0].download, /^yosin-event-41-/);
  assert.equal(createdLinks[0].clicked, true);
});
