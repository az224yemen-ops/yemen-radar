"use strict";

const mapState = {
  map: null, base: null, baseKey: "hybrid", eventsLayer: null, providerLayers: new Map(),
  layers: [], events: [], regions: [], sources: new Map(), providerData: new Map(),
  plottedCounts: new Map(), eventMarkers: new Map(), requestErrors: new Map(), userLocationMarker: null,
  selectedLayerKeys: new Set(), regionId: "world", window: "all", query: "", category: "all",
  selection: null, selectedItemKey: null, builtAt: null, mapReady: false, loadingProviders: new Set(),
};

const MAP_CATEGORY_LABELS = {
  events: "أحداث", aviation: "طيران", maritime: "ملاحة", seismic: "زلازل",
  environment: "بيئة", satellite: "أقمار صناعية", weather: "طقس", cyber: "أمن سيبراني",
  economy: "اقتصاد", markets: "أسواق", reference: "مرجعية",
};
const MAP_PROVIDER_REFRESH_MS = 5 * 60 * 1000;

function mapText(value) { return String(value == null ? "" : value); }
function mapEsc(value) {
  return mapText(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}
function mapEventSourceName(record) {
  if (typeof record?.source_name === "string" && record.source_name.trim()) return record.source_name.trim();
  try {
    const url = new URL(record?.source_url || "");
    return ["http:", "https:"].includes(url.protocol) ? url.hostname : "المصدر غير مسمى";
  } catch (_error) { return "المصدر غير مسمى"; }
}
async function mapApi(path, options = {}) {
  const controller = new AbortController();
  const { timeout = 12000, ...fetchOptions } = options;
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" }, ...fetchOptions, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}
function mapTimeValue(item) {
  const value = item?.occurred_at || item?.created_at || item?.time || item?.updated || item?.observed_at || item?.published_at;
  if (typeof value === "number" && Number.isFinite(value)) return value;
  const parsed = Date.parse(value || "");
  return Number.isFinite(parsed) ? parsed : null;
}
function mapWithinWindow(item, windowKey, now = Date.now()) {
  if (windowKey === "all") return true;
  const span = { "1h": 3600000, "24h": 86400000, "7d": 604800000, "30d": 2592000000 }[windowKey];
  if (!span) return true;
  const timestamp = mapTimeValue(item);
  return timestamp != null && timestamp <= now && timestamp >= now - span;
}
function mapCoordinates(record) {
  const coordinateValue = (value) => value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
  if (record?.point && coordinateValue(record.point.latitude) && coordinateValue(record.point.longitude)) {
    const latitude = Number(record.point.latitude), longitude = Number(record.point.longitude);
    return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? [latitude, longitude] : null;
  }
  if (coordinateValue(record?.latitude) && coordinateValue(record?.longitude)) {
    const latitude = Number(record.latitude), longitude = Number(record.longitude);
    return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? [latitude, longitude] : null;
  }
  const coordinates = record?.geometry?.type === "Point" ? record.geometry.coordinates : null;
  if (Array.isArray(coordinates) && coordinateValue(coordinates[0]) && coordinateValue(coordinates[1])) {
    const longitude = Number(coordinates[0]), latitude = Number(coordinates[1]);
    return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? [latitude, longitude] : null;
  }
  return null;
}
function mapGeometryEnvelope(geometry) {
  const positions = [];
  const visit = (value) => {
    if (!Array.isArray(value)) return;
    if (value.length >= 2 && typeof value[0] === "number" && typeof value[1] === "number") {
      if (Number.isFinite(value[0]) && Number.isFinite(value[1]) && Math.abs(value[1]) <= 90 && Math.abs(value[0]) <= 180) positions.push([value[1], value[0]]);
      return;
    }
    value.forEach(visit);
  };
  visit(geometry?.coordinates);
  if (!positions.length) return null;
  return { south: Math.min(...positions.map((point) => point[0])), north: Math.max(...positions.map((point) => point[0])),
    west: Math.min(...positions.map((point) => point[1])), east: Math.max(...positions.map((point) => point[1])) };
}
function mapRegionMatches(record) {
  if (mapState.regionId === "world") return true;
  const region = mapState.regions.find((item) => item.id === mapState.regionId);
  const point = mapCoordinates(record);
  if (!region) return false;
  if (!point) {
    const envelope = mapGeometryEnvelope(record?.geometry);
    return Boolean(envelope && envelope.south <= region.north && envelope.north >= region.south
      && envelope.west <= region.east && envelope.east >= region.west);
  }
  return point[0] >= region.south && point[0] <= region.north && point[1] >= region.west && point[1] <= region.east;
}
function mapRecordMatches(record) {
  const needle = mapState.query.trim().toLocaleLowerCase("ar");
  const haystack = [record?.title, record?.summary, record?.source_name, record?.provider, record?.place, record?.callsign]
    .filter((value) => value != null).join(" ").toLocaleLowerCase("ar");
  return (!needle || haystack.includes(needle)) && mapWithinWindow(record, mapState.window) && mapRegionMatches(record);
}
function mapProviderGeographicCount(result) {
  const count = result?.geographic_record_count ?? result?.geographic_count;
  return Number.isInteger(count) && count >= 0 ? count : null;
}
function mapProviderIsFresh(provider, now = Date.now()) {
  if (provider?.is_live !== true) return false;
  const lastSuccess = Date.parse(provider.last_success_at || provider.fetched_at || "");
  if (!Number.isFinite(lastSuccess)) return false;
  const freshnessSeconds = Number(provider.freshness_seconds);
  const windowMs = Number.isFinite(freshnessSeconds) && freshnessSeconds > 0
    ? freshnessSeconds * 1000
    : MAP_PROVIDER_REFRESH_MS;
  const age = now - lastSuccess;
  return age >= -30000 && age <= windowMs;
}
function mapProviderAgeLabel(provider, now = Date.now()) {
  const lastSuccess = Date.parse(provider?.last_success_at || provider?.fetched_at || "");
  if (!Number.isFinite(lastSuccess)) return "لم يثبت نجاح سابق";
  const ageSeconds = Math.max(0, Math.floor((now - lastSuccess) / 1000));
  const age = ageSeconds < 60 ? `${ageSeconds} ث` : ageSeconds < 3600 ? `${Math.floor(ageSeconds / 60)} د` : `${Math.floor(ageSeconds / 3600)} س`;
  return `${mapProviderIsFresh(provider, now) ? "حديثة" : "متأخرة"} · منذ ${age}`;
}
function selectedMapProviderIds() {
  return [...new Set(mapState.layers
    .filter((layer) => mapState.selectedLayerKeys.has(layer.key)
      && layer.adapter_available
      && layer.connection_state !== "disabled_by_admin"
      && mapState.sources.get(layer.provider_id)?.enabled !== false)
    .map((layer) => layer.provider_id)
    .filter(Boolean))];
}
function restoreSharedMapLayers() {
  const validKeys = new Set(mapState.layers
    .filter((layer) => layer.adapter_available
      && layer.connection_state !== "disabled_by_admin"
      && mapState.sources.get(layer.provider_id)?.enabled !== false)
    .map((layer) => layer.key));
  mapState.selectedLayerKeys = new Set([...mapState.selectedLayerKeys].filter((key) => validKeys.has(key)));
  renderMapLayers();
  renderMapData();
  return selectedMapProviderIds();
}
function mapShareState(urlValue, view = {}) {
  const url = new URL(urlValue);
  const setOrDelete = (key, value) => value == null || value === "" ? url.searchParams.delete(key) : url.searchParams.set(key, String(value));
  setOrDelete("region", view.regionId && view.regionId !== "world" ? view.regionId : null);
  setOrDelete("window", view.window && view.window !== "all" ? view.window : null);
  setOrDelete("q", view.query || null);
  setOrDelete("category", view.category && view.category !== "all" ? view.category : null);
  const layers = [...(view.selectedLayerKeys || [])].sort();
  setOrDelete("layers", layers.length ? layers.join(",") : null);
  setOrDelete("item", view.selectedItemKey || null);
  setOrDelete("basemap", view.basemap && view.basemap !== "hybrid" ? view.basemap : null);
  if (Number.isFinite(view.latitude)) setOrDelete("lat", view.latitude.toFixed(4));
  if (Number.isFinite(view.longitude)) setOrDelete("lng", view.longitude.toFixed(4));
  if (Number.isFinite(view.zoom)) setOrDelete("z", Math.round(view.zoom));
  return url.toString();
}
function mapReadShare(urlValue) {
  const url = new URL(urlValue);
  const parseNumber = (key) => { const raw = url.searchParams.get(key); if (raw == null || raw.trim() === "") return null; const value = Number(raw); return Number.isFinite(value) ? value : null; };
  const latitude = parseNumber("lat"), longitude = parseNumber("lng"), zoom = parseNumber("z");
  return {
    regionId: url.searchParams.get("region") || "world",
    window: ["all", "1h", "24h", "7d", "30d"].includes(url.searchParams.get("window")) ? url.searchParams.get("window") : "all",
    query: url.searchParams.get("q") || "",
    category: url.searchParams.get("category") || "all",
    basemap: ["hybrid", "satellite", "osm", "terrain"].includes(url.searchParams.get("basemap")) ? url.searchParams.get("basemap") : "hybrid",
    selectedLayerKeys: new Set((url.searchParams.get("layers") || "").split(",").filter(Boolean)),
    selectedItemKey: url.searchParams.get("item") || null,
    latitude: Number.isFinite(latitude) && Math.abs(latitude) <= 90 ? latitude : null,
    longitude: Number.isFinite(longitude) && Math.abs(longitude) <= 180 ? longitude : null,
    zoom: Number.isFinite(zoom) && zoom >= 1 && zoom <= 18 ? zoom : null,
  };
}
function mapPopup(record, providerName) {
  const point = mapCoordinates(record);
  const sourceUrl = /^https?:\/\//i.test(record?.url || record?.source_url || "") ? (record.url || record.source_url) : null;
  const timestamp = record?.time ?? record?.updated ?? record?.observed_at ?? record?.published_at ?? record?.created_at;
  return `<div dir="rtl"><b>${mapEsc(record?.title || record?.name || record?.callsign || providerName)}</b><br><small>${mapEsc(providerName)} · ${mapEsc(timestamp ? new Date(timestamp).toLocaleString("ar") : "وقت المصدر غير متوفر")}</small>${point ? `<br><small>${point[0].toFixed(5)}, ${point[1].toFixed(5)}</small>` : ""}${sourceUrl ? `<br><a href="${mapEsc(sourceUrl)}" rel="noopener noreferrer" target="_blank">رابط المصدر ↗</a>` : ""}</div>`;
}
function mapBasemap(key) {
  const satellite = () => L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 18, attribution: "Tiles © Esri and imagery contributors" });
  const factories = {
    hybrid: () => L.layerGroup([satellite(), L.tileLayer("https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Labels © Esri" })]),
    satellite,
    osm: () => L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener noreferrer">إبلاغ عن مشكلة بالخريطة</a>' }),
    terrain: () => L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a> · SRTM · <a href="https://opentopomap.org/about" target="_blank" rel="noopener noreferrer">OpenTopoMap CC-BY-SA</a>' }),
  };
  return (factories[key] || factories.hybrid)();
}
function setMapBasemap(key) {
  if (!mapState.map) return;
  if (mapState.base) mapState.map.removeLayer(mapState.base);
  mapState.base = mapBasemap(key);
  mapState.baseKey = key;
  document.getElementById("map-credit").textContent = ({ hybrid: "Esri World Imagery · حدود وتسميات Esri", satellite: "Esri World Imagery", osm: "OpenStreetMap · بلاطات مجتمعية best-effort", terrain: "OpenTopoMap · OSM · SRTM" })[key] || "مصدر الخريطة";
  const tileState = document.getElementById("map-tile-state");
  tileState.textContent = `جارٍ طلب بلاطات ${key}…`;
  let loadedTiles = 0, failedTiles = 0;
  const tileLayers = typeof mapState.base.eachLayer === "function" ? [] : [mapState.base];
  if (typeof mapState.base.eachLayer === "function") mapState.base.eachLayer((layer) => tileLayers.push(layer));
  for (const tileLayer of tileLayers) {
    tileLayer.on("tileload", () => {
      if (mapState.base !== tileLayer && !mapState.base?.hasLayer?.(tileLayer)) return;
      loadedTiles += 1;
      tileState.textContent = failedTiles ? `وصلت ${loadedTiles} بلاطة · تعذر ${failedTiles}` : `وصلت بلاطات ${key}`;
      tileState.classList.toggle("error-state", failedTiles > 0 && loadedTiles === 0);
    });
    tileLayer.on("tileerror", () => {
      if (mapState.base !== tileLayer && !mapState.base?.hasLayer?.(tileLayer)) return;
      failedTiles += 1;
      tileState.textContent = loadedTiles ? `وصلت ${loadedTiles} بلاطة · تعذر ${failedTiles}` : `تعذر تحميل بلاطات ${key}`;
      tileState.classList.toggle("error-state", loadedTiles === 0);
    });
  }
  tileState.classList.remove("error-state");
  mapState.base.addTo(mapState.map);
}
function initializeInteractiveMap(share) {
  if (!window.L) {
    document.getElementById("map-tile-state").textContent = "Leaflet غير متاحة؛ تعذر تهيئة الخريطة.";
    document.getElementById("map-tile-state").classList.add("error-state");
    return false;
  }
  const initialCenter = share.latitude != null && share.longitude != null ? [share.latitude, share.longitude] : [17, 18];
  mapState.map = L.map("interactive-map", { zoomControl: false, preferCanvas: true, worldCopyJump: true }).setView(initialCenter, share.zoom || 2);
  setMapBasemap(share.basemap || "hybrid");
  mapState.eventsLayer = L.layerGroup().addTo(mapState.map);
  mapState.map.on("moveend", updateMapShareUrl);
  mapState.mapReady = true;
  return true;
}
function updateMapShareUrl() {
  if (!mapState.map) return;
  const center = mapState.map.getCenter(), url = mapShareState(window.location.href, {
    regionId: mapState.regionId, window: mapState.window, query: mapState.query, category: mapState.category, basemap: mapState.baseKey,
    selectedLayerKeys: mapState.selectedLayerKeys, latitude: center.lat, longitude: center.lng, zoom: mapState.map.getZoom(),
    selectedItemKey: mapState.selectedItemKey,
  });
  window.history.replaceState({}, "", url);
}
function mapLayerMetrics(layer) {
  const provider = mapState.sources.get(layer.provider_id) || {};
  const received = provider.received_count ?? provider.record_count;
  const valid = provider.valid_count;
  const geographic = provider.geographic_record_count;
  const plotted = mapState.plottedCounts.get(layer.provider_id);
  const value = (item) => item == null || item === "" || !Number.isFinite(Number(item)) ? "—" : String(Number(item));
  return `استلم ${value(received)} · صالح ${value(valid)} · جغرافي ${value(geographic)} · مرسوم ${value(plotted)}`;
}
function renderMapLayers() {
  const host = document.getElementById("map-layer-list");
  const visible = mapState.layers.filter((layer) => {
    const categoryMatch = mapState.category === "all" || layer.category === mapState.category;
    const query = mapState.query.trim().toLocaleLowerCase("ar");
    return categoryMatch && (!query || `${layer.key} ${layer.provider || ""} ${layer.provider_id || ""}`.toLocaleLowerCase("ar").includes(query));
  });
  document.getElementById("map-layer-total").textContent = `${visible.length} / ${mapState.layers.length}`;
  if (!visible.length) { host.innerHTML = '<p class="empty-state">لا توجد طبقات مطابقة.</p>'; return; }
  const groups = new Map();
  for (const layer of visible) {
    const category = layer.category || "other";
    if (!groups.has(category)) groups.set(category, []);
    groups.get(category).push(layer);
  }
  host.innerHTML = [...groups.entries()].map(([category, rows]) => `<section class="map-layer-group"><h3><span>${mapEsc(MAP_CATEGORY_LABELS[category] || category)}</span><b>${rows.length}</b></h3><div>${rows.map((layer) => {
    const provider = mapState.sources.get(layer.provider_id);
    const usable = Boolean(layer.adapter_available && layer.connection_state !== "disabled_by_admin" && provider?.enabled !== false);
    const checked = mapState.selectedLayerKeys.has(layer.key);
    const hasResult = mapState.providerData.has(layer.provider_id);
    const fresh = mapProviderIsFresh(provider);
    const loading = mapState.loadingProviders.has(layer.provider_id);
    const requestError = mapState.requestErrors.get(layer.provider_id);
    const failedLastRequest = ["timeout", "unavailable", "error", "invalid_response", "limited", "not_configured", "stale"].includes(provider?.state);
    const stateLabel = !layer.adapter_available ? "لا موصل" : !usable ? "معطل إداريًا" : loading ? "جارٍ طلب المصدر…" : requestError ? (hasResult ? "فشل API · أبقينا السابق" : "فشل API") : failedLastRequest ? (hasResult ? "فشل آخر طلب · السابق غير حي" : "فشل آخر طلب") : fresh && hasResult ? "بيانات حديثة" : hasResult && provider?.last_success_at ? "بيانات متأخرة · السابق ظاهر" : hasResult ? "نتيجة سابقة بالجلسة" : checked ? "محدد؛ لم يُطلب" : "متاح عند الطلب";
    const statusClass = !usable ? "disabled" : !requestError && fresh && hasResult ? "live" : "";
    const lastChecked = provider?.last_checked_at ? `آخر محاولة ${mapEsc(new Date(provider.last_checked_at).toLocaleString("ar"))}` : "لم يُطلب منذ بدء الخدمة";
    const lastSuccess = provider?.last_success_at ? ` · آخر نجاح ${mapEsc(new Date(provider.last_success_at).toLocaleString("ar"))} · ${mapEsc(mapProviderAgeLabel(provider))}` : " · لم يثبت نجاح سابق";
    const count = mapLayerMetrics(layer);
    return `<div class="map-layer-row"><input id="map-layer-${mapEsc(layer.key)}" type="checkbox" data-map-layer="${mapEsc(layer.key)}" ${checked ? "checked" : ""} ${usable ? "" : "disabled"}><label for="map-layer-${mapEsc(layer.key)}"><b>${mapEsc(layer.key.replaceAll("_", " "))}</b><small>${mapEsc(layer.provider || layer.provider_id || "مصدر غير معيّن")}</small><small>${mapEsc(count)}</small></label><span class="map-layer-state ${statusClass}">${mapEsc(stateLabel)}<small>${lastChecked}${lastSuccess}</small></span>${usable ? `<button class="map-layer-refresh" type="button" data-refresh-layer="${mapEsc(layer.key)}" aria-label="تحديث ${mapEsc(layer.key)}" title="طلب تحديث من المصدر">↻</button>` : "<span class=\"map-layer-refresh-placeholder\" aria-hidden=\"true\"></span>"}</div>`;
  }).join("")}</div></section>`).join("");
  host.querySelectorAll("input[data-map-layer]").forEach((input) => input.addEventListener("change", () => toggleMapLayer(input.dataset.mapLayer, input.checked)));
  host.querySelectorAll("button[data-refresh-layer]").forEach((button) => button.addEventListener("click", async () => {
    const layer = mapState.layers.find((item) => item.key === button.dataset.refreshLayer);
    if (!layer?.provider_id || mapState.loadingProviders.has(layer.provider_id)) return;
    mapState.selectedLayerKeys.add(layer.key);
    renderMapLayers();
    await requestMapProvider(layer.provider_id);
    renderMapLayers();
  }));
}
function renderMapFilters() {
  const categories = [...new Set(mapState.layers.map((layer) => layer.category).filter(Boolean))];
  const select = document.getElementById("map-category");
  const previous = mapState.category;
  select.innerHTML = '<option value="all">كل الفئات</option>' + categories.map((category) => `<option value="${mapEsc(category)}">${mapEsc(MAP_CATEGORY_LABELS[category] || category)}</option>`).join("");
  select.value = categories.includes(previous) ? previous : "all";
  mapState.category = select.value;
  select.onchange = () => { mapState.category = select.value; renderMapLayers(); updateMapShareUrl(); };
  const regionSelect = document.getElementById("map-region");
  regionSelect.innerHTML = '<option value="world">العالم</option>' + mapState.regions.map((region) => `<option value="${mapEsc(region.id)}">${mapEsc(region.name)} · نافذة مشاهدة</option>`).join("");
  regionSelect.value = mapState.regions.some((region) => region.id === mapState.regionId) ? mapState.regionId : "world";
  mapState.regionId = regionSelect.value;
  regionSelect.onchange = () => {
    mapState.regionId = regionSelect.value;
    const region = mapState.regions.find((item) => item.id === mapState.regionId);
    if (region) mapState.map?.fitBounds([[region.south, region.west], [region.north, region.east]], { padding: [24, 24] });
    renderMapData();
    updateMapShareUrl();
  };
}
function mapSelection(record, providerName, type = "event", providerId = null) {
  mapState.selection = { record, providerName, type, providerId };
  mapState.selectedItemKey = type === "event" ? `event:${record?.id}` : `provider:${providerId || record?.provider || "provider"}:${record?.id || "unknown"}`;
  const sourceUrl = record?.source_url || record?.url;
  const safeUrl = typeof sourceUrl === "string" && /^https?:\/\//i.test(sourceUrl) ? sourceUrl : null;
  const point = mapCoordinates(record);
  const timestamp = record?.occurred_at || record?.created_at || record?.time || record?.updated || record?.observed_at || record?.published_at;
  document.getElementById("map-selection").innerHTML = `<div class="map-detail-title">${mapEsc(record?.title || record?.name || record?.callsign || "عنصر محدد")}</div><div class="map-detail-lines"><span>النوع: ${type === "event" ? "حدث منشور" : "نتيجة مصدر"}</span><span>المصدر: ${mapEsc(providerName || "غير مسمى")}</span><span>الوقت: ${mapEsc(timestamp ? new Date(timestamp).toLocaleString("ar") : "غير متوفر")}</span>${point ? `<span>الإحداثيات: ${point[0].toFixed(5)}, ${point[1].toFixed(5)}</span>` : ""}${safeUrl ? `<a href="${mapEsc(safeUrl)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>` : "<span>رابط المصدر غير متوفر</span>"}</div>`;
  updateMapShareUrl();
}
function mapFilteredEvents() {
  return mapState.events.filter((event) => mapCoordinates(event) && mapRecordMatches(event));
}
function renderMapData() {
  if (!mapState.mapReady) return;
  mapState.eventsLayer.clearLayers();
  mapState.eventMarkers.clear();
  const itemMarkers = new Map();
  let eventMarkers = 0;
  const validGeographicEvents = mapState.events.filter((event) => mapCoordinates(event));
  const eventRows = mapFilteredEvents();
  for (const event of eventRows) {
    const point = mapCoordinates(event);
    if (!point) continue;
    const source = mapEventSourceName(event);
    const marker = L.circleMarker(point, { radius: 7, color: "#d8fbff", fillColor: "#00c9dc", fillOpacity: 0.9, weight: 2 });
    marker.bindPopup(mapPopup(event, source));
    const itemKey = `event:${event.id}`;
    marker.on("click", () => mapSelection(event, source, "event"));
    marker.addTo(mapState.eventsLayer);
    mapState.eventMarkers.set(String(event.id), marker);
    itemMarkers.set(itemKey, marker);
    eventMarkers += 1;
  }
  let providerMarkers = 0;
  for (const [providerId, result] of mapState.providerData) {
    let group = mapState.providerLayers.get(providerId);
    if (!group) { group = L.layerGroup().addTo(mapState.map); mapState.providerLayers.set(providerId, group); }
    group.clearLayers();
    const source = mapState.sources.get(providerId)?.name || result.provider || providerId;
    let providerPlotted = 0;
    for (const record of result.records || []) {
      if (!mapRecordMatches(record)) continue;
      const point = mapCoordinates(record), geometry = record.geometry;
      const popup = mapPopup(record, source);
      try {
        let accepted = false, renderedLayer = null;
        if (point) {
          const marker = L.circleMarker(point, { radius: 6, color: "#fff1df", fillColor: "#ff704d", fillOpacity: 0.85, weight: 1.5 });
          marker.bindPopup(popup).on("click", () => mapSelection(record, source, "provider", providerId));
          marker.addTo(group); accepted = true; renderedLayer = marker;
        } else if (geometry && typeof L.geoJSON === "function") {
          const geo = L.geoJSON(geometry, { style: { color: "#ff704d", weight: 2, fillColor: "#ff704d", fillOpacity: 0.22 }, pointToLayer: (_feature, latlng) => L.circleMarker(latlng, { radius: 6, color: "#ff704d", fillColor: "#ff704d", fillOpacity: 0.85 }), onEachFeature: (_feature, featureLayer) => featureLayer.bindPopup(popup).on("click", () => mapSelection(record, source, "provider", providerId)) });
          if (geo.getLayers().length) { geo.addTo(group); accepted = true; renderedLayer = geo; }
        }
        if (accepted) {
          providerMarkers += 1;
          providerPlotted += 1;
          itemMarkers.set(`provider:${providerId}:${record.id || "unknown"}`, renderedLayer);
        }
      } catch (_error) { /* A rejected geometry is not counted as a map item. */ }
    }
    mapState.plottedCounts.set(providerId, providerPlotted);
  }
  const list = document.getElementById("map-event-list");
  if (!eventRows.length) list.innerHTML = '<p class="empty-state">لا توجد أحداث منشورة تطابق النطاق والفترة والبحث.</p>';
  else list.innerHTML = eventRows.slice(0, 80).map((event) => `<button class="map-event-button" type="button" data-map-event="${mapEsc(event.id)}"><b>${mapEsc(event.title)}</b><small>${mapEsc(event.source_name || "المصدر غير مسمى")} · ${mapEsc(event.created_at || "الوقت غير متوفر")}</small></button>`).join("");
  list.querySelectorAll("[data-map-event]").forEach((button) => button.addEventListener("click", () => {
    const event = mapState.events.find((row) => String(row.id) === button.dataset.mapEvent), point = mapCoordinates(event);
    if (!event || !point) return;
    const source = mapEventSourceName(event);
    mapSelection(event, source, "event");
    mapState.map.setView(point, Math.max(6, mapState.map.getZoom()));
    mapState.eventMarkers.get(String(event.id))?.openPopup?.();
  }));
  document.getElementById("map-visible-count").textContent = String(eventMarkers + providerMarkers);
  document.getElementById("map-visible-count-top").textContent = String(eventMarkers + providerMarkers);
  document.getElementById("map-count-detail").textContent = `${eventMarkers} علامة أحداث من ${validGeographicEvents.length} حدثاً منشوراً ذا إحداثيات صالحة في الاستجابة · ${providerMarkers} عنصراً أضافته Leaflet من نتائج الموصلات الحالية في الجلسة`;
  document.getElementById("map-built-at").textContent = mapState.builtAt ? `بُني ${new Date(mapState.builtAt).toLocaleTimeString("ar", { timeZone: "UTC" })} UTC` : "—";
  document.getElementById("map-update-label").textContent = mapState.builtAt ? `آخر تحميل للكتالوج والسجل: ${new Date(mapState.builtAt).toLocaleTimeString("ar")}` : "لم يُطلب تحديث مصدر بعد";
  const supported = mapState.layers.filter((layer) => layer.adapter_available).length;
  document.getElementById("map-adapter-count").textContent = String(supported);
  const freshResults = [...mapState.providerData.keys()].filter((providerId) => {
    const source = mapState.sources.get(providerId), result = mapState.providerData.get(providerId);
    return mapProviderIsFresh(source) && result?.state === "online" && !mapState.requestErrors.has(providerId);
  }).length;
  document.getElementById("map-fresh-count").textContent = String(freshResults);
  if (mapState.selectedItemKey) {
    const selected = mapState.selection;
    if (selected && itemMarkers.has(mapState.selectedItemKey)) mapSelection(selected.record, selected.providerName, selected.type, selected.providerId);
    else if (mapState.selectedItemKey.startsWith("event:")) {
    const id = mapState.selectedItemKey.slice("event:".length);
    const event = mapState.events.find((row) => String(row.id) === id);
    if (event) mapSelection(event, mapEventSourceName(event), "event");
    else { mapState.selectedItemKey = null; mapState.selection = null; }
    } else if (mapState.selectedItemKey.startsWith("provider:")) {
      setMapFeedback("الرابط يحدد نتيجة موصل، لكن لم تُطلب بيانات المصدر في هذه الجلسة. حدّد الطبقة واطلب تحديثها لاستعادة تفاصيل العنصر.");
    }
  }
  updateMapShareUrl();
}
async function loadMapCatalogs() {
  const results = await Promise.allSettled([mapApi("/api/v1/layers"), mapApi("/api/v1/events"), mapApi("/api/v1/sources"), mapApi("/api/v1/regions")]);
  const [layers, events, sources, regions] = results;
  if (layers.status !== "fulfilled" || events.status !== "fulfilled") throw new Error("تعذر تحميل عقد الطبقات أو سجل الأحداث من API.");
  mapState.layers = layers.value.layers || [];
  mapState.events = events.value.events || [];
  mapState.sources = new Map((sources.status === "fulfilled" ? sources.value.sources : []).map((source) => [source.id, source]));
  mapState.regions = regions.status === "fulfilled" ? regions.value.regions || [] : [];
  mapState.builtAt = new Date().toISOString();
  renderMapFilters();
  renderMapLayers();
  renderMapData();
  const state = document.getElementById("map-system-state");
  state.textContent = `API متصل · ${mapState.events.length} حدث منشور في الاستجابة · ${mapState.layers.length} طبقة معرّفة`;
}
async function requestMapProvider(providerId) {
  if (!providerId || mapState.loadingProviders.has(providerId)) return;
  mapState.loadingProviders.add(providerId);
  mapState.requestErrors.delete(providerId);
  renderMapLayers();
  setMapFeedback(`جارٍ طلب ${mapState.sources.get(providerId)?.name || providerId}…`);
  try {
    const result = await mapApi(`/api/v1/providers/${encodeURIComponent(providerId)}/snapshot`);
    const validResponse = result.state === "online" || result.state === "connected_empty";
    if (validResponse) mapState.providerData.set(providerId, result);
    const previous = mapState.sources.get(providerId) || {};
    const geographicCount = mapProviderGeographicCount(result);
    mapState.requestErrors.delete(providerId);
    mapState.sources.set(providerId, { ...previous, state: result.state, health: result.state, is_live: result.is_live === true, last_checked_at: result.last_checked_at, last_success_at: result.fetched_at || previous.last_success_at, record_count: result.count, received_count: result.received_count, valid_count: result.valid_count, geographic_record_count: geographicCount, message: result.detail });
    renderMapData(); renderMapLayers();
    setMapFeedback(`${previous.name || providerId}: ${result.state} · ${result.received_count ?? result.count} مستلم · ${result.valid_count ?? result.count} صالح · ${geographicCount ?? "—"} جغرافي · ${result.latency_ms ?? "—"} ms${!validResponse && mapState.providerData.has(providerId) ? " · بقيت آخر نتيجة ناجحة ظاهرة دون وصفها بأنها حديثة" : ""}${result.detail ? ` · ${result.detail}` : ""}`, !validResponse);
  } catch (error) {
    const message = error.name === "AbortError" ? "انتهت مهلة طلب المصدر." : `فشل طلب المصدر عبر API: ${error.message}`;
    mapState.requestErrors.set(providerId, message);
    renderMapLayers();
    setMapFeedback(message, true);
  } finally {
    mapState.loadingProviders.delete(providerId);
    renderMapLayers();
  }
}
async function toggleMapLayer(key, enabled) {
  const layer = mapState.layers.find((item) => item.key === key);
  if (!layer || !layer.adapter_available || layer.connection_state === "disabled_by_admin") return;
  if (enabled) {
    mapState.selectedLayerKeys.add(key);
    updateMapShareUrl();
    await requestMapProvider(layer.provider_id);
  } else {
    mapState.selectedLayerKeys.delete(key);
    const sameProviderSelected = mapState.layers.some((item) => item.provider_id === layer.provider_id && mapState.selectedLayerKeys.has(item.key));
    if (!sameProviderSelected) { mapState.providerData.delete(layer.provider_id); mapState.providerLayers.get(layer.provider_id)?.clearLayers(); mapState.plottedCounts.delete(layer.provider_id); }
    renderMapLayers(); renderMapData();
  }
}
async function refreshMap() {
  setMapFeedback("جارٍ تحديث سجل المنصة وكتالوجاتها…");
  try {
    await loadMapCatalogs();
    const providers = selectedMapProviderIds();
    for (const provider of providers) await requestMapProvider(provider);
    setMapFeedback(`اكتمل تحديث ما أمكن طلبه · ${mapState.events.length} حدث في استجابة API. راجع حالة كل موصل أعلاه.`);
  } catch (error) { setMapFeedback(error.message, true); }
}
function scheduleSelectedMapRefresh() {
  let lastRefresh = Date.now();
  const refreshSelected = async () => {
    if (document.visibilityState === "hidden" || Date.now() - lastRefresh < MAP_PROVIDER_REFRESH_MS) return;
    const providers = selectedMapProviderIds();
    if (!providers.length) return;
    lastRefresh = Date.now();
    for (const providerId of providers) await requestMapProvider(providerId);
  };
  window.setInterval(refreshSelected, MAP_PROVIDER_REFRESH_MS);
  document.addEventListener("visibilitychange", refreshSelected);
}
function setMapFeedback(message, error = false) {
  const node = document.getElementById("map-feedback");
  node.textContent = message;
  node.classList.toggle("error-state", error);
}
async function shareMap() {
  updateMapShareUrl();
  try {
    await navigator.clipboard.writeText(window.location.href);
    setMapFeedback("نُسخ رابط العرض مع النطاق والفترة والطبقات ومركز الخريطة.");
  } catch (_error) { setMapFeedback("تعذر الوصول إلى الحافظة؛ انسخ رابط الصفحة من شريط العنوان.", true); }
}
function resetMap() {
  mapState.regionId = "world"; mapState.window = "all"; mapState.query = ""; mapState.category = "all"; mapState.selectedLayerKeys.clear(); mapState.providerData.clear(); mapState.plottedCounts.clear(); mapState.requestErrors.clear(); mapState.selectedItemKey = null; mapState.selection = null;
  document.getElementById("map-region").value = "world"; document.getElementById("map-window").value = "all"; document.getElementById("map-search").value = ""; document.getElementById("map-category").value = "all"; document.getElementById("map-basemap").value = "hybrid";
  setMapBasemap("hybrid");
  for (const group of mapState.providerLayers.values()) group.clearLayers();
  if (mapState.map) mapState.map.setView([17, 18], 2);
  const url = new URL(window.location.href); ["region", "window", "q", "layers", "lat", "lng", "z", "item"].forEach((key) => url.searchParams.delete(key));
  window.history.replaceState({}, "", url);
  renderMapLayers(); renderMapData(); setMapFeedback("أُعيد العرض إلى النطاق العالمي وأزيلت مرشحات الجلسة.");
}
function wireMapControls(share) {
  mapState.regionId = share.regionId;
  mapState.window = share.window;
  mapState.query = share.query;
  mapState.category = share.category;
  mapState.selectedItemKey = share.selectedItemKey;
  mapState.selectedLayerKeys = new Set(share.selectedLayerKeys);
  document.getElementById("map-window").value = mapState.window;
  document.getElementById("map-search").value = mapState.query;
  document.getElementById("map-window").addEventListener("change", (event) => { mapState.window = event.target.value; renderMapData(); updateMapShareUrl(); });
  document.getElementById("map-search").addEventListener("input", (event) => { mapState.query = event.target.value; renderMapLayers(); renderMapData(); updateMapShareUrl(); });
  document.getElementById("map-basemap").value = share.basemap;
  document.getElementById("map-basemap").addEventListener("change", (event) => { setMapBasemap(event.target.value); updateMapShareUrl(); });
  document.getElementById("map-refresh").addEventListener("click", refreshMap);
  document.getElementById("map-share").addEventListener("click", shareMap);
  document.getElementById("map-reset").addEventListener("click", resetMap);
  document.getElementById("map-zoom-in").addEventListener("click", () => mapState.map?.zoomIn());
  document.getElementById("map-zoom-out").addEventListener("click", () => mapState.map?.zoomOut());
  document.getElementById("map-world").addEventListener("click", () => { mapState.regionId = "world"; mapState.map?.setView([17, 18], 2); renderMapData(); });
  document.getElementById("map-locate").addEventListener("click", () => {
    if (!navigator.geolocation) { setMapFeedback("المتصفح لا يتيح تحديد الموقع.", true); return; }
    setMapFeedback("بانتظار إذن المتصفح وقراءة موقع الجهاز…");
    navigator.geolocation.getCurrentPosition((position) => {
      const point = [position.coords.latitude, position.coords.longitude];
      if (!mapState.userLocationMarker) mapState.userLocationMarker = L.circleMarker(point, { radius: 8, color: "#ffffff", fillColor: "#33d6ad", fillOpacity: 1, weight: 3 });
      mapState.userLocationMarker.setLatLng(point).addTo(mapState.map);
      mapState.map.setView(point, Math.max(7, mapState.map.getZoom()));
      setMapFeedback("عُرض موقع الجهاز بعد موافقة المتصفح؛ لم يُرسل إلى API.");
    }, (error) => setMapFeedback(error.code === 1 ? "لم يُمنح إذن الموقع." : "تعذر تحديد موقع الجهاز.", true), { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 });
  });
}
document.addEventListener("DOMContentLoaded", async () => {
  const share = mapReadShare(window.location.href);
  wireMapControls(share);
  const ready = initializeInteractiveMap(share);
  try {
    await loadMapCatalogs();
    const sharedProviders = restoreSharedMapLayers();
    if (sharedProviders.length) {
      setMapFeedback(`استُعيد رابط العرض؛ جارٍ طلب ${sharedProviders.length} موصلًا للطبقات المحددة فقط.`);
      await Promise.allSettled(sharedProviders.map((providerId) => requestMapProvider(providerId)));
      renderMapLayers();
      renderMapData();
    }
    scheduleSelectedMapRefresh();
    if (ready && share.regionId !== "world") {
      const region = mapState.regions.find((item) => item.id === share.regionId);
      if (region) mapState.map.fitBounds([[region.south, region.west], [region.north, region.east]], { padding: [24, 24] });
    }
  } catch (error) {
    document.getElementById("map-system-state").textContent = `تعذر تحميل API: ${error.message}`;
    setMapFeedback("تعذر تحميل الطبقات أو الأحداث من واجهة المنصة. لم تُعرض بيانات بديلة.", true);
  }
});
