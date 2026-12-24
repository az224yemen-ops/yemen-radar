/* لوحة القيادة — رادار اليمن | YOSIN Ar */
(function () {
  "use strict";
  const YR = window.YR;
  const state = { layers: [], active: {}, map: null, markers: {}, data: null, layerData: {} };

  const SEV_COLOR = { critical: "#ff3b3b", high: "#ffb020", notable: "#00e5ff", info: "#2dff8a" };

  function initMap() {
    state.map = YR.makeMap("map", { center: [15.5, 45.0], zoom: 5, base: "dark" });
    const sel = document.getElementById("basemapSel");
    sel.innerHTML = Object.keys(YR.BASEMAPS).map(k =>
      `<option value="${k}">${YR.BASEMAPS[k].name}</option>`).join("");
    sel.value = "dark";
    YR.bindBasemap(state.map, sel);
    // حدود الأولوية
    L.rectangle([[10, 40], [20, 52]], {
      color: "#00e5ff", weight: 1, dashArray: "4 4", fill: false, opacity: 0.5,
    }).addTo(state.map).bindTooltip("منطقة الأولوية: اليمن والبحر الأحمر");
  }

  async function loadLayers() {
    const d = await YR.api("/api/layers");
    state.layers = d.layers || [];
    state.layers.forEach(l => { state.active[l.id] = l.enabled !== false; });
    renderLayers();
    updateStats();
  }

  function renderLayers() {
    const q = (document.getElementById("layerSearch").value || "").trim().toLowerCase();
    const cat = document.getElementById("layerCategory").value;
    const host = document.getElementById("layerList");
    const list = state.layers.filter(l => {
      if (cat && l.kind !== cat) return false;
      if (q && !(l.ar + " " + l.en + " " + l.id).toLowerCase().includes(q)) return false;
      return true;
    });
    document.getElementById("layerCount").textContent = state.layers.length + " طبقة";
    if (!list.length) { host.innerHTML = '<div class="empty">لا توجد طبقات مطابقة</div>'; return; }
    host.innerHTML = list.map(l => `
      <label class="item" style="display:flex;align-items:flex-start;gap:9px;cursor:pointer">
        <input type="checkbox" data-layer="${YR.esc(l.id)}" ${state.active[l.id] ? "checked" : ""}
               style="width:16px;height:16px;margin-top:2px;flex:0 0 auto;accent-color:#00e5ff">
        <span style="flex:1;min-width:0">
          <span class="item-title" style="display:block">${l.icon || "•"} ${YR.esc(l.ar)}</span>
          <span class="item-meta">
            <span class="tag ${l.kind === "live" ? "green" : l.kind === "hybrid" ? "orange" : l.kind === "base" ? "cyan" : "gray"}">${l.kind === "live" ? "حيّة" : l.kind === "hybrid" ? "هجينة" : l.kind === "base" ? "أساسية" : "مرجعية"}</span>
            <span>${YR.esc(l.source || "")}</span>
          </span>
        </span>
      </label>`).join("");
    host.querySelectorAll("input[data-layer]").forEach(cb => {
      cb.addEventListener("change", () => {
        state.active[cb.dataset.layer] = cb.checked;
        updateStats();
        if (cb.checked) loadLayerData(cb.dataset.layer);
        else clearLayer(cb.dataset.layer);
      });
    });
  }

  function updateStats() {
    const active = state.layers.filter(l => state.active[l.id]);
    document.getElementById("statLayers").textContent = active.length;
    document.getElementById("statLive").textContent = active.filter(l => l.kind === "live" || l.kind === "hybrid").length;
  }

  function clearLayer(id) {
    const m = state.markers[id];
    if (m) { state.map.removeLayer(m); delete state.markers[id]; }
  }

  async function loadLayerData(id) {
    const layer = state.layers.find(l => l.id === id);
    if (!layer) return;
    if (layer.kind === "base") return;
    if (state.layerData[id]) { drawLayer(id, state.layerData[id]); return; }
    try {
      const d = await YR.api(`/api/layers/${encodeURIComponent(id)}/data`);
      state.layerData[id] = d;
      drawLayer(id, d);
    } catch (e) {
      YR.toast(`تعذر تحميل الطبقة ${layer.ar}: ${e.message}`, "err");
    }
  }

  function drawLayer(id, d) {
    clearLayer(id);
    const layer = state.layers.find(l => l.id === id);
    if (!layer || !d || !d.items || !d.items.length) return;
    const color = layer.color || "#00e5ff";
    const group = L.layerGroup();
    d.items.forEach(it => {
      if (it.lat == null || it.lon == null) return;
      const mk = L.circleMarker([it.lat, it.lon], {
        radius: 5, color: color, fillColor: color, fillOpacity: 0.55, weight: 1.5,
      });
      mk.bindPopup(`<b>${YR.esc(it.title || layer.ar)}</b><br>${YR.esc(it.detail || "")}` +
        (it.url ? `<br><a href="${YR.esc(it.url)}" target="_blank" rel="noopener">المصدر ↗</a>` : ""));
      group.addLayer(mk);
    });
    group.addTo(state.map);
    state.markers[id] = group;
  }

  async function loadDashboard() {
    try {
      const [summary, eventRows, newsRows, alertRows, health] = await Promise.all([
        YR.api("/api/dashboard"),
        YR.api("/api/events"),
        YR.api("/api/public/news?limit=50&lang=ar"),
        YR.api("/api/public/alerts"),
        YR.api("/api/sources/health")
      ]);
      const events = (Array.isArray(eventRows) ? eventRows : []).map(e => ({
        ...e,
        lat: e.lat == null && e.latitude == null ? NaN : Number(e.lat ?? e.latitude),
        lon: e.lon == null && e.longitude == null ? NaN : Number(e.lon ?? e.longitude),
        source: e.source || e.source_name || e.ingestion_source || "",
        region: e.region || e.location || e.country || "غير محدد",
        category: e.category || "حدث",
        severity: e.severity || "notable",
        received_at: e.received_at || e.created_at || e.event_at
      }));
      const news = (Array.isArray(newsRows) ? newsRows : []).map(n => ({
        ...n, source: n.source || n.source_name || "", status: n.status || n.workflow_status || "approved"
      }));
      const alerts = Array.isArray(alertRows) ? alertRows : [];
      const sources = (health.sources || []).map(x => ({
        name: x.source || x.name || "مصدر",
        data_type: x.data_type || x.source_type || "رصد مباشر",
        last_status: x.status || "unknown",
        last_success_at: x.observed_at || x.fetched_at,
        last_attempt_at: x.fetched_at,
        last_count: x.count == null ? "—" : x.count
      }));
      const online = sources.filter(x => ["online", "partial", "connected"].includes(x.last_status)).length;
      const data = {
        counts: {
          events: summary.events ?? events.length,
          news: news.length,
          news_approved: news.length,
          sources_online: online,
          sources: sources.length,
          alerts: alerts.length
        },
        events, news, alerts, sources
      };
      state.data = data;
      renderKpis(data);
      renderEvents(events);
      renderNews(news);
      renderAlerts(alerts);
      renderSources(sources);
      renderUpdateLog(data);
      drawEvents(events);
      YR.setLive(true, "بيانات الخادم");
    } catch (e) {
      YR.setLive(false, "غير متصل");
      YR.toast("تعذر تحميل بيانات الخادم: " + e.message, "err");
    }
  }

  function renderKpis(d) {
    const c = d.counts;
    document.getElementById("kpis").innerHTML = `
      <div class="kpi"><b>${c.events}</b><span>حدث مسجّل</span></div>
      <div class="kpi"><b>${c.news}</b><span>خبر</span></div>
      <div class="kpi ok"><b>${c.news_approved}</b><span>خبر معتمد</span></div>
      <div class="kpi"><b>${c.sources_online}/${c.sources}</b><span>مصدر متصل</span></div>
      <div class="kpi warn"><b>${c.alerts}</b><span>تنبيه نشط</span></div>`;
  }

  function renderEvents(events) {
    const host = document.getElementById("eventList");
    document.getElementById("evMeta").textContent = events.length + " حدث";
    if (!events.length) { host.innerHTML = '<div class="empty">لا توجد أحداث — شغّل الاستيراد من لوحة الإدارة</div>'; return; }
    host.innerHTML = events.slice(0, 60).map(e => `
      <div class="item" data-ev="${e.id}">
        <div class="item-title">${YR.esc(e.title)}</div>
        <div class="item-meta">
          ${YR.severityTag(e.severity)}
          <span class="tag cyan">${YR.esc(e.category)}</span>
          <span>${YR.esc(e.region)}</span>
          <span>${YR.fmtTime(e.received_at)}</span>
        </div>
      </div>`).join("");
    host.querySelectorAll("[data-ev]").forEach(el => {
      el.addEventListener("click", () => {
        const ev = events.find(x => x.id == el.dataset.ev);
        if (ev) { if (Number.isFinite(ev.lat) && Number.isFinite(ev.lon)) state.map.setView([ev.lat, ev.lon], 8); showEventModal(ev); }
      });
    });
  }

  function showEventModal(ev) {
    YR.modal.open(ev.title, `
      <div class="row" style="margin-bottom:10px">
        ${YR.severityTag(ev.severity)}
        <span class="tag cyan">${YR.esc(ev.category)}</span>
        <span class="tag gray">${YR.esc(ev.region)}</span>
      </div>
      <p>${YR.esc(ev.summary || "—")}</p>
      <table style="margin-top:10px">
        <tr><td class="muted">الإحداثيات</td><td class="mono">${Number.isFinite(ev.lat) && Number.isFinite(ev.lon) ? ev.lat.toFixed(4) + ", " + ev.lon.toFixed(4) : "غير متاحة"}</td></tr>
        <tr><td class="muted">المصدر</td><td>${YR.esc(ev.source || "—")}</td></tr>
        <tr><td class="muted">تاريخ النشر</td><td>${YR.fmtTime(ev.published_at)}</td></tr>
        <tr><td class="muted">الاستقبال</td><td>${YR.fmtTime(ev.received_at)}</td></tr>
        <tr><td class="muted">التحقق</td><td>${YR.verifyTag(ev.verification)}</td></tr>
      </table>`,
      ev.url ? `<a class="btn primary" href="${YR.esc(ev.url)}" target="_blank" rel="noopener">فتح المصدر ↗</a>` : "");
  }

  function renderNews(news) {
    const host = document.getElementById("newsList");
    document.getElementById("newsMeta").textContent = news.length + " خبر";
    if (!news.length) { host.innerHTML = '<div class="empty">لا توجد أخبار بعد</div>'; return; }
    host.innerHTML = news.slice(0, 50).map(n => `
      <div class="item">
        <div class="item-title">${YR.esc(n.title)}</div>
        <div class="item-meta">
          ${YR.newsStatusTag(n.status)}
          <span>${YR.esc(n.source || "—")}</span>
          <span>${YR.fmtTime(n.published_at || n.received_at)}</span>
        </div>
      </div>`).join("");
  }

  function renderAlerts(alerts) {
    const host = document.getElementById("alertList");
    document.getElementById("alertMeta").textContent = alerts.length + " تنبيه";
    if (!alerts.length) { host.innerHTML = '<div class="empty">لا توجد تنبيهات نشطة</div>'; return; }
    host.innerHTML = alerts.map(a => `
      <div class="item">
        <div class="item-title">${YR.esc(a.title)}</div>
        <div class="item-meta">${YR.severityTag(a.severity)}<span>${YR.esc(a.region || "")}</span><span>${YR.fmtTime(a.created_at)}</span></div>
      </div>`).join("");
  }

  function renderSources(sources) {
    const host = document.getElementById("srcTable");
    const online = sources.filter(s => s.last_status === "online").length;
    document.getElementById("srcMeta").textContent = `${online}/${sources.length} متصل`;
    host.innerHTML = `<thead><tr><th>المصدر</th><th>النوع</th><th>الحالة</th><th>آخر نجاح</th><th>سجلات</th></tr></thead>
      <tbody>${sources.map(s => `
        <tr>
          <td>${YR.esc(s.name)}</td>
          <td class="muted">${YR.esc(s.data_type)}</td>
          <td>${YR.statusTag(s.last_status)}</td>
          <td class="mono">${YR.fmtTime(s.last_success_at)}</td>
          <td class="mono">${s.last_count}</td>
        </tr>`).join("")}</tbody>`;
  }

  function renderUpdateLog(d) {
    const host = document.getElementById("updateLog");
    const items = [];
    (d.sources || []).forEach(s => {
      if (s.last_attempt_at) items.push({ t: s.last_attempt_at, text: `${s.name} — ${s.last_status}` });
    });
    items.sort((a, b) => new Date(b.t) - new Date(a.t));
    if (!items.length) { host.innerHTML = '<div class="empty">لا توجد تحديثات مسجلة</div>'; return; }
    host.innerHTML = items.slice(0, 20).map(i => `
      <div class="item"><div class="item-title" style="font-size:12px">${YR.esc(i.text)}</div>
      <div class="item-meta"><span>${YR.fmtTime(i.t)}</span></div></div>`).join("");
  }

  function drawEvents(events) {
    if (state.markers.__events) state.map.removeLayer(state.markers.__events);
    const group = L.layerGroup();
    events.forEach(e => {
      if (!Number.isFinite(e.lat) || !Number.isFinite(e.lon)) return;
      const color = SEV_COLOR[e.severity] || "#00e5ff";
      const mk = L.circleMarker([e.lat, e.lon], {
        radius: e.severity === "critical" ? 8 : e.severity === "high" ? 6.5 : 5,
        color: color, fillColor: color, fillOpacity: 0.6, weight: 1.5,
      });
      mk.bindPopup(`<b>${YR.esc(e.title)}</b><br><span style="color:#8ba0ba">${YR.esc(e.category)} · ${YR.esc(e.region)}</span>`);
      mk.on("click", () => showEventModal(e));
      group.addLayer(mk);
    });
    group.addTo(state.map);
    state.markers.__events = group;
    document.getElementById("statEvents").textContent = events.length;
  }

  // ---------- الأحداث ----------
  document.addEventListener("DOMContentLoaded", async () => {
    initMap();
    await loadLayers();
    await loadDashboard();
    // تحميل الطبقات الحيّة النشطة
    state.layers.filter(l => state.active[l.id] && l.kind !== "base").slice(0, 8)
      .forEach(l => loadLayerData(l.id));

    document.getElementById("layerSearch").addEventListener("input", renderLayers);
    document.getElementById("layerCategory").addEventListener("change", renderLayers);
    document.getElementById("btnAllOn").addEventListener("click", () => {
      state.layers.forEach(l => state.active[l.id] = true);
      renderLayers(); updateStats();
      state.layers.filter(l => l.kind !== "base").forEach(l => loadLayerData(l.id));
    });
    document.getElementById("btnAllOff").addEventListener("click", () => {
      state.layers.forEach(l => { if (l.kind !== "base") state.active[l.id] = false; });
      Object.keys(state.markers).forEach(k => { if (k !== "__events") clearLayer(k); });
      renderLayers(); updateStats();
    });
    document.getElementById("btnFocusYemen").addEventListener("click", () => state.map.setView([15.5, 45.0], 6));
    document.getElementById("btnFocusWorld").addEventListener("click", () => state.map.setView([20, 30], 2));
    document.getElementById("btnAllLayers").addEventListener("click", () => {
      document.getElementById("layerPanel").scrollIntoView({ behavior: "smooth" });
    });
    document.getElementById("btnMapRefresh").addEventListener("click", () => {
      state.layerData = {};
      loadDashboard();
      state.layers.filter(l => state.active[l.id] && l.kind !== "base").forEach(l => loadLayerData(l.id));
      YR.toast("تم تحديث الخريطة", "ok");
    });
    document.getElementById("btnLayersToggle").addEventListener("click", () => {
      const p = document.getElementById("layerPanel");
      p.classList.toggle("hidden");
    });
    document.getElementById("btnMapLayers").addEventListener("click", () => {
      document.getElementById("layerPanel").classList.remove("hidden");
      document.getElementById("layerPanel").scrollIntoView({ behavior: "smooth" });
    });
    YR.onRefresh = () => { state.layerData = {}; loadDashboard(); };
  });
})();
