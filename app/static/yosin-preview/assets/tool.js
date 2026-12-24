/* صفحة الأداة — رادار اليمن | YOSIN Ar */
(function () {
  "use strict";
  const YR = window.YR;
  const slug = window.TOOL_SLUG;
  let map = null;

  const CONFIG = {
    aircraft: { api: "/api/live/aircraft", listKey: "aircraft", title: "الطائرات", color: "#00e5ff" },
    military: { api: "/api/live/military", listKey: "aircraft", title: "الطائرات العسكرية", color: "#ff3b3b" },
    ais: { api: "/api/live/ais", listKey: "vessels", title: "السفن", color: "#2dff8a" },
    satellites: { api: "/api/live/satellites", listKey: null, title: "الأقمار الصناعية", color: "#a855f7" },
    earthquakes: { api: "/api/live/earthquakes", listKey: "events", title: "الزلازل", color: "#ffb020" },
    weather: { api: "/api/live/weather", listKey: "items", title: "الطقس", color: "#00e5ff" },
    cameras: { api: "/api/live/cameras", listKey: "cameras", title: "الكاميرات", color: "#a855f7" },
    cyber: { api: "/api/live/cyber", listKey: "items", title: "الثغرات", color: "#ff3b3b" },
    energy: { api: "/api/live/energy", listKey: null, title: "الطاقة", color: "#ffb020" },
    markets: { api: "/api/live/markets", listKey: null, title: "الأسواق", color: "#2dff8a" },
    conflicts: { api: "/api/events", listKey: "events", title: "الأحداث", color: "#ff3b3b" },
    chokepoints: { api: "/api/chokepoints", listKey: "chokepoints", title: "الممرات", color: "#00e5ff" },
  };

  function initMap() {
    map = YR.makeMap("toolMap", { center: [15.5, 45.0], zoom: 5, base: "dark" });
    const sel = document.createElement("select");
    sel.id = "basemapSel";
    sel.innerHTML = Object.keys(YR.BASEMAPS).map(k => `<option value="${k}">${YR.BASEMAPS[k].name}</option>`).join("");
    sel.style.cssText = "position:absolute;top:10px;inset-inline-start:10px;z-index:600;width:auto";
    document.getElementById("toolMap").appendChild(sel);
    YR.bindBasemap(map, sel);
  }

  function notice(html, kind) {
    document.getElementById("toolNotice").innerHTML = html ? `<div class="notice ${kind || ""}">${html}</div>` : "";
  }

  function renderList(items, cfg) {
    const host = document.getElementById("toolList");
    document.getElementById("dataMeta").textContent = items.length + " عنصر";
    if (!items.length) { host.innerHTML = '<div class="empty">لا توجد بيانات متاحة حالياً</div>'; return; }
    host.innerHTML = items.slice(0, 200).map((it, i) => `
      <div class="item" data-idx="${i}">
        <div class="item-title">${YR.esc(it.title || it.name || it.callsign || it.cveID || it.cve || "—")}</div>
        <div class="item-meta">${YR.esc(it.detail || it.summary || it.source || it.category || "")}</div>
      </div>`).join("");
    host.querySelectorAll("[data-idx]").forEach(el => {
      el.addEventListener("click", () => {
        const it = items[+el.dataset.idx];
        if (it.lat != null && it.lon != null) map.setView([it.lat, it.lon], 9);
        YR.modal.open(it.title || it.name || "تفاصيل", `<pre class="mono small" style="white-space:pre-wrap">${YR.esc(JSON.stringify(it, null, 2))}</pre>`);
      });
    });
  }

  function renderTable(items, cfg) {
    const host = document.getElementById("toolTable");
    if (!items.length) { host.innerHTML = '<tbody><tr><td class="empty">لا توجد بيانات</td></tr></tbody>'; return; }
    const keys = Object.keys(items[0]).filter(k => !["raw", "meta"].includes(k)).slice(0, 8);
    host.innerHTML = `<thead><tr>${keys.map(k => `<th>${YR.esc(k)}</th>`).join("")}</tr></thead>
      <tbody>${items.slice(0, 100).map(it => `<tr>${keys.map(k => {
        let v = it[k];
        if (v && typeof v === "object") v = JSON.stringify(v);
        return `<td class="mono">${YR.esc(v == null ? "—" : String(v).slice(0, 120))}</td>`;
      }).join("")}</tr>`).join("")}</tbody>`;
  }

  function drawMarkers(items, color) {
    if (map._markers) map.removeLayer(map._markers);
    const g = L.layerGroup();
    let n = 0;
    items.forEach(it => {
      if (it.lat == null || it.lon == null) return;
      const mk = L.circleMarker([it.lat, it.lon], {
        radius: 5, color: color, fillColor: color, fillOpacity: 0.6, weight: 1.5,
      });
      mk.bindPopup(`<b>${YR.esc(it.title || it.name || it.callsign || "—")}</b><br>${YR.esc(it.detail || it.summary || "")}`);
      g.addLayer(mk); n++;
    });
    g.addTo(map);
    map._markers = g;
    document.getElementById("mapMeta").textContent = n + " نقطة";
  }

  async function load() {
    const cfg = CONFIG[slug];
    if (!cfg) return;
    try {
      const d = await YR.api(cfg.api);
      if (d.error) notice(`خطأ في المصدر: ${YR.esc(d.error)}`, "err");
      else if (d.notice) notice(YR.esc(d.notice), "info");
      else notice("");

      if (slug === "satellites") {
        const iss = d.iss;
        const items = [];
        if (iss) items.push({ title: "ISS (ZARYA)", detail: `${iss.altitude_km} كم · ${iss.velocity_kmh} كم/س`, lat: iss.lat, lon: iss.lon });
        (d.tle || []).slice(0, 100).forEach(t => items.push({ title: t.name, detail: `NORAD ${t.norad_id} · ميل ${t.inclination}°` }));
        renderList(items, cfg);
        renderTable(items, cfg);
        drawMarkers(items, cfg.color);
        return;
      }
      if (slug === "energy" || slug === "markets") {
        const items = [];
        if (d.benchmarks) d.benchmarks.forEach(b => items.push({ title: b.name, detail: `${b.unit} — ${b.status}` }));
        if (d.chokepoints) d.chokepoints.forEach(c => items.push({ title: c.name, detail: `${c.daily_flow_mbd} مليون برميل/يوم — ${c.note}` }));
        if (d.fx && d.fx.rates) d.fx.rates.forEach(r => items.push({ title: `USD/${r.quote}`, detail: r.rate }));
        renderList(items, cfg);
        renderTable(items, cfg);
        drawMarkers([], cfg.color);
        return;
      }
      const items = (d[cfg.listKey] || []).map(x => ({
        ...x,
        title: x.title || x.name || x.callsign || x.cveID || x.cve || x.id,
        detail: x.detail || x.summary || x.source || x.category || "",
      }));
      if (!items.length && !d.error) {
        notice(`لا توجد بيانات حالياً من ${YR.esc(d.source || "المصدر")} — لم تُعرض أي نقاط تقديرية.` +
          (d.notice ? " " + YR.esc(d.notice) : ""), "info");
      }
      renderList(items, cfg);
      renderTable(items, cfg);
      drawMarkers(items, cfg.color);
    } catch (e) {
      notice(`تعذر تحميل البيانات: ${YR.esc(e.message)}`, "err");
      document.getElementById("toolList").innerHTML = '<div class="empty">خطأ في التحميل</div>';
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    initMap();
    load();
    document.getElementById("btnToolRefresh").addEventListener("click", load);
    YR.onRefresh = load;
  });
})();
