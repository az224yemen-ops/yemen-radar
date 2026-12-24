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

  function coord(value) {
    if (value === null || value === undefined || value === "") return NaN;
    const n = Number(value);
    return Number.isFinite(n) ? n : NaN;
  }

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

  let layerCataloguePromise = null;
  async function layerCatalogue() {
    if (!layerCataloguePromise) layerCataloguePromise = fetch((window.YR_BASE || "/preview/") + "data/layers.json", {cache:"no-store"}).then(r => { if (!r.ok) throw new Error("تعذر تحميل دليل الطبقات"); return r.json(); }).then(d => {
      const base = new Set(["terrain","satellite"]), live = new Set(["flights","milactivity","ships","natural","fires","cameras","orbital"]), hybrid = new Set(["hotspots","conflict","protests","missiles","drones","yemenalerts","yemen_priority"]);
      YR.previewLayers = (d.layers || []).map(x => ({...x, kind: base.has(x.id) ? "base" : live.has(x.id) ? "live" : hybrid.has(x.id) ? "hybrid" : "reference", enabled: x.id === "hotspots"})); return YR.previewLayers;
    }).catch(() => YR.previewLayers);
    return layerCataloguePromise;
  }
  YR.api = async function (url, opts) {
    if (url === "/api/layers") return { layers: await layerCatalogue() };
    const match = url.match(/^\/api\/layers\/([^/]+)\/data$/);
    if (match) {
      const id = decodeURIComponent(match[1]);
      if (id === "events") {
        const d = await fetchJson("/api/geojson", opts);
        return { items: (d.features || []).map(f => {
          const p = f.properties || {}, xy = (f.geometry || {}).coordinates || [];
          return { id: p.id, title: p.title, detail: p.summary || p.location || p.country || "", lat: coord(p.latitude ?? xy[1]), lon: coord(p.longitude ?? xy[0]), url: p.source_url };
        }).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)) };
      }
      if (id === "aircraft") {
        const d = await fetchJson("/api/live/aircraft?lat=15.5&lon=45&radius=250", opts);
        return { items: (d.states || []).map(a => ({ title: a[1] || a[0] || "Aircraft", detail: [a[2], a[3] ? "ارتفاع " + a[3] : ""].filter(Boolean).join(" · "), lon: coord(a[5]), lat: coord(a[6]), source: d.source })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), status: d.status, source: d.source, notice: d.notice };
      }
      if (id === "ais") {
        const d = await fetchJson("/api/live/ais/openwaters/regions?area=all", opts);
        return { items: (d.vessels || []).map(v => ({
          title: v.name || ("MMSI " + (v.mmsi || "غير معروف")),
          detail: [v.region, v.speed_knots != null ? v.speed_knots + " عقدة" : "", v.course_degrees != null ? "اتجاه " + v.course_degrees + "°" : ""].filter(Boolean).join(" · "),
          lat: coord(v.latitude), lon: coord(v.longitude), source: v.source
        })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), status: d.status, source: d.source, notice: d.notice };
      }
      if (id === "earth") {
        const d = await fetchJson("/api/live/earth-events", opts);
        return { items: (d.events || []).map(e => ({ title: e.title, detail: e.category, lat: coord(e.latitude), lon: coord(e.longitude), url: e.url || e.source_url })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), source: d.source, fetched_at: d.fetched_at, stale: d.stale };
      }
      if (id === "cameras") {
        const d = await fetchJson("/api/live/cameras", opts);
        return { items: (d.items || []).map(x => ({ title: x.name || x.title || "Camera", detail: x.location || x.source || "", lat: coord(x.latitude ?? x.lat), lon: coord(x.longitude ?? x.lon), url: x.url })).filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon)), source: d.source };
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
      (d.latest || []).slice(0, 12).forEach(e => items.push({ text: e.title, tag: e.category }));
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
