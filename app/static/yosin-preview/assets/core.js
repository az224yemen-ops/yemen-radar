/* رادار اليمن | YOSIN Ar — النواة المشتركة */
(function () {
  "use strict";

  const YR = window.YR = window.YR || {};

  // ---------- أدوات ----------
  YR.esc = function (s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  };

  YR.fmtTime = function (iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (isNaN(d)) return "—";
    const now = Date.now();
    const diff = Math.floor((now - d.getTime()) / 1000);
    if (diff < 60) return "الآن";
    if (diff < 3600) return `قبل ${Math.floor(diff / 60)} د`;
    if (diff < 86400) return `قبل ${Math.floor(diff / 3600)} س`;
    if (diff < 604800) return `قبل ${Math.floor(diff / 86400)} ي`;
    return d.toLocaleDateString("ar-EG", { year: "numeric", month: "short", day: "numeric" });
  };

  YR.fmtNum = function (n, digits) {
    if (n == null || isNaN(n)) return "—";
    return Number(n).toLocaleString("en-US", { maximumFractionDigits: digits == null ? 1 : digits });
  };

  YR.toast = function (msg, kind) {
    const host = document.getElementById("toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast " + (kind || "");
    el.textContent = msg;
    host.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 250); }, 3600);
  };

  // Live-only map adapters; no generated or simulated positions.
  YR.previewLayers = [
    { id: "events", ar: "الأحداث المسجلة", en: "Radar events", kind: "live", enabled: true, source: "قاعدة رادار اليمن", color: "#ff3b3b" },
    { id: "aircraft", ar: "حركة الطيران", en: "ADS-B aircraft", kind: "live", enabled: false, source: "ADSB.lol / OpenSky", color: "#00e5ff" },
    { id: "ais", ar: "السفن AIS", en: "Open Waters AIS", kind: "live", enabled: false, source: "Open Waters AIS", color: "#38bdf8" },
    { id: "earth", ar: "الأحداث الطبيعية", en: "NASA EONET", kind: "live", enabled: false, source: "NASA EONET", color: "#2dff8a" },
    { id: "cameras", ar: "الكاميرات العامة", en: "OpenEye public cameras", kind: "live", enabled: false, source: "OpenEye", color: "#a855f7" }
  ];

  async function fetchJson(url, opts) {
    const res = await fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store" }, opts || {}));
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      const msg = (data && (data.detail || data.error)) || ("HTTP " + res.status);
      const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      err.status = res.status;
      throw err;
    }
    return data;
  }

  YR.api = async function (url, opts) {
    if (url === "/api/layers") return { layers: YR.previewLayers };
    const match = url.match(/^\/api\/layers\/([^/]+)\/data$/);
    if (match) {
      const id = decodeURIComponent(match[1]);
      if (id === "events") {
        const d = await fetchJson("/api/geojson", opts);
        return { items: (d.features || []).map(f => {
          const p = f.properties || {}, xy = (f.geometry || {}).coordinates || [];
          return { id: p.id, title: p.title, detail: p.summary || p.location || p.country || "", lat: Number(p.latitude ?? xy[1]), lon: Number(p.longitude ?? xy[0]), url: p.source_url };
        }).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)) };
      }
      if (id === "aircraft") {
        const d = await fetchJson("/api/live/aircraft?lat=15.5&lon=45&radius=250", opts);
        return { items: (d.states || []).map(a => ({ title: a[1] || a[0] || "Aircraft", detail: [a[2], a[3] ? "ارتفاع " + a[3] : ""].filter(Boolean).join(" · "), lon: Number(a[5]), lat: Number(a[6]), source: d.source })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), status: d.status, source: d.source, notice: d.notice };
      }
      if (id === "ais") {
        const d = await fetchJson("/api/live/ais/openwaters/regions?area=all", opts);
        return { items: (d.vessels || []).map(v => ({
          title: v.name || ("MMSI " + (v.mmsi || "غير معروف")),
          detail: [v.region, v.speed_knots != null ? v.speed_knots + " عقدة" : "", v.course_degrees != null ? "اتجاه " + v.course_degrees + "°" : ""].filter(Boolean).join(" · "),
          lat: Number(v.latitude), lon: Number(v.longitude), source: v.source
        })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), status: d.status, source: d.source, notice: d.notice };
      }
      if (id === "earth") {
        const d = await fetchJson("/api/live/earth-events", opts);
        return { items: (d.events || []).map(e => ({ title: e.title, detail: e.category, lat: Number(e.latitude), lon: Number(e.longitude), url: e.url || e.source_url })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), source: d.source, fetched_at: d.fetched_at, stale: d.stale };
      }
      if (id === "cameras") {
        const d = await fetchJson("/api/live/cameras", opts);
        return { items: (d.items || []).map(x => ({ title: x.name || x.title || "Camera", detail: x.location || x.source || "", lat: Number(x.latitude ?? x.lat), lon: Number(x.longitude ?? x.lon), url: x.url })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), source: d.source };
      }
      throw new Error("هذه الطبقة غير موصولة بمصدر بيانات في الخادم");
    }
    return fetchJson(url, opts);
  };

  // ---------- Modal ----------
  YR.modal = {
    open(title, bodyHtml, footHtml) {
      document.getElementById("modalTitle").textContent = title;
      document.getElementById("modalBody").innerHTML = bodyHtml;
      document.getElementById("modalFoot").innerHTML = footHtml || "";
      document.getElementById("modalBack").classList.add("open");
    },
    close() { document.getElementById("modalBack").classList.remove("open"); },
  };

  // ---------- التنبيهات ----------
  YR.severityTag = function (sev) {
    const map = { critical: ["red", "حرج"], high: ["orange", "مرتفع"], notable: ["cyan", "ملحوظ"], info: ["gray", "معلومة"] };
    const m = map[sev] || ["gray", sev || "—"];
    return `<span class="tag ${m[0]}">${m[1]}</span>`;
  };

  YR.statusTag = function (st) {
    const map = {
      online: ["green", "متصل"], connected_no_data: ["cyan", "متصل دون بيانات"],
      connected_no_recent_positions: ["cyan", "متصل دون بيانات حديثة"],
      limited: ["orange", "محدود"], rate_limited: ["orange", "محدود (429)"],
      requires_key: ["purple", "يتطلب مفتاح"], error: ["red", "خطأ"],
      offline: ["red", "غير متاح"], unknown: ["gray", "غير معروف"],
      cached: ["gray", "مخزّن مؤقتاً"], blocked: ["red", "محظور"],
    };
    const m = map[st] || ["gray", st || "—"];
    return `<span class="tag ${m[0]}">${m[1]}</span>`;
  };

  YR.newsStatusTag = function (st) {
    const map = { raw: ["gray", "أولي"], reviewed: ["cyan", "مراجَع"], approved: ["green", "معتمد"], rejected: ["red", "مرفوض"] };
    const m = map[st] || ["gray", st || "—"];
    return `<span class="tag ${m[0]}">${m[1]}</span>`;
  };

  YR.verifyTag = function (v) {
    const map = { unverified: ["gray", "غير محقق"], single_source: ["orange", "مصدر واحد"], corroborated: ["green", "مؤكد بمصادر"], disputed: ["red", "متنازع عليه"] };
    const m = map[v] || ["gray", v || "—"];
    return `<span class="tag ${m[0]}">${m[1]}</span>`;
  };

  // ---------- الخرائط ----------
  YR.BASEMAPS = {
    dark: {
      name: "داكن", url: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      attr: "© Esri — Dark Gray Canvas", max: 16,
      labels: "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
    },
    street: {
      name: "شوارع", url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      attr: "© OpenStreetMap contributors", max: 19,
    },
    osm: {
      name: "OpenStreetMap", url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
      attr: "© OpenStreetMap contributors", max: 19,
    },
    satellite: {
      name: "أقمار صناعية", url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      attr: "© Esri World Imagery", max: 18,
    },
    hybrid: {
      name: "هجين", url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      attr: "© Esri World Imagery", max: 18,
      labels: "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
    },
    terrain: {
      name: "تضاريس", url: "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
      attr: "© OpenTopoMap (CC-BY-SA)", max: 17,
    },
    imagery: {
      name: "NASA GIBS", url: "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg",
      attr: "© NASA GIBS", max: 8,
    },
  };

  YR.makeMap = function (elId, opts) {
    opts = opts || {};
    const map = L.map(elId, {
      center: opts.center || [15.5, 45.0],
      zoom: opts.zoom || 5,
      minZoom: 2, maxZoom: 18,
      zoomControl: true,
      worldCopyJump: true,
      attributionControl: true,
    });
    const base = YR.BASEMAPS[opts.base || "dark"] || YR.BASEMAPS.dark;
    const layer = L.tileLayer(base.url, { attribution: base.attr, maxZoom: base.max, maxNativeZoom: base.max }).addTo(map);
    map._baseLayer = layer;
    map._baseKey = opts.base || "dark";
    return map;
  };

  YR.setBasemap = function (map, key) {
    const base = YR.BASEMAPS[key];
    if (!base) return;
    if (map._baseLayer) map.removeLayer(map._baseLayer);
    if (map._labelLayer) { map.removeLayer(map._labelLayer); map._labelLayer = null; }
    map._baseLayer = L.tileLayer(base.url, { attribution: base.attr, maxZoom: base.max, maxNativeZoom: base.max }).addTo(map);
    if (base.labels) {
      map._labelLayer = L.tileLayer(base.labels, { maxZoom: 19, opacity: 0.85 }).addTo(map);
    }
    map._baseKey = key;
  };

  YR.basemapSelect = function (map, current) {
    const keys = Object.keys(YR.BASEMAPS);
    return `<select id="basemapSel" title="الخلفية">` +
      keys.map(k => `<option value="${k}" ${k === (current || "dark") ? "selected" : ""}>${YR.BASEMAPS[k].name}</option>`).join("") +
      `</select>`;
  };

  YR.bindBasemap = function (map, sel) {
    if (!sel) return;
    sel.addEventListener("change", () => YR.setBasemap(map, sel.value));
  };

  // ---------- الترويسة ----------
  document.addEventListener("DOMContentLoaded", function () {
    const mt = document.getElementById("menuToggle");
    const nav = document.getElementById("mainNav");
    if (mt && nav) mt.addEventListener("click", () => nav.classList.toggle("open"));
    const mc = document.getElementById("modalClose");
    if (mc) mc.addEventListener("click", YR.modal.close);
    const mb = document.getElementById("modalBack");
    if (mb) mb.addEventListener("click", (e) => { if (e.target === mb) YR.modal.close(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") YR.modal.close(); });

    const br = document.getElementById("btnRefresh");
    if (br) br.addEventListener("click", () => {
      if (typeof YR.onRefresh === "function") YR.onRefresh();
      else location.reload();
    });

    // شريط الأخبار
    YR.loadTicker();
  });

  YR.loadTicker = async function () {
    const track = document.getElementById("tickerTrack");
    if (!track) return;
    try {
      const d = await YR.api("/api/dashboard");
      const items = [];
      (d.ticker || []).forEach(t => items.push({ text: t.text, tag: "عاجل" }));
      (d.events || []).slice(0, 12).forEach(e => items.push({ text: e.title, tag: e.category }));
      if (!items.length) return;
      const html = items.map(i =>
        `<span class="ticker-item"><b>${YR.esc(i.tag)}</b> ${YR.esc(i.text)}</span>`
      ).join("");
      track.innerHTML = html + html;
    } catch (e) { /* تجاهل */ }
  };

  // ---------- حالة الاتصال ----------
  YR.setLive = function (ok, text) {
    const dot = document.getElementById("liveDot");
    const txt = document.getElementById("liveText");
    if (dot) dot.className = "dot" + (ok ? "" : " err");
    if (txt && text) txt.textContent = text;
  };
})();

/* ---- Static preview API shim: reads snapshot JSON from ./data ---- */
(function(){
  const YR = window.YR;
  const cache = {};
  async function loadJson(p){
    if (cache[p]) return cache[p];
    const r = await fetch((window.YR_BASE||"")+p, {cache:"no-store"});
    if (!r.ok) throw new Error("HTTP " + r.status);
    const j = await r.json();
    cache[p] = j;
    return j;
  }
  function filterList(arr, q){
    let out = arr.slice();
    if (q.get("status")) out = out.filter(x => x.status === q.get("status"));
    if (q.get("category")) out = out.filter(x => x.category === q.get("category"));
    if (q.get("region")) out = out.filter(x => x.region === q.get("region"));
    if (q.get("q")) {
      const s = q.get("q").toLowerCase();
      out = out.filter(x => ((x.title||"")+" "+(x.summary||"")+" "+(x.source||"")).toLowerCase().includes(s));
    }
    const lim = parseInt(q.get("limit") || "0", 10);
    if (lim > 0) out = out.slice(0, lim);
    return out;
  }

// This package is a read-only snapshot preview, not the production live API.
YR.setLive = function () {
  const dot = document.getElementById("liveDot");
  const txt = document.getElementById("liveText");
  if (dot) dot.className = "dot err";
  if (txt) txt.textContent = "معاينة ثابتة";
};
document.addEventListener("DOMContentLoaded", function () {
  if (document.querySelector(".preview-snapshot-notice")) return;
  const n = document.createElement("div");
  n.className = "preview-snapshot-notice";
  n.setAttribute("role", "note");
  n.textContent = "معاينة ثابتة للقراءة فقط — البيانات المرفقة لقطة مجمعة بتاريخ 23 ديسمبر 2026 وليست بثاً حياً. لوحة الإدارة الحقيقية متاحة عبر /admin.";
  n.style.cssText = "margin:10px auto;max-width:1600px;padding:10px 14px;border:1px solid #9a6b22;border-radius:10px;background:#241b0d;color:#ffd28a;font:13px/1.7 system-ui";
  document.body.prepend(n);
});

  YR.api = async function(url){
    const u = new URL(url, location.href);
    const path = u.pathname;
    const q = u.searchParams;
    if (path === "/api/dashboard") return loadJson("data/dashboard.json");
    if (path === "/api/layers") return loadJson("data/layers.json");
    if (path === "/api/sources") return loadJson("data/sources.json");
    if (path === "/api/crises") return loadJson("data/crises.json");
    if (path === "/api/chokepoints") return loadJson("data/chokepoints.json");
    if (path === "/api/alerts") return loadJson("data/alerts.json");
    if (path === "/api/news") {
      const d = await loadJson("data/news.json");
      const list = filterList(d.news || [], q);
      return {total: list.length, count: list.length, news: list};
    }
    if (path === "/api/events") {
      const d = await loadJson("data/events.json");
      const list = filterList(d.events || [], q);
      return {total: list.length, count: list.length, events: list};
    }
    let m = path.match(/^\/api\/layers\/([^/]+)\/data$/);
    if (m) return loadJson("data/layers/" + decodeURIComponent(m[1]) + ".json");
    m = path.match(/^\/api\/live\/([a-z]+)$/);
    if (m) return loadJson("data/live_" + m[1] + ".json");
    throw new Error("غير متاح في المعاينة الثابتة: " + path);
  };
})();
