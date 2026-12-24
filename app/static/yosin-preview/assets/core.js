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
  let layerCataloguePromise = null;
  async function layerCatalogue() {
    if (!layerCataloguePromise) layerCataloguePromise = fetch((window.YR_BASE || "/preview/") + "data/layers.json", {cache:"no-store"}).then(r => {
      if (!r.ok) throw new Error("تعذر تحميل دليل الطبقات"); return r.json();
    }).then(d => {
      const base = new Set(["terrain","satellite","daynight"]);
      const live = new Set(["flights","milactivity","ships","natural","fires","cameras","orbital"]);
      const hybrid = new Set(["hotspots","conflict","protests","missiles","drones","yemenalerts"]);
      const names = {
        hotspots:"أحداث المرصد — مطابقة نصية، وليس GDELT",
        conflict:"أحداث المرصد — مطابقة نصية أولية",
        protests:"أحداث المرصد — مطابقة نصية أولية",
        missiles:"أحداث المرصد — مطابقة نصية أولية",
        drones:"أحداث المرصد — مطابقة نصية أولية",
        yemenalerts:"أحداث المرصد — مطابقة نصية أولية",
        orbital:"تتبع ISS فقط — لا توجد تغذية TLE كاملة",
        natural:"NASA EONET — أحداث طبيعية، وليس USGS",
        cameras:"OpenEye — وفق توفر الكتالوج العام"
      };
      YR.previewLayers = (d.layers || []).map(x => ({
        ...x,
        kind: base.has(x.id) ? "base" : live.has(x.id) ? "live" : hybrid.has(x.id) ? "hybrid" : "reference",
        enabled: x.id === "hotspots",
        source: names[x.id] || (base.has(x.id) ? x.source : live.has(x.id) ? x.source : "ملف مرجعي محفوظ — لا يوجد موصل حي موثق")
      }));
      return YR.previewLayers;
    }).catch(() => YR.previewLayers);
    return layerCataloguePromise;
  }
  async function loadReferenceLayer(id, layer, opts) {
    const path = (window.YR_BASE || "/preview/") + "data/layers/" + encodeURIComponent(id) + ".json";
    const data = await fetchJson(path, opts);
    if (data.status && data.status !== "online") {
      return {items:[],source:data.source || layer.source,status:"offline",
        notice:data.note || "لم ينجح آخر جلب لهذا المصدر؛ لم تُعرض بيانات قديمة على أنها حية."};
    }
    const items = (Array.isArray(data.items) ? data.items : []).map(x => ({
      title:x.title || x.name || x.country || x.id || layer.ar,
      detail:x.detail || (x.value != null ? String(x.value) : x.year ? "السنة "+x.year : ""),
      lat:coord(x.lat ?? x.latitude), lon:coord(x.lon ?? x.longitude),
      source:data.source || layer.source, url:x.url || x.source_url
    }));
    const coords = items.filter(x => Number.isFinite(x.lat) && Number.isFinite(x.lon));
    return {items:coords,source:data.source || layer.source,status:"reference",
      notice:"بيانات مرجعية محفوظة في الحزمة وليست بثاً آنياً. وقت الملف: "+(data.updated_at || "غير محدد")+
        (items.length && !coords.length ? "؛ عناصر هذه الطبقة لا تتضمن إحداثيات قابلة للرسم." : "")};
  }
  YR.api = async function (url, opts) {
    if (url === "/api/layers") return {layers:await layerCatalogue()};
    const match=url.match(/^\\/api\\/layers\\/([^/]+)\\/data$/);
    if (match) {
      const id=decodeURIComponent(match[1]);
      const layer=(await layerCatalogue()).find(x=>x.id===id)||{};
      if (id==="events" || id==="hotspots") {
        const d=await fetchJson("/api/geojson",opts);
        return {items:(d.features||[]).map(f=>{const p=f.properties||{},xy=(f.geometry||{}).coordinates||[];
          return {id:p.id,title:p.title||"حدث مرصود",detail:p.summary||p.location||p.country||"",lat:coord(p.latitude??xy[1]),lon:coord(p.longitude??xy[0]),url:p.source_url};})
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),source:"قاعدة أحداث المرصد",status:"online"};
      }
      if (["conflict","protests","missiles","drones","yemenalerts","yemen_priority"].includes(id)) {
        const d=await fetchJson("/api/geojson",opts);
        const terms={conflict:["نزاع","اشتباك","قتال","هجوم","غارة","conflict","clash","attack"],
          protests:["احتجاج","تظاهر","protest"],missiles:["صاروخ","صواريخ","missile"],drones:["مسيّرة","مسيرة","drone","uav"],
          yemenalerts:["اليمن","yemen","باب المندب","البحر الأحمر","عدن"],yemen_priority:["اليمن","yemen","صنعاء","عدن","مأرب","تعز","الحديدة","صعدة"]};
        const rows=(d.features||[]).map(f=>{const p=f.properties||{},xy=(f.geometry||{}).coordinates||[];
          return {title:p.title||"حدث مرصود",detail:p.summary||p.location||p.country||"",category:p.category||"",country:p.country||"",location:p.location||"",
            lat:coord(p.latitude??xy[1]),lon:coord(p.longitude??xy[0]),url:p.source_url};})
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon));
        const words=terms[id]||terms.yemen_priority;
        const items=rows.filter(x=>words.some(w=>(x.title+" "+x.detail+" "+x.category+" "+x.country+" "+x.location).toLowerCase().includes(w.toLowerCase())));
        return {items,source:"أحداث المرصد — مطابقة نصية أولية",status:"partial",notice:"هذه مطابقة نصية وليست تصنيفاً مستقلاً أو تأكيداً للحدث."};
      }
      if (id==="flights" || id==="aircraft") {
        const d=await fetchJson("/api/live/aircraft?lat=15.5&lon=45&radius=250",opts);
        return {items:(d.states||[]).map(a=>({title:a[1]||a[0]||"طائرة مرصودة",detail:[a[2],a[7]!=null?"ارتفاع "+Math.round(Number(a[7]))+" م":""].filter(Boolean).join(" · "),lon:coord(a[5]),lat:coord(a[6]),source:d.source}))
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),source:d.source,status:d.status,notice:d.notice};
      }
      if (id==="milactivity") {
        const d=await fetchJson("/api/live/military",opts);
        return {items:(d.ac||[]).map(a=>({title:a.flight||a.r||a.hex||"طائرة عسكرية مرصودة",detail:[a.t,a.alt_baro,a.gs].filter(Boolean).join(" · "),lat:coord(a.lat),lon:coord(a.lon),source:d.source}))
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),source:d.source,status:d.status,notice:d.notice};
      }
      if (id==="ships" || id==="ais") {
        const d=await fetchJson("/api/live/ais/openwaters/regions?area=all",opts);
        return {items:(d.vessels||[]).map(v=>({title:v.name||("MMSI "+(v.mmsi||"غير معروف")),
          detail:[v.region,v.speed_knots!=null?v.speed_knots+" عقدة":"",v.course_degrees!=null?"اتجاه "+v.course_degrees+"°":""].filter(Boolean).join(" · "),
          lat:coord(v.latitude),lon:coord(v.longitude),source:v.source})).filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),
          source:d.source,status:d.status,notice:d.notice};
      }
      if (id==="natural" || id==="fires" || id==="earth") {
        const d=await fetchJson("/api/live/earth-events",opts);let rows=d.events||[];
        if(id==="fires")rows=rows.filter(x=>/fire|wildfire|حريق|حرائق/i.test(x.category||""));
        return {items:rows.map(x=>({title:x.title,detail:x.category,lat:coord(x.latitude),lon:coord(x.longitude),url:x.url||x.source_url}))
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),source:d.source,status:d.stale?"stale":"online",notice:d.stale?"بيانات مخزنة مؤقتاً؛ تحقق من وقت آخر تحديث.":""};
      }
      if (id==="cameras") {
        const d=await fetchJson("/api/live/cameras",opts);
        return {items:(d.items||[]).map(x=>({title:x.title||"كاميرا عامة",detail:x.category||x.source||"",lat:coord(x.lat),lon:coord(x.lon),url:x.url}))
          .filter(x=>Number.isFinite(x.lat)&&Number.isFinite(x.lon)),source:d.source,status:d.cached?"stale":"online",notice:d.notice};
      }
      if (id==="orbital") {
        const d=await fetchJson("/api/orbital/iss",opts);
        return {items:[{title:"محطة الفضاء الدولية ISS",detail:"ارتفاع "+Math.round(Number(d.altitude))+" كم · سرعة "+Math.round(Number(d.velocity))+" كم/س",lat:coord(d.latitude),lon:coord(d.longitude)}],
          source:"Where the ISS at?",status:d.stale?"stale":"online",notice:"الموصل الحالي يعرض ISS فقط؛ لا يغطي جميع الأقمار الصناعية."};
      }
      if (layer.kind==="reference") return loadReferenceLayer(id,layer,opts);
      throw new Error("لا يوجد موصل حي موثق لهذه الطبقة؛ لم تُعرض نقاط تقديرية.");
    }
    if (url.startsWith("/api/events?")) {
      const rows=await fetchJson("/api/events",opts),params=new URLSearchParams(url.split("?")[1]||"");
      let items=Array.isArray(rows)?rows:[],region=(params.get("region")||"").toLowerCase();
      if(region)items=items.filter(x=>[x.title,x.summary,x.country,x.location].join(" ").toLowerCase().includes(region));
      const limit=Math.max(1,Math.min(500,Number(params.get("limit")||100)));
      return {events:items.slice(0,limit),count:items.length};
    }
    if (url.startsWith("/api/news?")) {
      const params=new URLSearchParams(url.split("?")[1]||"");
      const rows=await fetchJson("/api/public/news?limit=100&lang=all"+(params.get("region")?"&region="+encodeURIComponent(params.get("region")):""),opts);
      const q=(params.get("q")||"").toLowerCase(),cat=params.get("category")||"";
      const items=rows.filter(x=>(!q||[x.title,x.summary,x.source_name,x.country,x.location].join(" ").toLowerCase().includes(q))&&(!cat||x.category===cat));
      return {news:items,total:items.length};
    }
    if (url==="/api/crises") return fetch((window.YR_BASE||"/preview/")+"data/crises.json",{cache:"no-store"}).then(r=>{if(!r.ok)throw Error("تعذر تحميل ملفات الأزمات");return r.json();});
    if (url==="/api/chokepoints") return fetch((window.YR_BASE||"/preview/")+"data/chokepoints.json",{cache:"no-store"}).then(r=>{if(!r.ok)throw Error("تعذر تحميل مرجع الممرات");return r.json();});
    if (url==="/api/alerts") return {alerts:await fetchJson("/api/public/alerts",opts)};
    if (url==="/api/sources") {
      const d=await fetchJson("/api/sources/health",opts);
      return {count:(d.sources||[]).length,sources:(d.sources||[]).map(x=>({name:x.source,url:x.source_url,data_type:"حالة اتصال المصدر",last_status:x.status,last_success_at:x.fetched_at,last_count:x.count,last_geo_count:"—",total_errors:"—",rate_limit_note:x.detail,refresh_seconds:x.max_age_seconds}))};
    }
    return fetchJson(url,opts);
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
      online: ["green", "متصل"], partial: ["orange", "مطابقة نصية"], stale: ["orange", "متأخر"], reference: ["gray", "مرجعي"], connected_no_data: ["cyan", "متصل دون بيانات"],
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
