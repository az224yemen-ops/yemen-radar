"use strict";

const SOURCE_OFFICIAL_URLS = {
  usgs: "https://earthquake.usgs.gov/earthquakes/feed/",
  nasa_eonet: "https://eonet.gsfc.nasa.gov/",
  nasa_eonet_wildfires: "https://eonet.gsfc.nasa.gov/",
  nasa_gibs: "https://nasa-gibs.github.io/gibs-api-docs/",
  adsb_lol: "https://adsb.lol/",
  opensky: "https://opensky-network.org/",
  cisa_kev: "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
  open_meteo: "https://open-meteo.com/en/docs",
  gdelt: "https://www.gdeltproject.org/",
  rss: "https://www.rssboard.org/rss-specification",
  celestrak_tle: "https://celestrak.org/",
  copernicus: "https://dataspace.copernicus.eu/",
  iss: "https://spotthestation.nasa.gov/",
};
const SOURCE_STATE_LABELS = {
  online: "نجاح موثق · بيانات صالحة ضمن نافذة الحداثة",
  connected_empty: "اتصال ناجح · لم تُعد الاستجابة سجلات قابلة للعرض",
  timeout: "انتهت مهلة الطلب",
  unavailable: "تعذر الاتصال بالمصدر",
  limited: "بلغ المصدر حد الطلبات",
  error: "أعاد المصدر خطأ HTTP",
  invalid_response: "بنية استجابة غير صالحة",
  not_configured: "يتطلب إعداداً أو حساباً",
  not_connected: "لم يُطلب منذ بدء العملية",
  not_verified_in_process: "سجل الحالة لا يطابق فحص هذه العملية",
  stale: "آخر نجاح أقدم من نافذة الحداثة",
  disabled_by_admin: "معطل إدارياً",
};
let sourceRows = [];
let sourceLayers = [];

