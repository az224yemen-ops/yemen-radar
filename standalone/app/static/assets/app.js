"use strict";

const state = { maps: {}, basemaps: {}, overlays: {}, eventOverlays: {}, activeMap: "unified", layers: [], category: "all", providers: {}, providerData: {}, providerMetrics: {}, layerEnabled: {}, events: [], regions: [], regionFilter: null, analytics: null, eventFilters: { query: "", location: "all", period: "all", sort: "newest" }, eventPreview: null, snapshot: null };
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
    maxZoom: 19, crossOrigin: "anonymous", attribution: "© <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap contributors</a>"
  });
  const satellite = () => L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 18, crossOrigin: "anonymous", attribution: "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
  });
  return {
    osm: { make: osm, credit: "© OpenStreetMap contributors" },
    street: { make: () => L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", { maxZoom: 20, crossOrigin: "anonymous", attribution: "© OpenStreetMap © CARTO" }), credit: "© OpenStreetMap · © CARTO" },
    dark: { make: () => L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", { maxZoom: 20, crossOrigin: "anonymous", attribution: "© OpenStreetMap © CARTO" }), credit: "© OpenStreetMap · © CARTO" },
    satellite: { make: satellite, credit: "Tiles © Esri and imagery contributors" },
    hybrid: { make: () => { const base = satellite(); const labels = L.tileLayer("https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, opacity: 0.95, crossOrigin: "anonymous", attribution: "Labels © Esri" }); return L.layerGroup([base, labels]); }, credit: "Esri World Imagery · Esri boundaries and place labels" },
    terrain: { make: () => L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 17, crossOrigin: "anonymous", attribution: "Map data © OpenStreetMap contributors · SRTM | Map style © OpenTopoMap" }), credit: "OpenTopoMap · OpenStreetMap" },
    imagery: { make: () => L.tileLayer(`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_SNPP_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`, { maxZoom: 9, crossOrigin: "anonymous", attribution: "NASA GIBS / VIIRS SNPP" }), credit: `NASA GIBS VIIRS · ${date}` }
  };
}

function watchBasemapTiles(layer, mapId, key) {
  const watch = (tileLayer) => {
    let failures = 0;
    let handled = false;
    tileLayer.on("tileload", () => {
      if (mapId !== state.activeMap || state.basemaps[mapId]?.layer !== layer) return;
      const status = document.getElementById("map-library-state");
      status.classList.remove("error-state");
      status.textContent = `وصلت بلاطة حقيقية من ${key === "hybrid" ? "Esri Hybrid" : key} · جارٍ تحميل بقية النطاق`;
    });
    tileLayer.on("tileerror", () => {
      if (handled || state.basemaps[mapId]?.layer !== layer) return;
      failures += 1;
      if (failures < 4) return;
      handled = true;
      const status = mapId === state.activeMap ? document.getElementById("map-library-state") : null;
      status?.classList.add("error-state");
      if (key === "hybrid") {
        if (status) status.textContent = "تعذر تحميل طبقة التسميات في Hybrid؛ تم التحويل إلى Satellite · Esri.";
        setBasemap(mapId, "satellite", { automatic: true });
      } else if (key === "satellite") {
        if (status) status.textContent = "تعذر تحميل بلاطات Esri أيضًا. اختر مزودًا آخر؛ لم يتم تكرار التحويل تلقائيًا.";
      } else {
        if (status) status.textContent = `تعذر تحميل خلفية ${key}؛ تم التحويل تلقائيًا إلى Hybrid · Esri + labels.`;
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
    const map = L.map(`map-${id}`, { zoomControl: true, preferCanvas: true }).setView(id === "unified" ? [17, 18] : [15.5, 47.5], id === "unified" ? 2 : 5);
    const initial = definitions.hybrid.make();
    initial.addTo(map);
    state.maps[id] = map;
    state.basemaps[id] = { key: "hybrid", layer: initial, definitions };
    watchBasemapTiles(initial, id, "hybrid");
    state.overlays[id] = L.layerGroup().addTo(map);
    if (id === "unified" || id === "events") state.eventOverlays[id] = L.layerGroup().addTo(map);
  }
  status.textContent = "الخريطة مهيأة · ننتظر استجابة بلاطات Esri Hybrid";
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
  watchBasemapTiles(layer, mapId, key);
  if (mapId === state.activeMap) {
    const status = document.getElementById("map-library-state");
    status.textContent = `جارٍ طلب بلاطات الخلفية ${key === "hybrid" ? "Hybrid · Esri + labels" : key}…`;
    status.classList.remove("error-state");
    document.getElementById("map-credit").textContent = current.definitions[key].credit;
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
    const adminDisabled = layer.connection_state === "disabled_by_admin";
    const selectable = available && !adminDisabled;
    const lastResult = state.providerData[layer.provider_id];
    const stateText = adminDisabled ? "معطلة إداريًا" : !available ? "غير موصولة" : checked && lastResult?.state === "online" && lastResult?.is_live ? "بيانات حديثة" : checked && lastResult ? "آخر نتيجة غير حية" : checked ? "محدد؛ لم تُعد بيانات" : "متاحة عند الطلب";
    const providerLabel = layer.provider || layer.provider_id || "مصدر مرجعي غير محدد";
    return `<label class="layer-row" title="${selectable ? "البيانات تُطلب من المصدر عند التفعيل" : stateText}"><input type="checkbox" data-layer="${escapeHtml(layer.key)}" ${selectable ? "" : "disabled"} ${checked ? "checked" : ""} aria-label="${escapeHtml(layer.key)} ${selectable ? "تفعيل الطبقة" : stateText}"><span><b>${escapeHtml(layer.key.replaceAll("_", " "))}</b><small>${escapeHtml(providerLabel)} · ${escapeHtml(LABELS[layer.category] || layer.category)}</small></span><span class="layer-state">${stateText}</span></label>`;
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
  const [layerResult, sourceResult, healthResult, eventResult, newsResult, timelineResult, regionResult, analyticsResult] = await Promise.allSettled([
    api("/api/v1/layers"), api("/api/v1/sources"), api("/api/v1/healthz"), api("/api/v1/events"), api("/api/v1/news"), api("/api/v1/timeline"), api("/api/v1/regions"), api("/api/v1/analytics")
  ]);
  if (sourceResult.status === "fulfilled") renderSources(sourceResult.value.sources || []);
  else document.getElementById("source-grid").innerHTML = '<div class="empty-state">تعذّر تحميل حالة المصادر.</div>';
  if (layerResult.status === "fulfilled") {
    state.layers = layerResult.value.layers || [];
    // Catalog defaults are not permission to contact providers on page load.
    // The user selects each layer to start its explicit request.
    state.layerEnabled = Object.fromEntries(state.layers.map((layer) => [layer.key, false]));
    renderCategories(); renderLayers();
    document.getElementById("layer-count").textContent = String(layerResult.value.count || 0);
  } else { document.getElementById("layer-list").innerHTML = '<div class="empty-state">تعذّر تحميل كتالوج الطبقات من API.</div>'; }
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
  if (newsResult.status === "fulfilled") {
    renderNews(newsResult.value.news || []);
    renderUrgentTickers(newsResult.value.news || []);
  } else {
    renderUrgentTickers([]);
    document.getElementById("urgent-ticker-primary").textContent = "تعذر تحميل الأخبار المنشورة من API.";
    document.getElementById("urgent-ticker-secondary").textContent = "تعذر تحميل الأخبار المنشورة من API.";
  }
  if (timelineResult.status === "fulfilled") renderTimeline(timelineResult.value.timeline || []);
  if (regionResult.status === "fulfilled") {
    state.regions = regionResult.value.regions || [];
    renderRegions(state.regions);
  } else document.getElementById("region-grid").innerHTML = '<div class="empty-state">تعذر تحميل نطاقات الرصد من API.</div>';
  if (analyticsResult.status === "fulfilled") {
    state.analytics = analyticsResult.value;
    renderAnalytics(state.analytics);
  } else document.getElementById("analytics-grid").innerHTML = '<div class="empty-state">تعذر تحميل المؤشرات من API.</div>';
}

function renderRegions(regions) {
  const host = document.getElementById("region-grid");
  if (!Array.isArray(regions) || !regions.length) {
    host.innerHTML = '<div class="empty-state">لا توجد نطاقات مشاهدة معرفة.</div>';
    return;
  }
  host.innerHTML = regions.map((region) => {
    const latest = region.latest_event_at ? new Date(region.latest_event_at).toLocaleString("ar") : "لا يوجد حدث منشور في النطاق";
    const active = state.regionFilter === region.id;
    return `<article class="region-card${active ? " active" : ""}" data-region-card="${escapeHtml(region.id)}"><div><b>${escapeHtml(region.name)}</b><small>نافذة مشاهدة تقريبية · ليست حدودًا</small></div><strong>${Number(region.published_event_count) || 0}</strong><small>حدث منشور بإحداثيات داخل النطاق</small><small>أحدث تسجيل: ${escapeHtml(latest)}</small><button class="secondary-button" type="button" data-region-focus="${escapeHtml(region.id)}">اعرض النطاق والخريطة</button></article>`;
  }).join("");
  host.querySelectorAll("[data-region-focus]").forEach((button) => button.addEventListener("click", () => focusRegion(button.dataset.regionFocus)));
}

function focusRegion(regionId) {
  const region = state.regions.find((item) => item.id === regionId);
  const map = state.maps.unified;
  if (!region || !map) {
    const feedback = document.getElementById("region-feedback");
    feedback.textContent = !region ? "النطاق غير موجود في استجابة API." : "الخريطة غير جاهزة؛ تعذر تحريك العرض.";
    feedback.classList.add("error-state");
    return false;
  }
  state.regionFilter = regionId;
  renderRegions(state.regions);
  activateMap("unified");
  const bounds = [[region.south, region.west], [region.north, region.east]];
  if (typeof map.fitBounds === "function") map.fitBounds(bounds, { padding: [24, 24], maxZoom: regionId === "bab-al-mandab" ? 8 : 6 });
  else map.setView([(region.south + region.north) / 2, (region.west + region.east) / 2], 5);
  renderEventRows();
  const shown = state.events.filter((item) => {
    const point = eventCoordinates(item);
    return point && point.latitude >= region.south && point.latitude <= region.north && point.longitude >= region.west && point.longitude <= region.east;
  }).length;
  const feedback = document.getElementById("region-feedback");
  feedback.classList.remove("error-state");
  feedback.textContent = `${region.name}: ${region.published_event_count} حدثًا منشورًا ضمن قاعدة المنصة؛ ${shown} من الأحداث المحملة حاليًا تطابق النطاق. النطاق نافذة مشاهدة وليس حدًا سياسيًا.`;
  document.getElementById("map-room").scrollIntoView({ behavior: "smooth", block: "start" });
  return true;
}

function renderAnalytics(data) {
  const host = document.getElementById("analytics-grid");
  const providers = data.providers || {};
  const cards = [
    ["أحداث منشورة", data.published_events],
    ["أحداث جغرافية صالحة", data.geolocated_published_events],
    ["أخبار منشورة", data.published_news],
    ["مصادر فُحصت بهذه العملية", providers.checked_in_process],
    ["مصادر حديثة أعادت سجلات", providers.fresh_with_records],
  ];
  host.innerHTML = cards.map(([label, value]) => `<article class="analytics-card"><span>${escapeHtml(label)}</span><b>${Number.isFinite(Number(value)) ? escapeHtml(value) : "غير متاح"}</b><small>من بيانات قاعدة المنصة أو نتيجة فحص مسجلة</small></article>`).join("");
  document.getElementById("analytics-updated").textContent = data.generated_at ? `وقت الحساب ${new Date(data.generated_at).toLocaleString("ar")}` : "وقت الحساب غير متوفر";
  document.getElementById("analytics-note").textContent = data.note || "المؤشرات وصفية ولا تتنبأ بالمخاطر.";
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
    const metrics = state.providerMetrics[source.id];
    const responseCount = metrics ? metrics.received : source.received_count;
    const validCount = metrics ? metrics.valid : source.valid_count;
    const geoCount = metrics ? metrics.geographic : source.geographic_record_count;
    const plottedCount = metrics ? metrics.plotted : null;
    return `<article class="source-card" id="source-${escapeHtml(source.id)}"><b>${escapeHtml(source.name)}</b><small>${escapeHtml(source.domain)} · ${escapeHtml(source.access)}</small><span class="source-state" data-provider-state data-state="${escapeHtml(source.state)}">${escapeHtml(stateLabel(source.state))}</span><small data-provider-detail>${escapeHtml(source.message)}${lastChecked}${lastSuccess}${lastFailure}${count}${Number.isFinite(source.latency_ms) ? ` · زمن الطلب ${escapeHtml(source.latency_ms)} ms` : ""}</small><div class="source-metrics" aria-label="مقاييس آخر استجابة من المصدر"><span>مستلمة <b data-source-records>${responseCount == null ? "لم يُطلب" : escapeHtml(responseCount)}</b></span><span>صالحة <b data-source-valid>${validCount == null ? "غير محسوب" : escapeHtml(validCount)}</b></span><span>جغرافية <b data-source-geographic>${geoCount == null ? "غير محسوب" : escapeHtml(geoCount)}</b></span><span>على الخريطة <b data-source-plotted>${plottedCount == null ? "غير محسوب" : escapeHtml(plottedCount)}</b></span></div>${source.adapter_available && source.enabled ? `<button class="secondary-button provider-refresh" type="button" data-provider="${escapeHtml(source.id)}">تحديث المصدر</button>` : ""}</article>`;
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
  const plottedByProvider = {};
  for (const [layerKey, enabled] of Object.entries(state.layerEnabled)) {
    if (!enabled) continue;
    const provider = LAYER_PROVIDERS[layerKey];
    const result = state.providerData[provider];
    if (result) plottedByProvider[provider] = plotProviderResult(provider, result);
  }
  Object.keys(state.providerData).forEach((provider) => updateProviderMetrics(provider, plottedByProvider[provider] || 0));
}
function coordinateForRecord(record) {
  if (!record || typeof record !== "object") return null;
  const point = record.point || ((Number.isFinite(record.latitude) && Number.isFinite(record.longitude)) ? record : null);
  if (!point || !Number.isFinite(point.latitude) || !Number.isFinite(point.longitude)) return null;
  if (point.latitude < -90 || point.latitude > 90 || point.longitude < -180 || point.longitude > 180) return null;
  return point;
}
function recordHasMapGeometry(record) {
  if (coordinateForRecord(record)) return true;
  const geometry = record?.geometry;
  return Boolean(geometry && ["Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"].includes(geometry.type)
    && Array.isArray(geometry.coordinates) && geometry.coordinates.length);
}
function updateProviderMetrics(provider, plottedOverride = null) {
  const result = state.providerData[provider];
  const records = Array.isArray(result?.records) ? result.records : [];
  const geographicValue = Number(result?.geographic_count);
  const geographic = Number.isFinite(geographicValue) ? geographicValue : records.filter(recordHasMapGeometry).length;
  const receivedValue = Number(result?.received_count);
  const validValue = Number(result?.valid_count ?? result?.count);
  const metrics = {
    received: Number.isFinite(receivedValue) ? receivedValue : records.length,
    valid: Number.isFinite(validValue) ? validValue : records.length,
    geographic,
    plotted: plottedOverride == null ? (state.providerMetrics[provider]?.plotted || 0) : plottedOverride,
  };
  state.providerMetrics[provider] = metrics;
  const card = document.getElementById(`source-${provider}`);
  if (!card) return metrics;
  card.querySelector("[data-source-records]").textContent = String(metrics.received);
  const validNode = card.querySelector("[data-source-valid]");
  if (validNode) validNode.textContent = String(metrics.valid);
  card.querySelector("[data-source-geographic]").textContent = String(metrics.geographic);
  card.querySelector("[data-source-plotted]").textContent = String(metrics.plotted);
  return metrics;
}
function formatProviderTimestamp(value) {
  if (value == null || value === "") return "وقت المصدر غير متوفر";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? safeText(value) : date.toLocaleString("ar");
}
function plotProviderResult(provider, result) {
  const ids = providerMapIds(provider);
  let plotted = 0;
  for (const record of result.records || []) {
    const point = coordinateForRecord(record);
    const geometry = record?.geometry;
    if (!point && !geometry) continue;
    const title = record.title || record.callsign || record.name || record.place || provider;
    const detail = record.magnitude != null ? ` · M ${record.magnitude}` : "";
    const providerName = state.providers[provider]?.name || provider;
    const sourceUrl = record.url || record.source_url;
    const safeSourceUrl = typeof sourceUrl === "string" && /^https?:\/\//i.test(sourceUrl) ? sourceUrl : null;
    const sourceTime = formatProviderTimestamp(record.time ?? record.updated ?? record.observed_at ?? record.published_at);
    const sourceLink = safeSourceUrl
      ? `<a href="${escapeHtml(safeSourceUrl)}" target="_blank" rel="noopener noreferrer">فتح سجل المصدر ↗</a>`
      : "رابط المصدر غير متوفر";
    let added = false;
    for (const id of ids) {
      if (!state.overlays[id] || typeof L === "undefined") continue;
      const popup = `<b>${escapeHtml(title)}</b><br>${escapeHtml(providerName)}${escapeHtml(detail)}<br><small>توقيت المصدر: ${escapeHtml(sourceTime)}</small><br>${sourceLink}`;
      try {
        if (point) {
          L.circleMarker([point.latitude, point.longitude], { radius: 6, color: "#00e5ff", fillColor: "#00e5ff", fillOpacity: 0.72, weight: 1.5 })
            .bindPopup(popup).addTo(state.overlays[id]);
        } else if (geometry && typeof L.geoJSON === "function") {
          const geoLayer = L.geoJSON(geometry, {
            style: { color: "#ff6a4d", weight: 2, fillColor: "#ff6a4d", fillOpacity: 0.22 },
            pointToLayer: (_feature, latlng) => L.circleMarker(latlng, { radius: 6, color: "#ff6a4d", fillColor: "#ff6a4d", fillOpacity: 0.8 }),
            onEachFeature: (_feature, layer) => layer.bindPopup(popup),
          });
          if (typeof geoLayer.getLayers === "function" && geoLayer.getLayers().length === 0) continue;
          geoLayer.addTo(state.overlays[id]);
        } else continue;
        added = true;
      } catch (_error) {
        // Count only records Leaflet accepted into a map overlay.
      }
    }
    if (added) plotted += 1;
  }
  return plotted;
}
function stateLabel(value) {
  return ({ online: "اتصال ناجح · بيانات مستلمة", connected_empty: "اتصال ناجح · لا سجلات ضمن الاستجابة", timeout: "انتهت مهلة المصدر", unavailable: "تعذر الاتصال بالمصدر", limited: "حد طلبات المصدر", invalid_response: "استجابة غير متوافقة", error: "خطأ HTTP من المصدر", invalid_request: "طلب غير صالح", not_configured: "يتطلب إعدادًا", not_connected: "لم يُطلب منذ بدء الخدمة", disabled_by_admin: "معطل إداريًا · الطلب المباشر متوقف" })[value] || "حالة مصدر غير معروفة";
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
    const previousStatus = state.providers[provider] || {};
    const lastSuccessAt = result.fetched_at || previousStatus.last_success_at;
    state.providers[provider] = { ...previousStatus, state: result.state, record_count: result.count,
      last_checked_at: result.last_checked_at || new Date().toISOString(),
      last_success_at: lastSuccessAt, message: result.detail || previousStatus.message };
    if (detailNode) detailNode.textContent = `${result.count} سجل · آخر محاولة ${result.last_checked_at ? new Date(result.last_checked_at).toLocaleString("ar") : "الآن"}${lastSuccessAt ? ` · آخر نجاح ${new Date(lastSuccessAt).toLocaleString("ar")}` : " · لم يثبت نجاح سابق"}${previousStatus.last_failure_at ? ` · آخر فشل محفوظ ${new Date(previousStatus.last_failure_at).toLocaleString("ar")}` : ""}${result.cached ? " · نتيجة مخبأة 45 ثانية" : ""}${result.detail ? ` · ${result.detail}` : ""}`;
    const usableResponse = result.state === "online" || result.state === "connected_empty";
    if (usableResponse) state.providerData[provider] = result;
    const linkedLayer = Object.entries(LAYER_PROVIDERS).find(([, value]) => value === provider)?.[0];
    if (linkedLayer && usableResponse) state.layerEnabled[linkedLayer] = result.state === "online" && result.records.some(recordHasMapGeometry);
    renderLayers();
    renderProviderLayers();
    const rows = (result.records || []).slice(0, 12).map((row) => {
      const title = row.title || row.callsign || row.name || row.place || row.icao24 || "سجل مصدر";
      const link = row.url || row.source_url;
      const extra = row.current ? ` · ${JSON.stringify(row.current)}` : row.magnitude != null ? ` · M ${row.magnitude}` : "";
      return `<article class="news-row"><div><b>${escapeHtml(title)}</b><small>${escapeHtml(row.published_at || row.time || row.updated || row.observed_at || "بيانات المصدر؛ زمن النشر غير متوفر")}${escapeHtml(extra)}</small></div>${link ? `<a href="${escapeHtml(link)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : ""}</article>`;
    }).join("");
    const metrics = state.providerMetrics[provider] || updateProviderMetrics(provider);
    output.innerHTML = `<div class="section-heading compact"><b>${escapeHtml(result.provider)} · ${escapeHtml(stateLabel(result.state))}</b><span>${result.received_count ?? result.count} مستلمة · ${result.valid_count ?? result.count} صالحة · ${metrics.geographic} جغرافية · ${metrics.plotted} على الخريطة</span></div>${result.records?.length ? rows : `<p class="empty-state">${result.state === "connected_empty" ? "استجابة المصدر صحيحة لكنها بلا سجلات في نطاق الاستعلام." : escapeHtml(result.detail || "لا توجد بيانات لعرضها.")}</p>`}`;
  } catch (error) {
    renderProviderLayers();
    renderLayers();
    if (stateNode) { stateNode.textContent = "فشل طلب الواجهة"; stateNode.dataset.state = "unavailable"; }
    const previousStatus = state.providers[provider] || {};
    const lastSuccess = previousStatus.last_success_at ? ` · آخر نجاح مصدر محفوظ ${new Date(previousStatus.last_success_at).toLocaleString("ar")}` : " · لا يوجد نجاح مصدر محفوظ";
    if (detailNode) detailNode.textContent = `آخر محاولة واجهة ${new Date().toLocaleString("ar")} · ${error.name === "AbortError" ? "انتهت المهلة قبل استكمال الطلب." : "تعذر الاتصال بواجهة API."}${lastSuccess}`;
    updateProviderMetrics(provider);
    const retained = state.providerData[provider];
    output.textContent = retained?.records?.length
      ? `تعذر التحديث؛ أبقينا آخر بيانات ناجحة ظاهرة كما هي (${retained.records.length} سجل صالح).`
      : "تعذر استكمال طلب المصدر عبر API.";
  } finally {
    if (button) { button.disabled = false; button.textContent = "تحديث المصدر"; }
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
  state.events = Array.isArray(events) ? events : [];
  document.getElementById("event-count").textContent = String(state.events.length);
  renderEventRows();
}
function renderPublishedEventMarkers(items = state.events) {
  const mapIds = ["unified", "events"];
  mapIds.forEach((id) => state.eventOverlays[id]?.clearLayers());
  if (!window.L || typeof L === "undefined") return 0;
  let plotted = 0;
  for (const item of items) {
    const coordinates = eventCoordinates(item);
    if (!coordinates) continue;
    let attached = false;
    for (const id of mapIds) {
      const group = state.eventOverlays[id];
      if (!group) continue;
      L.circleMarker([coordinates.latitude, coordinates.longitude], {
        radius: 7, color: "#d9fbff", fillColor: "#00c9dc", fillOpacity: 0.9, weight: 2,
        pane: "markerPane", bubblingMouseEvents: false,
      }).bindPopup(eventPopup(item, coordinates), { maxWidth: 310, autoPan: true }).addTo(group);
      attached = true;
    }
    if (attached) plotted += 1;
  }
  return plotted;
}
function renderEventRows() {
  const query = state.eventFilters.query.trim().toLocaleLowerCase("ar");
  const locationFilter = state.eventFilters.location;
  const period = state.eventFilters.period;
  const periodMs = { "24h": 86400000, "7d": 7 * 86400000, "30d": 30 * 86400000 }[period];
  const cutoff = periodMs ? Date.now() - periodMs : null;
  const region = state.regions.find((item) => item.id === state.regionFilter);
  const events = state.events.filter((item) => {
    const coordinates = eventCoordinates(item);
    if (region && (!coordinates || coordinates.latitude < region.south || coordinates.latitude > region.north
        || coordinates.longitude < region.west || coordinates.longitude > region.east)) return false;
    if (locationFilter === "geo" && !coordinates) return false;
    if (locationFilter === "no-geo" && coordinates) return false;
    const moment = Date.parse(item.occurred_at || item.created_at || "");
    if (cutoff && (!Number.isFinite(moment) || moment < cutoff)) return false;
    if (query) {
      const searchText = [item.title, item.summary, item.source_name, item.source_url, item.country, item.region, eventSourceName(item)]
        .filter((value) => value != null).join(" ").toLocaleLowerCase("ar");
      if (!searchText.includes(query)) return false;
    }
    return true;
  }).sort((a, b) => {
    const aTime = Date.parse(a.occurred_at || a.created_at || "") || 0;
    const bTime = Date.parse(b.occurred_at || b.created_at || "") || 0;
    return state.eventFilters.sort === "oldest" ? aTime - bTime : bTime - aTime;
  });
  renderPublishedEventMarkers(events);
  const host = document.getElementById("event-list");
  const count = document.getElementById("event-list-count");
  if (count) count.textContent = `${events.length} / ${state.events.length}`;
  if (!state.events.length) { host.textContent = "لا توجد أحداث منشورة في قاعدة المنصة المستقلة."; return; }
  if (!events.length) { host.textContent = "لا توجد أحداث منشورة تطابق عوامل البحث والتصفية الحالية."; return; }
  host.innerHTML = events.map((item) => {
    const coordinates = eventCoordinates(item);
    const location = coordinates ? `${coordinates.latitude.toFixed(5)}, ${coordinates.longitude.toFixed(5)}` : "دون إحداثيات صالحة";
    const source = eventSourceName(item);
    const sourceLink = safeEventUrl(item.source_url);
    return `<article class="news-row event-row" data-event-id="${escapeHtml(item.id)}"><div><b>${escapeHtml(item.title)}</b><small>${escapeHtml(item.summary)}</small><small>المصدر: ${escapeHtml(source)} · وقت التسجيل: ${escapeHtml(formatEventTime(item))} · الإحداثيات: ${escapeHtml(location)}</small></div><div class="event-row-actions"><button class="secondary-button event-map-preview" type="button" data-event-id="${escapeHtml(item.id)}">معاينة على الخريطة</button><button class="secondary-button event-map-capture" type="button" data-event-id="${escapeHtml(item.id)}">التقاط لقطة</button>${sourceLink ? `<a href="${escapeHtml(sourceLink)}" rel="noopener noreferrer" target="_blank">المصدر ↗</a>` : ""}</div></article>`;
  }).join("");
}
function eventCoordinates(item) {
  if (!item || item.latitude == null || item.longitude == null || item.latitude === "" || item.longitude === "") return null;
  const latitude = Number(item.latitude);
  const longitude = Number(item.longitude);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) return null;
  return { latitude, longitude };
}
function safeEventUrl(value) {
  return typeof value === "string" && /^https?:\/\//i.test(value) ? value : "";
}
function eventSourceName(item) {
  if (typeof item?.source_name === "string" && item.source_name.trim()) return item.source_name.trim();
  const url = safeEventUrl(item?.source_url);
  if (!url) return "المصدر غير مسمى";
  try { return new URL(url).hostname; } catch { return "المصدر غير مسمى"; }
}
function formatEventTime(item) {
  const value = item?.occurred_at || item?.created_at;
  if (!value) return "غير متوفر";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? safeText(value) : date.toLocaleString("ar");
}
function eventPopup(item, coordinates) {
  const source = eventSourceName(item);
  const link = safeEventUrl(item.source_url);
  const sourceLink = link ? `<a href="${escapeHtml(link)}" rel="noopener noreferrer" target="_blank">فتح رابط المصدر ↗</a>` : "رابط المصدر غير متوفر";
  return `<div class="event-map-popup"><b>${escapeHtml(item.title)}</b><small>المصدر: ${escapeHtml(source)}</small><small>وقت التسجيل: ${escapeHtml(formatEventTime(item))}</small><small>الإحداثيات: ${coordinates.latitude.toFixed(5)}, ${coordinates.longitude.toFixed(5)}</small>${sourceLink}<button class="secondary-button" type="button" data-event-snapshot="${escapeHtml(item.id)}">التقاط لقطة</button></div>`;
}
function eventFeedback(message, error = false) {
  ["event-action-feedback", "map-action-feedback"].forEach((id) => {
    const node = document.getElementById(id);
    if (!node) return;
    node.textContent = message;
    node.classList.toggle("error-state", error);
  });
}
function trackMapMotion(map) {
  return new Promise((resolve) => {
    let finished = false;
    let timer;
    const finish = () => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      resolve();
    };
    timer = setTimeout(finish, 750);
    if (typeof map.once === "function") map.once("moveend", finish);
    else requestAnimationFrame(() => setTimeout(finish, 400));
  });
}
function previewEvent(eventId) {
  const item = state.events.find((event) => String(event.id) === String(eventId));
  if (!item) { eventFeedback("تعذر العثور على الحدث المحدد في السجل الحالي.", true); return false; }
  const coordinates = eventCoordinates(item);
  if (!coordinates) { eventFeedback("لا يمكن معاينة هذا الحدث على الخريطة لعدم توفر إحداثيات جغرافية صالحة.", true); return false; }
  if (!window.L || !state.maps.events) { eventFeedback("الخريطة غير جاهزة؛ تعذر عرض الحدث.", true); return false; }
  if (state.eventPreview?.marker) state.eventPreview.marker.remove();
  activateMap("events");
  const map = state.maps.events;
  map.invalidateSize({ pan: false });
  const marker = L.marker([coordinates.latitude, coordinates.longitude], {
    icon: L.divIcon({ className: "event-preview-marker", html: '<span aria-hidden="true">◉</span>', iconSize: [34, 34], iconAnchor: [17, 17] }),
    keyboard: true,
    title: item.title,
    riseOnHover: true,
    zIndexOffset: 1000,
  });
  marker.bindPopup(eventPopup(item, coordinates), { maxWidth: 300, autoPan: true });
  marker.addTo(map);
  const motion = trackMapMotion(map);
  state.eventPreview = { eventId: String(item.id), item, coordinates, marker, mapId: "events", motion };
  if (typeof map.flyTo === "function") map.flyTo([coordinates.latitude, coordinates.longitude], Math.max(8, map.getZoom()), { duration: 0.35 });
  else map.setView([coordinates.latitude, coordinates.longitude], 8);
  marker.openPopup();
  document.getElementById("map-room")?.scrollIntoView({ behavior: "smooth", block: "start" });
  eventFeedback(`تم تحديد الحدث ${item.id} على خريطة الأحداث عند ${coordinates.latitude.toFixed(5)}, ${coordinates.longitude.toFixed(5)}.`);
  return true;
}
async function waitForMapTiles(map, timeoutMs = 15000) {
  const started = Date.now();
  let images = [];
  while (Date.now() - started < timeoutMs) {
    images = Array.from(map.getContainer().querySelectorAll(".leaflet-tile-pane img.leaflet-tile"));
    if (images.length && images.every((image) => image.complete && image.naturalWidth > 0 && image.naturalHeight > 0)) return images;
    await new Promise((resolve) => setTimeout(resolve, 80));
  }
  if (!images.length) throw new Error("لم تظهر بلاطات الخريطة؛ لم يتم إنشاء لقطة.");
  throw new Error("لم يكتمل تحميل بلاطات الخريطة؛ لم يتم إنشاء لقطة فارغة.");
}
function drawSnapshotMarker(context, map, latitude, longitude, scale, color = "#00e5ff") {
  const point = map.latLngToContainerPoint([latitude, longitude]);
  if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) throw new Error("إحداثيات العلامة خارج نطاق الرسم.");
  context.save();
  context.translate(point.x * scale, point.y * scale);
  context.beginPath(); context.arc(0, 0, 13 * scale, 0, Math.PI * 2); context.fillStyle = "#031017"; context.fill();
  context.beginPath(); context.arc(0, 0, 10 * scale, 0, Math.PI * 2); context.fillStyle = color; context.fill();
  context.beginPath(); context.arc(0, 0, 4 * scale, 0, Math.PI * 2); context.fillStyle = "#ffffff"; context.fill();
  context.restore();
  return point;
}
function captureMapCanvas(map, item, images) {
  const container = map.getContainer();
  const width = container.clientWidth;
  const height = container.clientHeight;
  if (!width || !height) throw new Error("مساحة الخريطة غير مرئية؛ تعذر إنشاء اللقطة.");
  const scale = Math.min(2, 4096 / width, 4096 / height);
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("تعذر إنشاء لوحة صورة للّقطة.");
  const bounds = container.getBoundingClientRect();
  context.fillStyle = "#17242d";
  context.fillRect(0, 0, canvas.width, canvas.height);
  for (const image of images) {
    const rect = image.getBoundingClientRect();
    const left = (rect.left - bounds.left) * scale;
    const top = (rect.top - bounds.top) * scale;
    if (rect.right <= bounds.left || rect.bottom <= bounds.top || rect.left >= bounds.right || rect.top >= bounds.bottom) continue;
    let opacity = 1;
    for (let element = image; element && element !== container; element = element.parentElement) {
      const layerOpacity = Number.parseFloat(window.getComputedStyle(element).opacity || "1");
      if (Number.isFinite(layerOpacity)) opacity *= layerOpacity;
    }
    context.save();
    context.globalAlpha = Number.isFinite(opacity) ? opacity : 1;
    context.drawImage(image, left, top, rect.width * scale, rect.height * scale);
    context.restore();
  }
  const coordinates = eventCoordinates(item);
  if (!coordinates) throw new Error("لا توجد إحداثيات صالحة للحدث.");
  const point = drawSnapshotMarker(context, map, coordinates.latitude, coordinates.longitude, scale);
  if (point.x < 0 || point.y < 0 || point.x > width || point.y > height) throw new Error("الحدث خارج إطار الخريطة؛ حرّك الخريطة ثم أعد الالتقاط.");
  const title = safeText(item.title).slice(0, 110);
  const source = eventSourceName(item).slice(0, 80);
  const timestamp = formatEventTime(item).slice(0, 80);
  context.save();
  context.direction = "rtl";
  context.textAlign = "right";
  context.font = `${13 * scale}px Tahoma, sans-serif`;
  const cardWidth = Math.min(canvas.width - 24 * scale, 460 * scale);
  const cardHeight = 58 * scale;
  context.fillStyle = "rgba(5, 12, 20, 0.92)";
  context.fillRect(canvas.width - cardWidth - 12 * scale, 12 * scale, cardWidth, cardHeight);
  context.fillStyle = "#e7f1f7";
  context.fillText(title, canvas.width - 22 * scale, 32 * scale, cardWidth - 18 * scale);
  context.fillStyle = "#8fefff";
  context.font = `${10 * scale}px Tahoma, sans-serif`;
  context.fillText(`${source} · ${timestamp}`, canvas.width - 22 * scale, 49 * scale, cardWidth - 18 * scale);
  const attribution = document.getElementById("map-credit")?.textContent || "إسناد الخريطة غير متوفر";
  context.direction = "rtl";
  context.textAlign = "right";
  context.fillStyle = "rgba(5, 12, 20, 0.88)";
  context.fillRect(8 * scale, canvas.height - 24 * scale, canvas.width - 16 * scale, 18 * scale);
  context.fillStyle = "#e7f1f7";
  context.fillText(attribution.slice(0, 180), canvas.width - 14 * scale, canvas.height - 11 * scale, canvas.width - 28 * scale);
  context.restore();
  return canvas;
}
function canvasToPng(canvas) {
  return new Promise((resolve, reject) => {
    try {
      canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error("تعذر إنتاج ملف PNG فعلي من الخريطة.")), "image/png");
    } catch (error) {
      reject(new Error(error?.name === "SecurityError" ? "منع المتصفح قراءة بلاطات الخريطة بسبب سياسة CORS؛ لم يتم حفظ لقطة." : "تعذر التقاط صورة الخريطة."));
    }
  });
}
async function captureEventSnapshot(eventId, timeoutMs = 15000) {
  const item = state.events.find((event) => String(event.id) === String(eventId));
  if (!item) throw new Error("تعذر العثور على الحدث المطلوب.");
  if (!eventCoordinates(item)) throw new Error("لا يمكن التقاط الحدث لعدم توفر إحداثيات صالحة.");
  let restoreView = null;
  if (!state.eventPreview || state.eventPreview.eventId !== String(item.id)) {
    const previousMapId = state.activeMap;
    const previousMap = state.maps[previousMapId];
    const previousCenter = previousMap?.getCenter?.();
    if (previousMap && previousCenter) restoreView = { mapId: previousMapId, center: [previousCenter.lat, previousCenter.lng], zoom: previousMap.getZoom() };
    if (!previewEvent(item.id)) throw new Error("تعذر تهيئة معاينة الحدث على الخريطة.");
  }
  const map = state.maps[state.eventPreview.mapId];
  map.invalidateSize({ pan: false });
  let blob;
  try {
    await state.eventPreview.motion;
    const images = await waitForMapTiles(map, timeoutMs);
    const canvas = captureMapCanvas(map, item, images);
    blob = await canvasToPng(canvas);
  } finally {
    if (restoreView && state.maps[restoreView.mapId]) {
      activateMap(restoreView.mapId);
      state.maps[restoreView.mapId].setView(restoreView.center, restoreView.zoom, { animate: false });
    }
  }
  const capturedAt = new Date().toISOString();
  const objectUrl = URL.createObjectURL(blob);
  if (state.snapshot?.objectUrl) URL.revokeObjectURL(state.snapshot.objectUrl);
  state.snapshot = { item, blob, objectUrl, capturedAt };
  openSnapshotDialog(state.snapshot);
  eventFeedback("اكتملت اللقطة من بلاطات الخريطة المحمّلة.");
  return state.snapshot;
}
function openSnapshotDialog(snapshot) {
  const dialog = document.getElementById("snapshot-dialog");
  if (!dialog) throw new Error("نافذة معاينة الصورة غير موجودة.");
  const coordinates = eventCoordinates(snapshot.item);
  const source = eventSourceName(snapshot.item);
  const sourceUrl = safeEventUrl(snapshot.item.source_url);
  document.getElementById("snapshot-image").src = snapshot.objectUrl;
  document.getElementById("snapshot-title").textContent = snapshot.item.title;
  document.getElementById("snapshot-time").textContent = new Date(snapshot.capturedAt).toLocaleString("ar");
  document.getElementById("snapshot-coordinates").textContent = `${coordinates.latitude.toFixed(5)}, ${coordinates.longitude.toFixed(5)}`;
  document.getElementById("snapshot-source").textContent = source;
  const sourceLink = document.getElementById("snapshot-source-link");
  if (sourceUrl) { sourceLink.href = sourceUrl; sourceLink.hidden = false; }
  else { sourceLink.removeAttribute("href"); sourceLink.hidden = true; }
  document.getElementById("snapshot-open-image").href = snapshot.objectUrl;
  dialog.dataset.eventId = String(snapshot.item.id);
  if (typeof dialog.showModal === "function" && !dialog.open) dialog.showModal();
  else dialog.setAttribute("open", "");
}
function downloadSnapshot() {
  if (!state.snapshot) throw new Error("لا توجد لقطة لتنزيلها.");
  const link = document.createElement("a");
  link.href = state.snapshot.objectUrl;
  link.download = `yosin-event-${String(state.snapshot.item.id)}-${state.snapshot.capturedAt.replace(/[:.]/g, "-")}.png`;
  document.body.appendChild(link);
  link.click();
  link.remove();
}
function saveSnapshotLocally(snapshot) {
  const indexedDB = window.indexedDB;
  if (!indexedDB) return Promise.reject(new Error("التخزين المحلي غير متاح في هذا المتصفح."));
  return new Promise((resolve, reject) => {
    const request = indexedDB.open("yosin-ar-map-snapshots", 1);
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains("captures")) database.createObjectStore("captures", { keyPath: "id" });
    };
    request.onerror = () => reject(new Error("تعذر فتح التخزين المحلي للّقطات."));
    request.onsuccess = () => {
      const database = request.result;
      let transaction;
      try {
        transaction = database.transaction("captures", "readwrite");
        transaction.objectStore("captures").put({
          id: `${snapshot.item.id}:${snapshot.capturedAt}`,
          eventId: snapshot.item.id,
          title: snapshot.item.title,
          capturedAt: snapshot.capturedAt,
          latitude: snapshot.item.latitude,
          longitude: snapshot.item.longitude,
          sourceName: eventSourceName(snapshot.item),
          sourceUrl: safeEventUrl(snapshot.item.source_url),
          image: snapshot.blob,
        });
      } catch (error) {
        database.close();
        reject(error);
        return;
      }
      transaction.oncomplete = () => { database.close(); resolve(true); };
      transaction.onerror = () => { database.close(); reject(new Error("فشل حفظ اللقطة في التخزين المحلي.")); };
      transaction.onabort = () => { database.close(); reject(new Error("أُلغي حفظ اللقطة في التخزين المحلي.")); };
    };
  });
}
function closeSnapshotDialog() {
  const dialog = document.getElementById("snapshot-dialog");
  if (dialog?.open && typeof dialog.close === "function") dialog.close();
  else dialog?.removeAttribute("open");
  if (state.snapshot?.objectUrl) URL.revokeObjectURL(state.snapshot.objectUrl);
  state.snapshot = null;
}
function setupEventActions() {
  const host = document.getElementById("event-list");
  const controls = [
    ["event-search", "query", "input"],
    ["event-location-filter", "location", "change"],
    ["event-period-filter", "period", "change"],
    ["event-sort", "sort", "change"],
  ];
  for (const [id, key, eventName] of controls) {
    document.getElementById(id).addEventListener(eventName, (event) => {
      state.eventFilters[key] = event.target.value;
      renderEventRows();
    });
  }
  document.getElementById("clear-region-filter").addEventListener("click", () => {
    state.regionFilter = null;
    renderRegions(state.regions);
    renderEventRows();
    const feedback = document.getElementById("region-feedback");
    feedback.classList.remove("error-state");
    feedback.textContent = "أُزيل مرشح النطاق؛ يعرض سجل الأحداث كل ما أعاده API.";
  });
  host.addEventListener("click", async (event) => {
    const previewButton = event.target.closest(".event-map-preview");
    const captureButton = event.target.closest(".event-map-capture");
    if (previewButton) previewEvent(previewButton.dataset.eventId);
    if (captureButton) {
      try { await captureEventSnapshot(captureButton.dataset.eventId); }
      catch (error) { eventFeedback(error.message || "تعذر التقاط صورة الخريطة.", true); }
    }
  });
  document.addEventListener("click", async (event) => {
    const captureButton = event.target.closest("[data-event-snapshot]");
    if (!captureButton) return;
    try { await captureEventSnapshot(captureButton.dataset.eventSnapshot); }
    catch (error) { eventFeedback(error.message || "تعذر التقاط صورة الخريطة.", true); }
  });
  document.getElementById("snapshot-download").addEventListener("click", () => {
    try { downloadSnapshot(); }
    catch (error) { document.getElementById("snapshot-feedback").textContent = error.message; }
  });
  document.getElementById("snapshot-save").addEventListener("click", async () => {
    const feedback = document.getElementById("snapshot-feedback");
    feedback.textContent = "جارٍ حفظ الصورة في تخزين هذا المتصفح…";
    try { await saveSnapshotLocally(state.snapshot); feedback.textContent = "تم حفظ اللقطة محليًا في هذا المتصفح."; }
    catch (error) { feedback.textContent = error.message || "تعذر حفظ اللقطة."; }
  });
  document.getElementById("snapshot-recapture").addEventListener("click", async () => {
    const id = document.getElementById("snapshot-dialog").dataset.eventId;
    document.getElementById("snapshot-feedback").textContent = "جارٍ انتظار بلاطات الخريطة والتقاطها…";
    try { await captureEventSnapshot(id); }
    catch (error) { document.getElementById("snapshot-feedback").textContent = error.message || "تعذر إعادة الالتقاط."; }
  });
  document.getElementById("snapshot-close").addEventListener("click", closeSnapshotDialog);
  document.getElementById("snapshot-dialog").addEventListener("close", () => {
    if (state.snapshot?.objectUrl) URL.revokeObjectURL(state.snapshot.objectUrl);
    state.snapshot = null;
  });
}
function renderNews(items) {
  document.getElementById("news-count").textContent = String(items.length);
  const host = document.getElementById("news-list");
  if (!items.length) { host.textContent = "لم تُضف بعد مصادر إلى خط التحرير. ستظهر المواد هنا بعد الاستلام والمراجعة والنشر."; return; }
  host.innerHTML = items.map((item) => `<article class="news-row"><div><b>${escapeHtml(item.title)}</b><small>${escapeHtml(item.source_name)} · ${escapeHtml(item.category)}</small></div><a href="${escapeHtml(item.source_url)}" rel="noopener noreferrer" target="_blank">فتح المصدر ↗</a></article>`).join("");
}
function renderUrgentTickers(items) {
  const groups = [["urgent_primary", "urgent-ticker-primary"], ["urgent_secondary", "urgent-ticker-secondary"]];
  for (const [category, elementId] of groups) {
    const host = document.getElementById(elementId);
    const matching = items.filter((item) => String(item.category || "").trim().toLowerCase() === category).slice(0, 8);
    host.innerHTML = matching.length ? matching.map((item) => {
      const link = safeEventUrl(item.source_url);
      return `<article class="ticker-entry"><b>${escapeHtml(item.title)}</b><small>${escapeHtml(item.source_name)} · ${escapeHtml(item.published_at || item.received_at || "الوقت غير متوفر")}</small>${link ? `<a href="${escapeHtml(link)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : "<span>رابط المصدر غير متوفر</span>"}</article>`;
    }).join("") : "<span>لا توجد مادة منشورة بهذا التصنيف.</span>";
  }
}
function renderTimeline(items) {
  const host = document.getElementById("timeline-list");
  if (!items.length) { host.textContent = "لا توجد سجلات منشورة في الخط الزمني."; return; }
  host.innerHTML = items.map((item) => `<article class="news-row"><div><b>${escapeHtml(item.title)}</b><small>${item.kind === "event" ? "حدث منشور" : "خبر منشور"} · ${escapeHtml(item.occurred_at)}${item.latitude == null ? " · دون إحداثيات" : ` · ${escapeHtml(item.latitude)}, ${escapeHtml(item.longitude)}`}</small></div>${item.source_url ? `<a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : ""}</article>`).join("");
}
function updateClock() { document.getElementById("utc-clock").textContent = `${new Date().toISOString().slice(11, 19)} UTC`; }
function setupRailNavigation() {
  const rail = document.querySelector(".rail");
  if (!rail) return;
  const links = [...rail.querySelectorAll('a[href^="#"]')];
  const activate = (hash) => links.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === (hash || "#overview")));
  rail.addEventListener("click", (event) => {
    const link = event.target.closest('a[href^="#"]');
    if (link) activate(link.getAttribute("href"));
  });
  window.addEventListener("hashchange", () => activate(window.location.hash));
  activate(window.location.hash);
}
document.addEventListener("DOMContentLoaded", () => {
  initializeMaps();
  setupEventActions();
  setupRailNavigation();
  document.getElementById("layer-search").addEventListener("input", renderLayers);
  updateClock(); setInterval(updateClock, 1000);
  loadCatalogs().catch(() => { document.getElementById("system-state").textContent = "تعذّر تحميل بيانات API"; });
});
