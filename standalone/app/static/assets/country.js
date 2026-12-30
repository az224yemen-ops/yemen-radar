"use strict";

const countryState = { region: null, events: [], sources: [], map: null, markerByEvent: new Map() };
function countryEsc(value) { return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]); }
function countryPoint(event) {
  if (event?.latitude === null || event?.latitude === undefined || event?.latitude === ""
      || event?.longitude === null || event?.longitude === undefined || event?.longitude === "") return null;
  const latitude = Number(event?.latitude), longitude = Number(event?.longitude);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return null;
  return [latitude, longitude];
}
function countryInViewport(event, region) {
  const point = countryPoint(event);
  return Boolean(point && region && point[0] >= region.south && point[0] <= region.north && point[1] >= region.west && point[1] <= region.east);
}
async function countryApi(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" }, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}
function initializeCountryMap(region) {
  if (!window.L) {
    document.getElementById("country-map-status").textContent = "تعذر تحميل Leaflet؛ خريطة البيانات غير متاحة.";
    document.getElementById("country-map-status").classList.add("error-state");
    return false;
  }
  const southWest = [region.south, region.west], northEast = [region.north, region.east];
  countryState.map = L.map("country-map", { preferCanvas: true }).fitBounds([southWest, northEast], { padding: [12, 12] });
  const tiles = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 18, attribution: "Tiles © Esri and imagery contributors" });
  tiles.on("tileload", () => { document.getElementById("country-map-status").textContent = "وصلت بلاطة خريطة من Esri."; document.getElementById("country-map-status").classList.remove("error-state"); });
  tiles.on("tileerror", () => { document.getElementById("country-map-status").textContent = "تعذر تحميل بعض بلاطات Esri."; document.getElementById("country-map-status").classList.add("error-state"); });
  tiles.addTo(countryState.map);
  return true;
}
function renderCountryEvents(events) {
  const rows = events.filter((event) => countryInViewport(event, countryState.region));
  const host = document.getElementById("country-events-list");
  document.getElementById("country-event-loaded").textContent = String(rows.length);
  document.getElementById("country-event-count").textContent = `${rows.length} محمّل`;
  if (!rows.length) host.innerHTML = '<p class="empty-state">لا توجد أحداث منشورة ذات إحداثيات صالحة في استجابة API داخل نافذة المشاهدة.</p>';
  else host.innerHTML = rows.map((event) => `<article class="country-event-row" data-country-event="${countryEsc(event.id)}"><button class="country-event-focus" type="button" data-country-event-focus="${countryEsc(event.id)}"><b>${countryEsc(event.title)}</b><small>${countryEsc(event.source_name || "المصدر غير مسمى")} · ${countryEsc(event.created_at || "وقت التسجيل غير متوفر")} · ${Number(event.latitude).toFixed(4)}, ${Number(event.longitude).toFixed(4)}</small></button>${event.source_url && /^https?:\/\//i.test(event.source_url) ? `<a href="${countryEsc(event.source_url)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>` : "<small>رابط المصدر غير متوفر</small>"}</article>`).join("");
  if (!countryState.map) return;
  if (countryState.eventLayer) countryState.eventLayer.clearLayers();
  else countryState.eventLayer = L.layerGroup().addTo(countryState.map);
  countryState.markerByEvent.clear();
  rows.forEach((event) => {
    const point = countryPoint(event);
    const sourceUrl = event.source_url && /^https?:\/\//i.test(event.source_url) ? `<br><a href="${countryEsc(event.source_url)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>` : "";
    const marker = L.circleMarker(point, { radius: 7, color: "#d8fbff", fillColor: "#00c9dc", fillOpacity: 0.9, weight: 2 });
    marker.bindPopup(`<div dir="rtl"><b>${countryEsc(event.title)}</b><br><small>${countryEsc(event.source_name || "المصدر غير مسمى")} · ${countryEsc(event.created_at || "الوقت غير متوفر")}</small><br><small>${point[0].toFixed(5)}, ${point[1].toFixed(5)}</small>${sourceUrl}</div>`).addTo(countryState.eventLayer);
    countryState.markerByEvent.set(String(event.id), marker);
  });
  host.querySelectorAll("[data-country-event-focus]").forEach((button) => button.addEventListener("click", () => {
    const marker = countryState.markerByEvent.get(button.dataset.countryEventFocus);
    const event = rows.find((row) => String(row.id) === button.dataset.countryEventFocus);
    const point = countryPoint(event);
    if (!marker || !point) return;
    countryState.map.setView(point, Math.max(6, countryState.map.getZoom()));
    marker.openPopup();
  }));
}
async function loadCountryPage() {
  const state = document.getElementById("country-state");
  try {
    const [regions, events, sources] = await Promise.all([countryApi("/api/v1/regions"), countryApi("/api/v1/events"), countryApi("/api/v1/sources")]);
    countryState.region = (regions.regions || []).find((region) => region.id === "yemen");
    if (!countryState.region) throw new Error("لا يوجد تعريف نافذة اليمن في API.");
    countryState.events = events.events || [];
    countryState.sources = sources.sources || [];
    document.getElementById("country-event-total").textContent = String(countryState.region.published_event_count);
    document.getElementById("country-scope-coordinates").textContent = `lon ${countryState.region.west}..${countryState.region.east} · lat ${countryState.region.south}..${countryState.region.north}`;
    state.textContent = `API متصل · ${countryState.region.scope_type === "map_viewport" ? "نافذة مشاهدة تقريبية" : "نطاق API"}`;
    document.getElementById("country-updated").textContent = countryState.region.latest_event_at ? `آخر تسجيل ${new Date(countryState.region.latest_event_at).toLocaleString("ar")}` : "لا سجلات في النطاق";
    const mapReady = initializeCountryMap(countryState.region);
    renderCountryEvents(countryState.events);
    const names = [...new Set(countryState.events.filter((event) => countryInViewport(event, countryState.region)).map((event) => event.source_name).filter(Boolean))].sort();
    document.getElementById("country-source-total").textContent = String(names.length);
    document.getElementById("country-sources-list").innerHTML = names.length ? names.map((name) => `<p>${countryEsc(name)}</p>`).join("") : '<p>لا توجد أسماء مصادر لأحداث مؤهلة في الاستجابة الحالية.</p>';
    if (!mapReady) return;
  } catch (error) {
    state.textContent = "تعذر تحميل بيانات الملف";
    document.getElementById("country-events-list").innerHTML = `<p class="empty-state">${countryEsc(error.message)}؛ لم تُعرض بيانات بديلة.</p>`;
    document.getElementById("country-map-status").textContent = "لم تكتمل قراءة API، فلم تُحمّل العلامات.";
    document.getElementById("country-map-status").classList.add("error-state");
  }
}
document.addEventListener("DOMContentLoaded", loadCountryPage);