function sourceEsc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
}
function sourceStatus(row) {
  if (!row.enabled || row.connection_state === "disabled_by_admin") return "disabled_by_admin";
  if (!row.adapter_available) return row.state === "not_configured" ? "not_configured" : "not_connected";
  return row.connection_state || row.state || "not_connected";
}
function sourceStatusText(row) {
  const key = sourceStatus(row);
  if (key === "not_connected" && row.adapter_available) return "موصل متاح؛ لم يصلنا طلب في هذه العملية";
  if (key === "online" && row.is_live !== true) return "الطلب ناجح؛ لا يثبت وحده عرض بيانات جغرافية حية";
  return SOURCE_STATE_LABELS[key] || "الحالة غير معروفة";
}
function sourcePassesFilter(row, filter, query) {
  const text = `${row.name || ""} ${row.id || ""} ${row.domain || ""} ${row.message || ""}`.toLocaleLowerCase("ar");
  const matches = !query || text.includes(query.trim().toLocaleLowerCase("ar"));
  const key = sourceStatus(row);
  const stateMatches = filter === "all" || (filter === "live" && row.is_live === true)
    || (filter === "adapter" && row.adapter_available === true)
    || (filter === "unavailable" && (!row.adapter_available || ["disabled_by_admin", "not_configured", "unavailable", "timeout", "error", "invalid_response", "stale"].includes(key)));
  return matches && stateMatches;
}
function sourceFormatTime(value) {
  if (!value) return "غير متوفر";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? sourceEsc(value) : date.toLocaleString("ar");
}
function sourceMetrics(row) {
  return [
    `المستلم: ${row.received_count ?? row.record_count ?? "غير مثبت"}`,
    `الصالح: ${row.valid_count ?? "غير مثبت"}`,
    `الجغرافي: ${row.geographic_record_count ?? "غير مثبت"}`,
    `الزمن: ${row.latency_ms == null ? "غير متوفر" : `${Number(row.latency_ms)} ms`}`,
  ].join(" · ");
}
function sourceLayerNames(providerId) {
  return sourceLayers.filter((layer) => layer.provider_id === providerId).map((layer) => layer.key);
}
function sourceLayerMapUrl(layerKey) {
  return `/map?layers=${encodeURIComponent(layerKey)}`;
}
function renderSourceCatalog() {
  const host = document.getElementById("sources-catalog");
  const filter = document.getElementById("sources-filter").value;
  const query = document.getElementById("sources-search").value;
  const visible = sourceRows.filter((row) => sourcePassesFilter(row, filter, query));
  document.getElementById("sources-result-count").textContent = `${visible.length} / ${sourceRows.length} مصدر`;
  if (!visible.length) { host.innerHTML = '<p class="empty-state">لا توجد مصادر تطابق المرشح.</p>'; return; }
  host.innerHTML = visible.map((row) => {
    const official = SOURCE_OFFICIAL_URLS[row.id];
    const layers = sourceLayerNames(row.id);
    const layerLinks = layers.map((key) => `<a href="${sourceEsc(sourceLayerMapUrl(key))}">${sourceEsc(key.replaceAll("_", " "))} ↗</a>`).join(" · ");
    const state = sourceStatus(row);
    const canRequest = row.adapter_available && row.enabled && row.controllable;
    return `<article class="source-method-card" data-source-card="${sourceEsc(row.id)}"><div><h3>${sourceEsc(row.name || row.id)}</h3><p>${sourceEsc(row.domain || "نوع البيانات غير موثق")} · ${sourceEsc(row.access || "طريقة الوصول غير موثقة")}</p><p>${row.adapter_available ? "الموصل منفذ" : "لا يوجد موصل متاح في هذا الإصدار"} · ${row.enabled ? "مسموح إدارياً" : "معطل إدارياً"}</p>${official ? `<a href="${sourceEsc(official)}" target="_blank" rel="noopener noreferrer">الموقع أو التوثيق الرسمي ↗</a>` : "<small>رابط رسمي غير محدد في الكتالوج</small>"}<small>الترخيص وإعادة الاستخدام: غير موثق هنا؛ راجع الشروط الرسمية قبل إعادة النشر.</small></div><div class="source-method-metrics"><b class="source-method-state" data-state="${sourceEsc(state)}">${sourceEsc(sourceStatusText(row))}</b><small>آخر محاولة: ${sourceFormatTime(row.last_checked_at)}</small><small>آخر نجاح: ${sourceFormatTime(row.last_success_at)}</small><small>${sourceEsc(sourceMetrics(row))}</small><small>${sourceEsc(row.message || "لا توجد رسالة نتيجة محفوظة.")}</small></div><div><p>الطبقات المرتبطة: <span class="source-method-layers">${layers.length ? layerLinks : "لا توجد طبقة مرتبطة"}</span></p><div class="source-method-actions"><button class="secondary-button" type="button" data-source-refresh="${sourceEsc(row.id)}" ${canRequest ? "" : "disabled"}>طلب تحديث صريح</button><small>${canRequest ? "يرسل طلباً للمزود الآن" : row.adapter_available ? "يتطلب تمكيناً إدارياً" : "لا يمكن الطلب"}</small></div></div><p class="source-result-message" data-source-message hidden></p></article>`;
  }).join("");
  host.querySelectorAll("[data-source-refresh]").forEach((button) => button.addEventListener("click", () => requestSourceRefresh(button)));
}
async function sourceApi(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" }, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}
async function loadSourceCatalog() {
  document.getElementById("sources-page-state").textContent = "جارٍ تحميل حالة API";
  const [sourcesResult, layersResult] = await Promise.allSettled([sourceApi("/api/v1/sources"), sourceApi("/api/v1/layers")]);
  if (sourcesResult.status !== "fulfilled") throw new Error("تعذر تحميل كتالوج المصادر من API.");
  sourceRows = sourcesResult.value.sources || [];
  sourceLayers = layersResult.status === "fulfilled" ? layersResult.value.layers || [] : [];
  renderSourceCatalog();
  document.getElementById("sources-page-state").textContent = `${sourceRows.length} مصدر معرف · حالات API`;
  document.getElementById("sources-page-updated").textContent = `فُحص ${new Date().toLocaleTimeString("ar")} محلياً`;
}
async function requestSourceRefresh(button) {
  const providerId = button.dataset.sourceRefresh;
  const card = button.closest("[data-source-card]");
  const message = card.querySelector("[data-source-message]");
  button.disabled = true; button.textContent = "جارٍ الطلب…";
  message.hidden = false; message.classList.remove("error"); message.textContent = "أُرسل طلب مباشر إلى واجهة المصدر عبر API.";
  try {
    const result = await sourceApi(`/api/v1/providers/${encodeURIComponent(providerId)}/snapshot`);
    const row = sourceRows.find((item) => item.id === providerId);
    if (row) Object.assign(row, {
      state: result.state, health: result.state,
      is_live: result.is_live === true,
      last_checked_at: result.last_checked_at,
      last_success_at: result.fetched_at || row.last_success_at,
      record_count: result.count, received_count: result.received_count,
      valid_count: result.valid_count, geographic_record_count: result.geographic_record_count,
      latency_ms: result.latency_ms, message: result.detail || "",
      connection_state: result.state,
    });
    const isSuccess = result.state === "online" || result.state === "connected_empty";
    message.textContent = `${result.state} · مستلم ${result.received_count ?? result.count} · صالح ${result.valid_count ?? result.count} · جغرافي ${result.geographic_record_count ?? "غير مثبت"} · ${result.latency_ms ?? "غير متاح"} ms${result.detail ? ` · ${result.detail}` : ""}`;
    message.classList.toggle("error", !isSuccess);
  } catch (error) {
    message.textContent = error.name === "AbortError" ? "انتهت مهلة طلب واجهة المنصة." : `فشل طلب واجهة المنصة: ${error.message}`;
    message.classList.add("error");
  } finally {
    renderSourceCatalog();
    const refreshed = document.querySelector(`[data-source-card="${CSS.escape(providerId)}"] [data-source-refresh]`);
    if (refreshed) { refreshed.disabled = false; refreshed.textContent = "طلب تحديث صريح"; }
    const refreshedCard = document.querySelector(`[data-source-card="${CSS.escape(providerId)}"] [data-source-message]`);
    if (refreshedCard) { refreshedCard.hidden = false; refreshedCard.textContent = message.textContent; refreshedCard.classList.toggle("error", message.classList.contains("error")); }
  }
}
document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("sources-search").addEventListener("input", renderSourceCatalog);
  document.getElementById("sources-filter").addEventListener("change", renderSourceCatalog);
  document.getElementById("sources-reload").addEventListener("click", () => loadSourceCatalog().catch((error) => {
    document.getElementById("sources-page-state").textContent = error.message;
    document.getElementById("sources-feedback").textContent = error.message;
    document.getElementById("sources-feedback").classList.add("error-state");
  }));
  loadSourceCatalog().catch((error) => {
    document.getElementById("sources-page-state").textContent = "تعذر تحميل حالة المصادر";
    document.getElementById("sources-catalog").innerHTML = `<p class="empty-state">${sourceEsc(error.message)}</p>`;
  });
});
