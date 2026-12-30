"use strict";

const state = { maps: {}, basemaps: {}, overlays: {}, activeMap: "unified", layers: [], category: "all", providers: {}, providerData: {}, layerEnabled: {} };
const LABELS = {
  events: "أحداث", aviation: "طيران", maritime: "ملاحة", seismic: "زلازل",
  cams: "كاميرات", satellite: "أقمار", threats: "تهديدات", markets: "أسواق"
};
const LAYER_PROVIDERS = { usgs_earthquakes: "usgs", civil_adsb: "adsb_lol", wildfires_thermal: "nasa_eonet_wildfires" };

function safeText(value) { return String(value == null ? "" : value); }
function escapeHtml(value) {
  return safeText(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
async function api(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeout || 12000);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal, credentials: "same-origin", headers: { "Accept": "application/json", ...(options.headers || {}) } });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}

function basemapDefinitions() {
  const date = new Date().toISOString().slice(0, 10);
  const osm = () => L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap contributors</a>"
  });
  const satellite = () => L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 18, attribution: "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
  });
  return {
    osm: { make: osm, credit: "© OpenStreetMap contributors" },
    street: { make: () => L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", { maxZoom: 20, attribution: "© OpenStreetMap © CARTO" }), credit: "© OpenStreetMap · © CARTO" },
    dark: { make: () => L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", { maxZoom: 20, attribution: "© OpenStreetMap © CARTO" }), credit: "© OpenStreetMap · © CARTO" },
    satellite: { make: satellite, credit: "Tiles © Esri and imagery contributors" },
    hybrid: { make: () => { const base = satellite(); const labels = L.tileLayer("https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, opacity: 0.95, attribution: "Labels © Esri" }); return L.layerGroup([base, labels]); }, credit: "Esri World Imagery · Esri boundaries and place labels" },
    terrain: { make: () => L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, attribution: "Map data © OpenStreetMap contributors · SRTM | Map style © OpenTopoMap" }), credit: "OpenTopoMap · OpenStreetMap" },
    imagery: { make: () => L.tileLayer(`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_SNPP_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`, { maxZoom: 9, attribution: "NASA GIBS / VIIRS SNPP" }), credit: `NASA GIBS VIIRS · ${date}` }
  };
}

function watchBasemapTiles(layer, mapId, key) {
  const watch = (tileLayer) => {
    let failures = 0;
    let handled = false;
    tileLayer.on("tileerror", () => {
      if (handled || state.basemaps[mapId]?.layer !== layer) return;
      failures += 1;
      if (failures < 4) return;
      handled = true;
      const status = document.getElementById("map-library-state");
      status.classList.add("error-state");
      if (key === "hybrid") {
        status.textContent = "تعذر تحميل طبقة التسميات في Hybrid؛ تم التحويل إلى Satellite · Esri.";
        setBasemap(mapId, "satellite", { automatic: true });
      } else if (key === "satellite") {
        status.textContent = "تعذر تحميل بلاطات Esri أيضًا. اختر مزودًا آخر؛ لم يتم تكرار التحويل تلقائيًا.";
      } else {
        status.textContent = `تعذر تحميل خلفية ${key}؛ تم التحويل تلقائيًا إلى Hybrid · Esri + labels.`;
        setBasemap(mapId, "hybrid", { automatic: true });
      }
    });
  };
  if (typeof layer.eachLayer === "function") layer.eachLayer(watch);
  else watch(layer);
}

function initializeMaps() {
  const status = document.getElementById("map-library-state");
  if (!window.L) {
    status.textContent = "تعذّر تحميل Leaflet من CDN؛ الخريطة غير متاحة دون اتصال";
    status.classList.add("error-state");
    document.querySelectorAll(".map-canvas").forEach((node) => { node.innerHTML = '<div class="map-error">مكتبة الخريطة لم تُحمّل. تحقق من اتصال المتصفح بمصدر Leaflet ثم أعد فتح الصفحة.</div>'; });
    return;
  }
  const definitions = basemapDefinitions();
  const views = ["unified", "events", "airspace", "maritime", "earth"];
  for (const id of views) {
    const map = L.map(`map-${id}`, { zoomControl: true, preferCanvas: true }).setView([15.5, 47.5], id === "unified" ? 4 : 5);
    const initial = definitions.hybrid.make();
    initial.addTo(map);
    state.maps[id] = map;
    state.basemaps[id] = { key: "hybrid", layer: initial, definitions };
    watchBasemapTiles(initial, id, "hybrid");
    state.overlays[id] = L.layerGroup().addTo(map);
  }
  status.textContent = "خريطة العالم جاهزة · Hybrid Esri + labels";
  document.getElementById("basemap-select").addEventListener("change", (event) => setBasemap(state.activeMap, event.target.value));
  document.getElementById("clear-provider-data").addEventListener("click", clearProviderOverlays);
  document.querySelectorAll(".map-tab").forEach((button) => button.addEventListener("click", () => activateMap(button.dataset.map)));
  activateMap("unified");
}

function setBasemap(mapId, key, options = {}) {
  const map = state.maps[mapId];
  const current = state.basemaps[mapId];
  if (!map || !current || !current.definitions[key]) return;
  map.removeLayer(current.layer);
  const layer = current.definitions[key].make();
  layer.addTo(map);
  state.basemaps[mapId] = { ...current, key, layer };
  document.getElementById("map-credit").textContent = current.definitions[key].credit;
  watchBasemapTiles(layer, mapId, key);
  const status = document.getElementById("map-library-state");
  if (!options.automatic) {
    status.textContent = `الخلفية النشطة: ${key === "hybrid" ? "Hybrid · Esri + labels" : key}`;
    status.classList.remove("error-state");
  }
  requestAnimationFrame(() => map.invalidateSize({ pan: false }));
}

function activateMap(mapId) {
  state.activeMap = mapId;
  document.querySelectorAll(".map-tab").forEach((button) => {
    const active = button.dataset.map === mapId;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".map-canvas").forEach((element) => {
    const active = element.id === `map-${mapId}`;
    element.hidden = !active;
    element.classList.toggle("active", active);
  });
  const basemap = state.basemaps[mapId];
  if (basemap) {
    document.getElementById("basemap-select").value = basemap.key;
    document.getElementById("map-credit").textContent = basemap.definitions[basemap.key].credit;
    requestAnimationFrame(() => state.maps[mapId].invalidateSize({ pan: false }));
  }
}

function renderLayers() {
  const query = document.getElementById("layer-search").value.trim().toLocaleLowerCase("ar");
  const visible = state.layers.filter((layer) => {
    const categoryMatch = state.category === "all" || layer.category === state.category;
    const haystack = `${layer.key} ${layer.provider_id || ""} ${layer.provider || ""} ${LABELS[layer.category] || layer.category}`.toLocaleLowerCase("ar");
    return categoryMatch && haystack.includes(query);
  });
  document.getElementById("visible-layer-count").textContent = String(visible.length);
  const list = document.getElementById("layer-list");
  if (!visible.length) { list.innerHTML = '<div class="empty-state">لا توجد طبقات مطابقة.</div>'; return; }
  list.innerHTML = visible.map((layer) => {
    const available = Boolean(layer.adapter_available);
    const checked = state.layerEnabled[layer.key] ?? Boolean(layer.enabled);
    const stateText = layer.connection_state === "disabled_by_admin" ? "معطلة إداريًا" : available ? (checked ? "مفعلة" : "متاحة عند الطلب") : "غير موصولة";
    const providerLabel = layer.provider || layer.provider_id || "مصدر مرجعي غير محدد";
    return `<label class="layer-row" title="${available ? "البيانات تُطلب من المصدر عند التفعيل" : stateText}"><input type="checkbox" data-layer="${escapeHtml(layer.key)}" ${available ? "" : "disabled"} ${checked ? "checked" : ""} aria-label="${escapeHtml(layer.key)} ${available ? "تفعيل الطبقة" : stateText}"><span><b>${escapeHtml(layer.key.replaceAll("_", " "))}</b><small>${escapeHtml(providerLabel)} · ${escapeHtml(LABELS[layer.category] || layer.category)}</small></span><span class="layer-state">${stateText}</span></label>`;
  }).join("");
  list.querySelectorAll("input[data-layer]").forEach((input) => input.addEventListener("change", () => toggleLayer(input.dataset.layer, input.checked)));
}

function renderCategories() {
  const categories = [...new Set(state.layers.map((layer) => layer.category))];
  const host = document.getElementById("layer-categories");
  host.innerHTML = `<button class="category-filter active" data-category="all">الكل</button>` + categories.map((category) => `<button class="category-filter" data-category="${escapeHtml(category)}">${escapeHtml(LABELS[category] || category)}</button>`).join("");
  host.querySelectorAll("button").forEach((button) => button.addEventListener("click", () => {
    state.category = button.dataset.category;
    host.querySelectorAll("button").forEach((item) => item.classList.toggle("active", item === button));
    renderLayers();
  }));
}

async function loadCatalogs() {
  const [layerResult, sourceResult, healthResult, eventResult, newsResult, timelineResult] = await Promise.allSettled([
    api("/api/v1/layers"), api("/api/v1/sources"), api("/api/v1/healthz"), api("/api/v1/events"), api("/api/v1/news"), api("/api/v1/timeline")
  ]);
  if (layerResult.status === "fulfilled") {
    state.layers = layerResult.value.layers || [];
    state.layerEnabled = Object.fromEntries(state.layers.map((layer) => [layer.key, Boolean(layer.enabled && layer.adapter_available)]));
    renderCategories(); renderLayers();
    document.getElementById("layer-count").textContent = String(layerResult.value.count || 0);
    const enabledProviders = [...new Set(state.layers.filter((layer) => layer.enabled && layer.adapter_available && layer.provider_id).map((layer) => layer.provider_id))];
    for (const provider of enabledProviders) {
      const button = document.querySelector(`.provider-refresh[data-provider="${provider}"]`);
      await loadProvider(provider, button);
    }
  } else { document.getElementById("layer-list").innerHTML = '<div class="empty-state">تعذّر تحميل كتالوج الطبقات من API.</div>'; }
  if (sourceResult.status === "fulfilled") renderSources(sourceResult.value.sources || []);
  else document.getElementById("source-grid").innerHTML = '<div class="empty-state">تعذّر تحميل حالة المصادر.</div>';
  if (healthResult.status === "fulfilled") {
    const node = document.getElementById("system-state");
    const database = healthResult.value.database;
    const schema = healthResult.value.schema;
    const ready = healthResult.value.ok === true && database === "connected" && schema === "ready";
    node.textContent = ready
      ? "الخدمة تعمل · قاعدة البيانات متصلة · المخطط جاهز"
      : `الخدمة متاحة جزئيًا · قاعدة البيانات ${database === "connected" ? "متصلة" : "غير متاحة"} · المخطط ${schema === "ready" ? "جاهز" : "غير مكتمل"}`;
    node.previousElementSibling.style.background = ready ? "var(--green)" : "var(--amber)";
  } else {
    const node = document.getElementById("system-state");
    node.textContent = healthResult.reason?.message === "HTTP 503"
      ? "قاعدة البيانات أو مخططها غير جاهز؛ راجع حالة الخدمة."
      : "تعذّر الوصول إلى فحص صحة قاعدة البيانات.";
    node.previousElementSibling.style.background = "var(--red)";
  }
  if (eventResult.status === "fulfilled") renderEvents(eventResult.value.events || []);
  if (newsResult.status === "fulfilled") renderNews(newsResult.value.news || []);
  if (timelineResult.status === "fulfilled") renderTimeline(timelineResult.value.timeline || []);
}

function renderSources(sources) {
  document.getElementById("source-count").textContent = String(sources.length);
  sources.forEach((source) => { state.providers[source.id] = source; });
  const host = document.getElementById("source-grid");
  host.innerHTML = sources.map((source) => {
    const age = Number.isFinite(source.age_seconds) ? ` · عمر الحالة ${formatAge(source.age_seconds)}` : "";
    const lastChecked = source.last_checked_at ? ` · آخر فحص ${new Date(source.last_checked_at).toLocaleString("ar")}${age}` : "";
    const lastSuccess = source.last_success_at ? ` · آخر نجاح ${new Date(source.last_success_at).toLocaleString("ar")}` : "";
    const lastFailure = source.last_failure_at ? ` · آخر فشل ${new Date(source.last_failure_at).toLocaleString("ar")}` : "";
    const count = source.record_count == null ? "" : ` · سجلات آخر طلب ${escapeHtml(source.record_count)}`;
    return `<article class="source-card" id="source-${escapeHtml(source.id)}"><b>${escapeHtml(source.name)}</b><small>${escapeHtml(source.domain)} · ${escapeHtml(source.access)}</small><span class="source-state" data-provider-state data-state="${escapeHtml(source.state)}">${escapeHtml(stateLabel(source.state))}</span><small data-provider-detail>${escapeHtml(source.message)}${lastChecked}${lastSuccess}${lastFailure}${count}</small>${source.adapter_available && source.enabled ? `<button class="secondary-button provider-refresh" type="button" data-provider="${escapeHtml(source.id)}">طلب لقطة الآن</button>` : ""}</article>`;
  }).join("");
  host.querySelectorAll(".provider-refresh").forEach((button) => button.addEventListener("click", () => loadProvider(button.dataset.provider, button)));
}
function formatAge(seconds) {
  if (seconds < 60) return `منذ ${seconds} ث`;
  if (seconds < 3600) return `منذ ${Math.floor(seconds / 60)} د`;
  if (seconds < 86400) return `منذ ${Math.floor(seconds / 3600)} س`;
  return `منذ ${Math.floor(seconds / 86400)} يوم`;
}

function providerMapIds(provider) {
  if (provider === "adsb_lol" || provider === "iss") return ["unified", "airspace"];
  if (provider === "usgs" || provider === "nasa_eonet" || provider === "nasa_eonet_wildfires") return ["unified", "events", "earth"];
  return ["unified"];
}
function clearProviderOverlays() {
  Object.values(state.overlays).forEach((group) => group.clearLayers());
  Object.keys(state.layerEnabled).forEach((key) => { state.layerEnabled[key] = false; });
  renderLayers();
  document.getElementById("provider-results").textContent = "أزيلت علامات المصادر من الخرائط. لم تُمس أي بيانات في قاعدة المنصة.";
}
function renderProviderLayers() {
  Object.values(state.overlays).forEach((group) => group.clearLayers());
  for (const [layerKey, enabled] of Object.entries(state.layerEnabled)) {
    if (!enabled) continue;
    const provider = LAYER_PROVIDERS[layerKey];
    const result = state.providerData[provider];
    if (result) plotProviderResult(provider, result);
  }
}
function formatProviderTimestamp(value) {
  if (value == null || value === "") return "وقت المصدر غير متوفر";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? safeText(value) : date.toLocaleString("ar");
}
function plotProviderResult(provider, result) {
  const ids = providerMapIds(provider);
  for (const record of result.records || []) {
    const point = record.point || ((Number.isFinite(record.latitude) && Number.isFinite(record.longitude)) ? { latitude: record.latitude, longitude: record.longitude } : null);
    if (!point || !Number.isFinite(point.latitude) || !Number.isFinite(point.longitude)) continue;
    const title = record.title || record.callsign || record.name || record.place || provider;
    const detail = record.magnitude != null ? ` · M ${record.magnitude}` : "";
    const providerName = state.providers[provider]?.name || provider;
    const sourceUrl = record.url || record.source_url;
    const safeSourceUrl = typeof sourceUrl === "string" && /^https?:\/\//i.test(sourceUrl) ? sourceUrl : null;
    const sourceTime = formatProviderTimestamp(record.time ?? record.updated ?? record.observed_at ?? record.published_at);
    const sourceLink = safeSourceUrl
      ? `<a href="${escapeHtml(safeSourceUrl)}" target="_blank" rel="noopener noreferrer">فتح سجل المصدر ↗</a>`
      : "رابط المصدر غير متوفر";
    for (const id of ids) {
      if (!state.overlays[id] || typeof L === "undefined") continue;
      L.circleMarker([point.latitude, point.longitude], { radius: 6, color: "#00e5ff", fillColor: "#00e5ff", fillOpacity: 0.72, weight: 1.5 })
        .bindPopup(`<b>${escapeHtml(title)}</b><br>${escapeHtml(providerName)}${escapeHtml(detail)}<br><small>توقيت المصدر: ${escapeHtml(sourceTime)}</small><br>${sourceLink}`)
        .addTo(state.overlays[id]);
    }
  }
}
function stateLabel(value) {
  return ({ online: "اتصال ناجح · بيانات مستلمة", connected_empty: "اتصال ناجح · لا سجلات ضمن الاستجابة", timeout: "انتهت مهلة المصدر", unavailable: "تعذر الاتصال بالمصدر", limited: "حد طلبات المصدر", invalid_response: "استجابة غير متوافقة", error: "خطأ HTTP من المصدر", invalid_request: "طلب غير صالح", not_configured: "يتطلب إعدادًا", not_connected: "لم يُطلب منذ بدء الخدمة" })[value] || "حالة مصدر غير معروفة";
}
async function loadProvider(provider, button) {
  const card = document.getElementById(`source-${provider}`);
  const stateNode = card && card.querySelector("[data-provider-state]");
  const detailNode = card && card.querySelector("[data-provider-detail]");
  const output = document.getElementById("provider-results");
  if (button) { button.disabled = true; button.textContent = "جارٍ الاتصال…"; }
    if (stateNode) { stateNode.textContent = "طلب جارٍ"; stateNode.removeAttribute("data-state"); }
  try {
    const result = await api(`/api/v1/providers/${encodeURIComponent(provider)}/snapshot`, { timeout: 14000 });
    if (stateNode) { stateNode.textContent = stateLabel(result.state); stateNode.dataset.state = result.state; }
    if (detailNode) detailNode.textContent = `${result.count} سجل · آخر فحص ${result.last_checked_at ? new Date(result.last_checked_at).toLocaleString("ar") : "الآن"}${result.fetched_at ? ` · آخر نجاح ${new Date(result.fetched_at).toLocaleString("ar")}` : ""}${result.cached ? " · مخبأ 45 ثانية" : ""}${result.detail ? ` · ${result.detail}` : ""}`;
    state.providerData[provider] = result;
    const linkedLayer = Object.entries(LAYER_PROVIDERS).find(([, value]) => value === provider)?.[0];
    if (linkedLayer) state.layerEnabled[linkedLayer] = result.state === "online" && result.records.some((row) => row.point || (Number.isFinite(row.latitude) && Number.isFinite(row.longitude)));
    renderLayers();
    renderProviderLayers();
    const rows = (result.records || []).slice(0, 12).map((row) => {
      const title = row.title || row.callsign || row.name || row.place || row.icao24 || "سجل مصدر";
      const link = row.url || row.source_url;
      const extra = row.current ? ` · ${JSON.stringify(row.current)}` : row.magnitude != null ? ` · M ${row.magnitude}` : "";
      return `<article class="news-row"><div><b>${escapeHtml(title)}</b><small>${escapeHtml(row.published_at || row.time || row.updated || row.observed_at || "بيانات المصدر؛ زمن النشر غير متوفر")}${escapeHtml(extra)}</small></div>${link ? `<a href="${escapeHtml(link)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : ""}</article>`;
    }).join("");
    output.innerHTML = `<div class="section-heading compact"><b>${escapeHtml(result.provider)} · ${escapeHtml(stateLabel(result.state))}</b><span>${result.count} سجل</span></div>${result.records?.length ? rows : `<p class="empty-state">${result.state === "connected_empty" ? "استجابة المصدر صحيحة لكنها بلا سجلات في نطاق الاستعلام." : escapeHtml(result.detail || "لا توجد بيانات لعرضها.")}</p>`}`;
  } catch (error) {
    delete state.providerData[provider];
    const linkedLayer = Object.entries(LAYER_PROVIDERS).find(([, value]) => value === provider)?.[0];
    if (linkedLayer) state.layerEnabled[linkedLayer] = false;
    renderProviderLayers();
    renderLayers();
    if (stateNode) { stateNode.textContent = "فشل طلب اللقطة"; stateNode.dataset.state = "unavailable"; }
    if (detailNode) detailNode.textContent = error.name === "AbortError" ? "انتهت مهلة طلب الواجهة." : "تعذر الاتصال بخادم المنصة.";
    output.textContent = "تعذر استكمال طلب المصدر عبر API.";
  } finally {
    if (button) { button.disabled = false; button.textContent = "طلب لقطة الآن"; }
  }
}
async function toggleLayer(layerKey, enabled) {
  const provider = LAYER_PROVIDERS[layerKey];
  if (!provider) return;
  if (!enabled) {
    state.layerEnabled[layerKey] = false;
    renderProviderLayers(); renderLayers();
    return;
  }
  state.layerEnabled[layerKey] = true;
  renderLayers();
  const cached = state.providerData[provider];
  if (cached && cached.state === "online" && Date.now() - Date.parse(cached.fetched_at) < 45000) {
    renderProviderLayers();
    return;
  }
  const button = document.querySelector(`.provider-refresh[data-provider="${provider}"]`);
  await loadProvider(provider, button);
}
function renderEvents(events) {
  document.getElementById("event-count").textContent = String(events.length);
  const host = document.getElementById("event-list");
  if (!events.length) { host.textContent = "لا توجد أحداث منشورة في قاعدة المنصة المستقلة."; return; }
  host.innerHTML = events.map((item) => `<article class="news-row"><div><b>${escapeHtml(item.title)}</b><small>${escapeHtml(item.summary)}</small></div>${item.source_url ? `<a href="${escapeHtml(item.source_url)}" rel="noopener noreferrer" target="_blank">المصدر ↗</a>` : ""}</article>`).join("");
}
function renderNews(items) {
  document.getElementById("news-count").textContent = String(items.length);
  const host = document.getElementById("news-list");
  if (!items.length) { host.textContent = "لم تُضف بعد مصادر إلى خط التحرير. ستظهر المواد هنا بعد الاستلام والمراجعة والنشر."; return; }
  host.innerHTML = items.map((item) => `<article class="news-row"><div><b>${escapeHtml(item.title)}</b><small>${escapeHtml(item.source_name)} · ${escapeHtml(item.category)}</small></div><a href="${escapeHtml(item.source_url)}" rel="noopener noreferrer" target="_blank">فتح المصدر ↗</a></article>`).join("");
}
function renderTimeline(items) {
  const host = document.getElementById("timeline-list");
  if (!items.length) { host.textContent = "لا توجد سجلات منشورة في الخط الزمني."; return; }
  host.innerHTML = items.map((item) => `<article class="news-row"><div><b>${escapeHtml(item.title)}</b><small>${item.kind === "event" ? "حدث منشور" : "خبر منشور"} · ${escapeHtml(item.occurred_at)}${item.latitude == null ? " · دون إحداثيات" : ` · ${escapeHtml(item.latitude)}, ${escapeHtml(item.longitude)}`}</small></div>${item.source_url ? `<a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : ""}</article>`).join("");
}
function updateClock() { document.getElementById("utc-clock").textContent = `${new Date().toISOString().slice(11, 19)} UTC`; }
document.addEventListener("DOMContentLoaded", () => {
  initializeMaps();
  document.getElementById("layer-search").addEventListener("input", renderLayers);
  updateClock(); setInterval(updateClock, 1000);
  loadCatalogs().catch(() => { document.getElementById("system-state").textContent = "تعذّر تحميل بيانات API"; });
});
