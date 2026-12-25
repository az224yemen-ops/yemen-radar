/* رادار اليمن | YOSIN Ar — Yemen Geopolitical Intelligence Radar — app.js v2
   All 47 layers wired to real sources. Live fetchers use public CORS APIs.
   Layers without a free live API are labelled "مرجعي" (reference) in the UI. */
(function () {
  "use strict";

  var LAYERS = window.YOGI.LAYERS;
  var D = window.YOGI.DATA;
  var S = window.YOGI.SOURCES;

  var state = {
    lang: "ar",
    active: {},
    markers: {},
    events: [],
    live: {},
    feeds: {},          // layerId -> non-geo live items
    status: {},         // layerId -> {state:'live'|'ref'|'error'|'loading', count, at, note}
    news: [],
    selected: null,
    map: null,
    baseLayers: {},
    currentBase: "terrain",
    dayNight: false
  };

  var SEV = {
    critical: { ar: "حرج", en: "Critical", color: "#ff2d55" },
    high: { ar: "مرتفع", en: "High", color: "#ff6b35" },
    medium: { ar: "متوسط", en: "Medium", color: "#ffb703" },
    low: { ar: "منخفض", en: "Low", color: "#2dd4a7" }
  };

  var I18N = {
    ar: {
      breaking: "عاجل", energy: "الطاقة", forecast: "التنبؤ", subtitle: "رادار اليمن | YOSIN Ar — منصة الرصد والتحقق والتحليل الجيوسياسي المباشر",
      live: "مباشر", refresh: "تحديث", admin: "الإدارة", layers: "طبقات الخريطة", searchLayers: "ابحث في الطبقات…",
      events: "حدث", activeLayers: "طبقة نشطة", liveSources: "مصدر حي", critical: "حرج", utc: "UTC", local: "محلي",
      eventDetails: "تفاصيل الحدث", newsroom: "غرفة الأخبار الحية", newsroomSub: "آخر الأخبار من مصادر عامة حقيقية — تُحدَّث تلقائياً",
      latestNews: "آخر الأخبار", liveFeeds: "خلاصات مباشرة", liveIntel: "استخبارات مباشرة",
      liveIntelSub: "النشاط العسكري، التهديدات السيبرانية، الشأن النووي، العقوبات، الاستخبارات، الأمن البحري",
      allLayers: "جميع طبقات المنصة", allLayersSub: "قسم منفرد لكل طبقة — اضغط «فتح القسم» لعرض تحديثات الطبقة داخل الموقع",
      footerNote: "رادار اليمن | YOSIN Ar — منصة استخبارات مفتوحة المصدر. كل طبقة موضّحة بحسب طبيعة مصدرها؛ والطبقات المعلّمة «مرجعي» لا تتوفر لها واجهة برمجية مجانية وتُعرض كبيانات منسّقة موثّقة.",
      disclaimer: "تنبيه: المحتوى لأغراض معلوماتية وتحليلية فقط ولا يُعد نصيحة استثمارية أو أمنية.",
      openSection: "فتح القسم", focus: "تركيز على الخريطة", source: "المصدر", coordinates: "الإحداثيات", severity: "الخطورة",
      layer: "الطبقة", time: "الوقت", close: "إغلاق", noData: "لا توجد بيانات", loading: "جارٍ التحميل…",
      liveTag: "حي", refTag: "مرجعي", baseTag: "أساس", items: "عنصر", updated: "آخر تحديث",
      statusTitle: "حالة المصادر الحية", liveOk: "حي ✓", liveErr: "تعذّر الاتصال", refNote: "مرجعي — لا واجهة حية مجانية",
      feedOnly: "عناوين حية (بلا إحداثيات)", globalFeed: "تغذية عالمية — تُعرض في القسم", retry: "إعادة المحاولة"
    },
    en: {
      breaking: "BREAKING", energy: "ENERGY", forecast: "FORECAST", subtitle: "Yemen Radar | YOSIN Ar — Live geopolitical monitoring, verification & analysis",
      live: "LIVE", refresh: "Refresh", admin: "Admin", layers: "Map Layers", searchLayers: "Search layers…",
      events: "events", activeLayers: "active layers", liveSources: "live sources", critical: "critical", utc: "UTC", local: "Local",
      eventDetails: "Event Details", newsroom: "Live Newsroom", newsroomSub: "Latest news from real public sources — auto-updated",
      latestNews: "Latest News", liveFeeds: "Live Feeds", liveIntel: "Live Intelligence",
      liveIntelSub: "Military activity, cyber threats, nuclear affairs, sanctions, intelligence, maritime security",
      allLayers: "All Platform Layers", allLayersSub: "A dedicated section per layer — click “Open section” to view layer updates in-site",
      footerNote: "Yemen Radar | YOSIN Ar — Open-source intelligence platform. Each layer is identified by its source type; layers marked “REF” have no free live API and are shown as curated, sourced datasets.",
      disclaimer: "Notice: content is for informational and analytical purposes only and is not investment or security advice.",
      openSection: "Open section", focus: "Focus on map", source: "Source", coordinates: "Coordinates", severity: "Severity",
      layer: "Layer", time: "Time", close: "Close", noData: "No data", loading: "Loading…",
      liveTag: "LIVE", refTag: "REF", baseTag: "BASE", items: "items", updated: "Last update",
      statusTitle: "Live source status", liveOk: "LIVE ✓", liveErr: "Connection failed", refNote: "Reference — no free live API",
      feedOnly: "Live headlines (no coordinates)", globalFeed: "Global feed — shown in section", retry: "Retry"
    }
  };

  function t(k) { return (I18N[state.lang] && I18N[state.lang][k]) || k; }
  function layerName(l) { return state.lang === "ar" ? l.ar : l.en; }
  function itemName(it) { return state.lang === "ar" ? (it.name || it.nameEn) : (it.nameEn || it.name); }
  function itemDetail(it) { return state.lang === "ar" ? (it.detail || it.detailEn || "") : (it.detailEn || it.detail || ""); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]; }); }
  function fmtTime(d) { try { return new Date(d).toLocaleTimeString(state.lang === "ar" ? "ar-YE" : "en-GB", { hour: "2-digit", minute: "2-digit" }); } catch (e) { return ""; } }
  function fmtDate(d) { try { return new Date(d).toLocaleDateString(state.lang === "ar" ? "ar-YE" : "en-GB", { day: "2-digit", month: "short", year: "numeric" }); } catch (e) { return ""; } }
  function layerById(id) { return LAYERS.filter(function (l) { return l.id === id; })[0]; }

  /* ================= MAP ================= */
  function initMap() {
    state.map = L.map("map", { center: [15.5, 47.5], zoom: 6, minZoom: 3, maxZoom: 18, zoomControl: true, attributionControl: true });
    state.baseLayers.terrain = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" });
    state.baseLayers.satellite = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics" });
    state.baseLayers.terrain.addTo(state.map);
    state.map.on("click", function () { closeDrawer(); });

    // Recalculate Leaflet dimensions after the dashboard flex columns settle.
    function refreshMapSize() {
      window.setTimeout(function () {
        if (state.map) state.map.invalidateSize({ pan: false, debounceMoveend: true });
      }, 200);
    }
    state.map.whenReady(refreshMapSize);
    window.addEventListener("resize", refreshMapSize, { passive: true });

    // Observe the actual map container so sidebar/layout changes also refresh Leaflet.
    if (typeof ResizeObserver !== "undefined") {
      var mapContainer = document.getElementById("map");
      if (mapContainer && !state.mapSizeObserver) {
        state.mapSizeObserver = new ResizeObserver(refreshMapSize);
        state.mapSizeObserver.observe(mapContainer.parentElement || mapContainer);
      }
    }
  }
  function setBase(id) {
    if (!state.baseLayers[id]) return;
    Object.keys(state.baseLayers).forEach(function (k) { state.map.removeLayer(state.baseLayers[k]); });
    state.baseLayers[id].addTo(state.map);
    state.currentBase = id;
  }
  function toggleDayNight(on) {
    state.dayNight = on;
    document.getElementById("map").style.filter = on ? "brightness(.55) saturate(.7) hue-rotate(190deg)" : "";
  }

  /* ================= MARKERS ================= */
  function sevColor(sev) { return (SEV[sev] || SEV.medium).color; }
  function makeIcon(layer, sev, selected) {
    var c = sevColor(sev);
    var size = sev === "critical" ? 26 : sev === "high" ? 22 : 18;
    var html = '<div class="ev-marker' + (sev === "critical" || sev === "high" ? " pulse" : "") + (selected ? " selected" : "") +
      '" style="width:' + size + 'px;height:' + size + 'px;background:' + c + ';color:#fff;box-shadow:0 0 0 4px rgba(0,0,0,.25),0 0 14px ' + c + ';font-size:' + (size - 8) + 'px">' +
      (layer.icon || "•") + "</div>";
    return L.divIcon({ html: html, className: "", iconSize: [size, size], iconAnchor: [size / 2, size / 2], popupAnchor: [0, -size / 2] });
  }
  function addEvent(layer, item, opts) {
    opts = opts || {};
    var ev = {
      id: layer.id + ":" + (item.id || item.name || Math.random().toString(36).slice(2)),
      layerId: layer.id, layer: layer,
      lat: Number(item.lat), lon: Number(item.lon),
      name: item.name || item.nameEn || "", nameEn: item.nameEn || item.name || "",
      detail: item.detail || item.detailEn || "", detailEn: item.detailEn || item.detail || "",
      sev: item.sev || "medium", time: item.time || opts.time || new Date().toISOString(),
      source: item.source || layer.source, url: item.url || layer.url || "", live: !!opts.live
    };
    if (!isFinite(ev.lat) || !isFinite(ev.lon)) return null;
    var marker = L.marker([ev.lat, ev.lon], { icon: makeIcon(layer, ev.sev, false), title: ev.name });
    marker.on("click", function (e) { L.DomEvent.stopPropagation(e); openDrawer(ev, marker); });
    marker.bindPopup(popupHtml(ev), { maxWidth: 300 });
    marker._ev = ev;
    if (!state.markers[layer.id]) state.markers[layer.id] = [];
    state.markers[layer.id].push(marker);
    state.events.push(ev);
    if (state.active[layer.id]) marker.addTo(state.map);
    return marker;
  }
  function popupHtml(ev) {
    return '<div class="pop-title">' + esc(state.lang === "ar" ? ev.name : ev.nameEn) + "</div>" +
      '<div class="pop-meta">' + esc(layerName(ev.layer)) + " · " + esc((SEV[ev.sev] || SEV.medium)[state.lang]) + "</div>" +
      '<div class="pop-detail">' + esc(state.lang === "ar" ? ev.detail : ev.detailEn) + "</div>" +
      '<div class="pop-coord">📍 ' + ev.lat.toFixed(4) + ", " + ev.lon.toFixed(4) + "</div>";
  }
  function clearLayerMarkers(layerId) {
    (state.markers[layerId] || []).forEach(function (m) { if (state.map.hasLayer(m)) state.map.removeLayer(m); });
    state.markers[layerId] = [];
    state.events = state.events.filter(function (e) { return e.layerId !== layerId; });
  }
  function renderLayer(layer) {
    clearLayerMarkers(layer.id);
    (D[layer.id] || []).forEach(function (it) { addEvent(layer, it); });
    updateCounts();
  }
  function setLayerActive(layerId, on, skipPersist) {
    state.active[layerId] = on;
    if (!skipPersist) {
      try { var prefs=JSON.parse(localStorage.getItem("yogi_admin_v1")||"{}"); prefs.layers=prefs.layers||{}; prefs.layers[layerId]=on; prefs.custom=Array.isArray(prefs.custom)?prefs.custom:[]; localStorage.setItem("yogi_admin_v1",JSON.stringify(prefs)); } catch(e) {}
    }
    var layer = layerById(layerId);
    if (!layer) return;
    if (layer.kind === "base") {
      if (layerId === "terrain" || layerId === "satellite") { if (on) setBase(layerId); }
      if (layerId === "daynight") toggleDayNight(on);
    } else {
      (state.markers[layerId] || []).forEach(function (m) {
        if (on) { if (!state.map.hasLayer(m)) m.addTo(state.map); }
        else if (state.map.hasLayer(m)) state.map.removeLayer(m);
      });
    }
    if (on && layer.live && !(state.markers[layerId] || []).length && !(state.feeds[layerId] || []).length) loadLayerLive(layer);
    updateCounts();
    renderLayerList();
  }

  /* ================= SIDEBAR ================= */
  function statusBadge(l) {
    var st = state.status[l.id];
    if (l.kind === "base") return '<span class="tag base">' + t("baseTag") + "</span>";
    if (l.kind === "reference") return '<span class="tag ref">' + t("refTag") + "</span>";
    if (!st) return '<span class="tag">…</span>';
    if (st.state === "live") return '<span class="tag">' + t("liveTag") + " ✓</span>";
    if (st.state === "error") return '<span class="tag err">' + t("liveErr") + "</span>";
    return '<span class="tag">' + t("liveTag") + "</span>";
  }
  function renderLayerList() {
    var q = (document.getElementById("layerSearch").value || "").trim().toLowerCase();
    var host = document.getElementById("layerList");
    var html = "";
    var groups = [
      { key: "base", title: state.lang === "ar" ? "طبقات الأساس" : "Base layers" },
      { key: "live", title: state.lang === "ar" ? "طبقات حية" : "Live layers" },
      { key: "hybrid", title: state.lang === "ar" ? "طبقات هجينة (حي + مرجعي)" : "Hybrid layers (live + reference)" },
      { key: "reference", title: state.lang === "ar" ? "طبقات مرجعية" : "Reference layers" }
    ];
    groups.forEach(function (g) {
      var rows = LAYERS.filter(function (l) {
        if (l.kind !== g.key) return false;
        if (!q) return true;
        return (l.ar + " " + l.en + " " + l.id).toLowerCase().indexOf(q) >= 0;
      });
      if (!rows.length) return;
      html += '<div class="layer-group-title">' + esc(g.title) + "</div>";
      rows.forEach(function (l) {
        var cnt = (state.markers[l.id] || []).length + (state.feeds[l.id] || []).length;
        html += '<div class="layer-row' + (state.active[l.id] ? " active" : "") + '" data-layer="' + l.id + '">' +
          '<span class="ic">' + l.icon + "</span>" +
          '<span class="sw" style="background:' + l.color + '"></span>' +
          '<span class="nm">' + esc(layerName(l)) + "</span>" + statusBadge(l) +
          '<span class="cnt">' + cnt + "</span></div>";
      });
    });
    host.innerHTML = html;
    host.querySelectorAll(".layer-row").forEach(function (row) {
      row.addEventListener("click", function () {
        var id = row.getAttribute("data-layer");
        setLayerActive(id, !state.active[id]);
      });
    });
    document.getElementById("layerCount").textContent = LAYERS.length;
  }
  function updateCounts() {
    var activeCount = Object.keys(state.active).filter(function (k) { return state.active[k]; }).length;
    var visible = state.events.filter(function (e) { return state.active[e.layerId]; });
    document.getElementById("statEvents").textContent = visible.length;
    document.getElementById("statLayers").textContent = activeCount;
    document.getElementById("statLive").textContent = Object.keys(state.status).filter(function (k) { return state.status[k].state === "live"; }).length;
    document.getElementById("statCritical").textContent = visible.filter(function (e) { return e.sev === "critical"; }).length;
    document.getElementById("lastUpdate").textContent = fmtTime(new Date());
  }

  /* ================= DRAWER ================= */
  function openDrawer(ev, marker) {
    state.selected = ev;
    var sev = SEV[ev.sev] || SEV.medium;
    document.getElementById("drawerBody").innerHTML =
      '<span class="detail-badge" style="background:' + sev.color + '22;color:' + sev.color + ';border:1px solid ' + sev.color + '55">' +
      ev.layer.icon + " " + esc(layerName(ev.layer)) + " · " + esc(sev[state.lang]) + "</span>" +
      '<h2 class="detail-title">' + esc(state.lang === "ar" ? ev.name : ev.nameEn) + "</h2>" +
      '<div class="detail-sub">' + esc(state.lang === "ar" ? ev.nameEn : ev.name) + "</div>" +
      '<div class="detail-grid">' +
      '<div class="detail-cell"><span>' + t("coordinates") + "</span><b>" + ev.lat.toFixed(5) + ", " + ev.lon.toFixed(5) + "</b></div>" +
      '<div class="detail-cell"><span>' + t("severity") + "</span><b>" + esc(sev[state.lang]) + "</b></div>" +
      '<div class="detail-cell"><span>' + t("layer") + "</span><b>" + esc(layerName(ev.layer)) + "</b></div>" +
      '<div class="detail-cell"><span>' + t("time") + "</span><b>" + esc(fmtDate(ev.time) + " " + fmtTime(ev.time)) + "</b></div>" +
      '<div class="detail-cell" style="grid-column:1/-1"><span>' + t("source") + "</span><b>" + esc(ev.source || "—") + "</b></div>" +
      "</div>" +
      '<div class="detail-desc">' + esc(state.lang === "ar" ? ev.detail : ev.detailEn) + "</div>" +
      '<div class="detail-actions">' +
      '<button class="btn primary sm" id="drawerFocus">🎯 ' + t("focus") + "</button>" +
      (ev.url ? '<a class="btn sm" href="' + esc(ev.url) + '" target="_blank" rel="noopener">🔗 ' + t("source") + "</a>" : "") +
      "</div>";
    document.getElementById("drawer").classList.add("open");
    document.getElementById("drawer").setAttribute("aria-hidden", "false");
    var f = document.getElementById("drawerFocus");
    if (f) f.addEventListener("click", function () {
      state.map.flyTo([ev.lat, ev.lon], Math.max(state.map.getZoom(), 9), { duration: 0.8 });
      if (marker) marker.openPopup();
    });
  }
  function closeDrawer() {
    document.getElementById("drawer").classList.remove("open");
    document.getElementById("drawer").setAttribute("aria-hidden", "true");
  }

  /* ================= FETCH HELPERS ================= */
  function fetchJSON(url, timeout) {
    return new Promise(function (resolve, reject) {
      var ctrl = new AbortController();
      var to = setTimeout(function () { ctrl.abort(); }, timeout || 25000);
      fetch(url, { signal: ctrl.signal, cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
        .then(function (j) { clearTimeout(to); resolve(j); })
        .catch(function (e) { clearTimeout(to); reject(e); });
    });
  }
  function fetchText(url, timeout) {
    return new Promise(function (resolve, reject) {
      var ctrl = new AbortController();
      var to = setTimeout(function () { ctrl.abort(); }, timeout || 30000);
      fetch(url, { signal: ctrl.signal, cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
        .then(function (x) { clearTimeout(to); resolve(x); })
        .catch(function (e) { clearTimeout(to); reject(e); });
    });
  }
  var jinaChain = Promise.resolve();
  function jina(url, timeout) {
    var run = function () {
      return fetchText("https://r.jina.ai/" + url, timeout || 45000).then(function (txt) {
        var i = txt.indexOf("Markdown Content:");
        if (i < 0) throw new Error("jina: no content");
        return txt.slice(i + "Markdown Content:".length).trim();
      });
    };
    var p = jinaChain.then(function () { return new Promise(function (r) { setTimeout(r, 1200); }); }).then(run);
    jinaChain = p.catch(function () {});
    return p;
  }
  function jinaJSON(url, timeout) { return jina(url, timeout).then(function (s) { return JSON.parse(s); }); }

  function wb(indicator) {
    var u = "https://api.worldbank.org/v2/country/YEM/indicator/" + indicator + "?format=json&per_page=1";
    return fetchJSON(u, 20000).catch(function () { return jinaJSON(u, 40000); })
      .catch(function () { return new Promise(function (r) { setTimeout(r, 1500); }); })
      .then(function (v) { return v || fetchJSON(u, 20000).catch(function () { return jinaJSON(u, 40000); }); });
  }

  function adsb(url, timeout) {
    return fetchJSON(url, timeout || 25000).catch(function () { return jinaJSON(url, 50000); });
  }

  /* Overpass via mail.ru mirror (CORS *), fallback to jina */
  var OP_KEY = {
    'nwr["military"]': "bases", 'nwr["plant:source"="nuclear"]': "nuclear",
    'way["man_made"="pipeline"]': "pipelines", 'nwr["man_made"="storage_tank"]': "storage",
    'nwr["building"="data_center"]': "datacenters", 'way["highway"="trunk"]': "roads",
    'nwr["landuse"="industrial"]': "industry", 'nwr["landuse"="quarry"]': "minerals"
  };
  function snapshotFor(query) {
    var snap = window.YOGI && window.YOGI.OSM_SNAPSHOT;
    if (!snap) return null;
    for (var k in OP_KEY) { if (query.indexOf(k) >= 0) return snap[OP_KEY[k]] || null; }
    return null;
  }
  function overpass(query) {
    var u = "https://maps.mail.ru/osm/tools/overpass/api/interpreter?data=" + encodeURIComponent(query);
    var live = fetchJSON(u, 12000).then(function (r) {
      if (r && r.elements && r.elements.length) return r;
      throw new Error("empty");
    });
    var snap = function () {
      var sn = snapshotFor(query);
      if (sn && sn.elements && sn.elements.length) { var c = JSON.parse(JSON.stringify(sn)); c._snapshot = true; return c; }
      return { elements: [] };
    };
    return live.catch(function () { return snap(); });
  }
  function osmItems(res, layerId, sev, kindLabel) {
    var out = [];
    var snap = !!res._snapshot;
    (res.elements || []).forEach(function (el) {
      var lat = el.lat != null ? el.lat : (el.center && el.center.lat);
      var lon = el.lon != null ? el.lon : (el.center && el.center.lon);
      if (lat == null || lon == null) return;
      var tg = el.tags || {};
      var nm = tg.name || tg["name:en"] || tg["name:ar"] || tg.operator || (kindLabel + " #" + el.id);
      var nmEn = tg["name:en"] || tg.name || (kindLabel + " #" + el.id);
      var extra = [];
      if (tg.military) extra.push("military=" + tg.military);
      if (tg.operator) extra.push("operator=" + tg.operator);
      if (tg["plant:source"]) extra.push("source=" + tg["plant:source"]);
      if (tg.ref) extra.push("ref=" + tg.ref);
      out.push({
        id: "osm" + el.id, lat: lat, lon: lon, name: nm, nameEn: nmEn,
        detail: "OpenStreetMap — " + (extra.join(", ") || kindLabel) + ".",
        detailEn: "OpenStreetMap — " + (extra.join(", ") || kindLabel) + ".",
        sev: sev, time: new Date().toISOString(), source: snap ? "OpenStreetMap (snapshot — live fetch unavailable)" : "OpenStreetMap Overpass (live)",
        url: "https://www.openstreetmap.org/" + el.type + "/" + el.id
      });
    });
    return out;
  }

  /* ================= LIVE FETCHERS ================= */
  var LIVE = {};

  LIVE.usgs = function () {
    return fetchJSON(S.usgs.url).then(function (j) {
      state.live.usgs = (j.features || []).slice(0, 40);
      return state.live.usgs.map(function (f) {
        var c = f.geometry && f.geometry.coordinates; if (!c) return null;
        var mag = f.properties.mag || 0;
        return {
          id: f.id, lat: c[1], lon: c[0],
          name: "زلزال " + mag.toFixed(1) + " — " + (f.properties.place || ""),
          nameEn: "M" + mag.toFixed(1) + " earthquake — " + (f.properties.place || ""),
          detail: "قوة " + mag.toFixed(1) + " على مقياس ريختر، العمق " + (c[2] || 0) + " كم. " + (f.properties.place || ""),
          detailEn: "Magnitude " + mag.toFixed(1) + ", depth " + (c[2] || 0) + " km. " + (f.properties.place || ""),
          sev: mag >= 6 ? "critical" : mag >= 5 ? "high" : "medium",
          time: new Date(f.properties.time).toISOString(), source: "USGS", url: f.properties.url
        };
      }).filter(Boolean);
    });
  };

  LIVE.gdacs = function () {
    var d = new Date(), from = new Date(d.getTime() - 30 * 864e5);
    var u = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?fromDate=" + from.toISOString().slice(0, 10) + "&toDate=" + d.toISOString().slice(0, 10);
    return fetchJSON(u).then(function (j) {
      return (j.features || []).map(function (f) {
        var p = f.properties || {}, c = f.geometry && f.geometry.coordinates;
        if (!c) return null;
        return {
          id: "gdacs" + p.eventid, lat: c[1], lon: c[0],
          name: (p.name || p.eventtype) + " — " + (p.country || ""),
          nameEn: (p.name || p.eventtype) + " — " + (p.country || ""),
          detail: (p.htmldescription || p.description || "") + " (GDACS " + (p.alertlevel || "") + ")",
          detailEn: (p.htmldescription || p.description || "") + " (GDACS " + (p.alertlevel || "") + ")",
          sev: p.alertlevel === "Red" ? "critical" : p.alertlevel === "Orange" ? "high" : "medium",
          time: p.fromdate || new Date().toISOString(), source: "GDACS", url: (p.url && p.url.report) || "https://www.gdacs.org"
        };
      }).filter(Boolean);
    });
  };

  LIVE.eonet = function () {
    return fetchJSON(S.eonet.url).then(function (j) {
      state.live.eonet = (j.events || []).slice(0, 30);
      return state.live.eonet.map(function (e) {
        var g = e.geometry && e.geometry[e.geometry.length - 1];
        if (!g || !g.coordinates) return null;
        var coords = g.coordinates;
        var lat = Array.isArray(coords[0]) ? coords[0][1] : coords[1];
        var lon = Array.isArray(coords[0]) ? coords[0][0] : coords[0];
        var cat = (e.categories && e.categories[0] && e.categories[0].title) || "Natural event";
        return {
          id: e.id, lat: lat, lon: lon, name: cat + " — " + e.title, nameEn: cat + " — " + e.title,
          detail: "حدث طبيعي مرصود عبر NASA EONET. النوع: " + cat + ". التاريخ: " + (g.date || ""),
          detailEn: "Natural event tracked via NASA EONET. Type: " + cat + ". Date: " + (g.date || ""),
          sev: /fire|volcano|severe/i.test(cat) ? "high" : "medium",
          time: g.date || new Date().toISOString(), source: "NASA EONET", url: e.link || "https://eonet.gsfc.nasa.gov"
        };
      }).filter(Boolean);
    });
  };

  LIVE.weather = function () {
    return fetchJSON(S.weather.url).then(function (j) {
      state.live.weather = j;
      var c = j.current || {}, d = j.daily || {};
      var out = [{
        id: "weather-sanaa", lat: 15.35, lon: 44.2,
        name: "طقس صنعاء الآن: " + (c.temperature_2m != null ? c.temperature_2m + "°C" : "—"),
        nameEn: "Sanaa weather now: " + (c.temperature_2m != null ? c.temperature_2m + "°C" : "—"),
        detail: "الحرارة " + c.temperature_2m + "°م، الرطوبة " + c.relative_humidity_2m + "%، الرياح " + c.wind_speed_10m + " كم/س، الهطول " + c.precipitation + " مم. المصدر: Open-Meteo.",
        detailEn: "Temp " + c.temperature_2m + "°C, humidity " + c.relative_humidity_2m + "%, wind " + c.wind_speed_10m + " km/h, precipitation " + c.precipitation + " mm. Source: Open-Meteo.",
        sev: (c.wind_speed_10m > 40 || c.precipitation > 5) ? "high" : "low",
        time: new Date().toISOString(), source: "Open-Meteo", url: "https://open-meteo.com"
      }];
      if (d.time && d.precipitation_sum) {
        for (var i = 0; i < Math.min(3, d.time.length); i++) {
          out.push({
            id: "wfc" + i, lat: 12.79, lon: 45.02,
            name: "توقع عدن " + d.time[i] + ": " + d.temperature_2m_max[i] + "° / " + d.temperature_2m_min[i] + "°",
            nameEn: "Aden forecast " + d.time[i] + ": " + d.temperature_2m_max[i] + "° / " + d.temperature_2m_min[i] + "°",
            detail: "أمطار متوقعة " + d.precipitation_sum[i] + " مم، رياح قصوى " + d.wind_speed_10m_max[i] + " كم/س.",
            detailEn: "Expected rain " + d.precipitation_sum[i] + " mm, max wind " + d.wind_speed_10m_max[i] + " km/h.",
            sev: d.precipitation_sum[i] > 10 ? "high" : "low",
            time: d.time[i], source: "Open-Meteo", url: "https://open-meteo.com"
          });
        }
      }
      return out;
    });
  };

  LIVE.climate = function () {
    var d = new Date(), end = new Date(d.getTime() - 2 * 864e5), start = new Date(d.getTime() - 32 * 864e5);
    var u = "https://archive-api.open-meteo.com/v1/archive?latitude=15.35&longitude=44.2&start_date=" + start.toISOString().slice(0, 10) + "&end_date=" + end.toISOString().slice(0, 10) + "&daily=temperature_2m_mean&timezone=auto";
    return fetchJSON(u).then(function (j) {
      var arr = (j.daily && j.daily.temperature_2m_mean) || [];
      var vals = arr.filter(function (v) { return v != null; });
      if (!vals.length) return [];
      var mean = vals.reduce(function (a, b) { return a + b; }, 0) / vals.length;
      var last = vals[vals.length - 1];
      var anom = last - mean;
      return [{
        id: "climate-sanaa", lat: 15.35, lon: 44.2,
        name: "شذوذ حراري — صنعاء: " + (anom >= 0 ? "+" : "") + anom.toFixed(1) + "°م",
        nameEn: "Thermal anomaly — Sanaa: " + (anom >= 0 ? "+" : "") + anom.toFixed(1) + "°C",
        detail: "آخر قراءة " + last.toFixed(1) + "°م مقابل متوسط 30 يوماً " + mean.toFixed(1) + "°م (Open-Meteo Archive).",
        detailEn: "Latest " + last.toFixed(1) + "°C vs 30-day mean " + mean.toFixed(1) + "°C (Open-Meteo Archive).",
        sev: Math.abs(anom) > 3 ? "high" : "medium", time: new Date().toISOString(),
        source: "Open-Meteo Archive", url: "https://open-meteo.com"
      }];
    });
  };

  LIVE.orbital = function () {
    return fetchJSON(S.iss.url).then(function (j) {
      state.live.iss = j;
      return [{
        id: "iss", lat: j.latitude, lon: j.longitude,
        name: "محطة الفضاء الدولية (ISS)", nameEn: "International Space Station (ISS)",
        detail: "الارتفاع " + Math.round(j.altitude) + " كم، السرعة " + Math.round(j.velocity) + " كم/س، الرؤية: " + j.visibility + ".",
        detailEn: "Altitude " + Math.round(j.altitude) + " km, velocity " + Math.round(j.velocity) + " km/h, visibility: " + j.visibility + ".",
        sev: "low", time: new Date(j.timestamp * 1000).toISOString(), source: "Where the ISS at?", url: "https://wheretheiss.at"
      }];
    });
  };

  LIVE.adsbMil = function () {
    return fetchJSON("/api/live/military", 18000).then(function (j) {
      var ac = j.ac || [];
      state.live.mil = ac;
      return ac.filter(function (x) { return x.lat != null && x.lon != null; }).map(function (x) {
        return {
          id: x.hex, lat: x.lat, lon: x.lon,
          name: (x.r || x.t || x.hex || "Military aircraft") + " — " + (x.t || "military"),
          nameEn: (x.r || x.t || x.hex || "Military aircraft") + " — " + (x.t || "military"),
          detail: "طائرة عسكرية مرصودة عبر ADS-B؛ النوع " + (x.t || "غير محدد") + "، الارتفاع " + (x.alt_baro || "—") + " قدم، السرعة " + (x.gs || "—") + " عقدة.",
          detailEn: "Military aircraft observed via ADS-B; type " + (x.t || "unknown") + ", altitude " + (x.alt_baro || "—") + " ft, speed " + (x.gs || "—") + " kt.",
          sev: x.emergency && x.emergency !== "none" ? "critical" : "medium",
          time: j.updated_at || new Date().toISOString(), source: "ADSB.lol (live)", url: "https://globe.adsb.lol/?icao=" + x.hex
        };
      });
    });
  };

  LIVE.adsbRegion = function () {
    return fetchJSON("/api/live/aircraft?lat=15&lon=45&radius=250", 18000).then(function (j) {
      var states = j.states || [];
      state.live.flights = states;
      return states.filter(function (x) { return x[5] != null && x[6] != null; }).map(function (x) {
        return {
          id: x[0], lat: Number(x[6]), lon: Number(x[5]),
          name: (String(x[1] || "").trim() || x[0] || "Aircraft"),
          nameEn: (String(x[1] || "").trim() || x[0] || "Aircraft"),
          detail: "رصد جوي مباشر عبر ADS-B؛ الارتفاع " + (x[7] == null ? "—" : Math.round(x[7])) + " متر، السرعة " + (x[9] == null ? "—" : Math.round(x[9] * 1.94384)) + " عقدة، الاتجاه " + (x[10] == null ? "—" : Math.round(x[10])) + "°.",
          detailEn: "Live ADS-B observation; altitude " + (x[7] == null ? "—" : Math.round(x[7])) + " m, speed " + (x[9] == null ? "—" : Math.round(x[9] * 1.94384)) + " kt, heading " + (x[10] == null ? "—" : Math.round(x[10])) + "°.",
          sev: "low", time: j.updated_at || new Date().toISOString(),
          source: (j.source || "ADS-B") + " (live)", url: "https://globe.adsb.lol/?icao=" + x[0]
        };
      });
    });
  };

  LIVE.adsbEmergency = function () {
    var urls = ["https://api.adsb.lol/v2/squawk/7700", "https://api.adsb.lol/v2/squawk/7600", "https://api.adsb.lol/v2/squawk/7500"];
    return Promise.all(urls.map(function (u) { return adsb(u, 20000).catch(function () { return { ac: [] }; }); })).then(function (res) {
      var out = [];
      res.forEach(function (r) {
        (r.ac || []).forEach(function (a) {
          if (a.lat == null || a.lon == null) return;
          out.push({
            id: a.hex, lat: a.lat, lon: a.lon,
            name: "طوارئ جوية " + (a.squawk || "") + " — " + (a.flight || a.hex),
            nameEn: "Aviation emergency " + (a.squawk || "") + " — " + (a.flight || a.hex),
            detail: "رمز الطوارئ " + (a.squawk || "—") + "، النوع " + (a.t || "—") + "، الارتفاع " + (a.alt_baro || "—") + " قدم.",
            detailEn: "Squawk " + (a.squawk || "—") + ", type " + (a.t || "—") + ", altitude " + (a.alt_baro || "—") + " ft.",
            sev: "critical", time: new Date().toISOString(), source: "adsb.lol (live)", url: "https://globe.adsb.lol/?icao=" + a.hex
          });
        });
      });
      return out;
    });
  };

  LIVE.metar = function () {
    return fetchJSON("https://aviationweather.gov/api/data/metar?ids=OYSN,OYAA,OYRN,OYHD&format=json", 25000).catch(function () { return jinaJSON("https://aviationweather.gov/api/data/metar?ids=OYSN,OYAA,OYRN,OYHD&format=json", 50000); }).then(function (j) {
      var coords = { OYSN: [15.35, 44.2], OYAA: [12.83, 45.03], OYRN: [14.66, 49.35], OYHD: [14.75, 42.95] };
      return (j || []).map(function (m) {
        var c = coords[m.icaoId] || [15, 45];
        var bad = (m.visib != null && m.visib < 5) || (m.wspd != null && m.wspd > 25);
        return {
          id: m.icaoId, lat: c[0], lon: c[1],
          name: "METAR " + m.icaoId + " — " + (m.temp != null ? m.temp + "°C" : "—"),
          nameEn: "METAR " + m.icaoId + " — " + (m.temp != null ? m.temp + "°C" : "—"),
          detail: "الرؤية " + (m.visib != null ? m.visib + " كم" : "—") + "، الرياح " + (m.wspd || 0) + " عقدة، الضغط " + (m.altim || "—") + " hPa. " + (m.rawOb || ""),
          detailEn: "Visibility " + (m.visib != null ? m.visib + " km" : "—") + ", wind " + (m.wspd || 0) + " kt, altimeter " + (m.altim || "—") + " hPa. " + (m.rawOb || ""),
          sev: bad ? "high" : "low", time: m.reportTime || new Date().toISOString(),
          source: "NOAA Aviation Weather (live)", url: "https://aviationweather.gov/data/obs/"
        };
      });
    });
  };

  LIVE.cables = function () {
    return jinaJSON("https://www.submarinecablemap.com/api/v3/cable/cable-geo.json", 60000).then(function (j) {
      var out = [];
      (j.features || []).forEach(function (f) {
        var geom = f.geometry || {}, coords = geom.coordinates || [];
        var pts = [];
        if (geom.type === "LineString") pts = coords;
        else if (geom.type === "MultiLineString") coords.forEach(function (l) { pts = pts.concat(l); });
        var hit = pts.filter(function (p) { return p[0] > 30 && p[0] < 60 && p[1] > 8 && p[1] < 32; });
        if (!hit.length) return;
        var mid = hit[Math.floor(hit.length / 2)];
        out.push({
          id: f.properties.id, lat: mid[1], lon: mid[0],
          name: "كابل " + f.properties.name, nameEn: "Cable " + f.properties.name,
          detail: "كابل بحري (TeleGeography). عدد النقاط في نطاق اليمن/البحر الأحمر: " + hit.length + ".",
          detailEn: "Submarine cable (TeleGeography). Points in Yemen/Red Sea bbox: " + hit.length + ".",
          sev: "high", time: new Date().toISOString(), source: "TeleGeography (live)",
          url: "https://www.submarinecablemap.com/submarine-cable/" + f.properties.id
        });
      });
      return out.slice(0, 40);
    });
  };

  LIVE.osmMilitary = function () {
    return overpass('[out:json][timeout:25];nwr["military"](12,42,19,54);out center 40;').then(function (r) { return osmItems(r, "bases", "high", "Military site"); });
  };
  LIVE.osmNuclear = function () {
    return overpass('[out:json][timeout:25];nwr["plant:source"="nuclear"](10,30,35,60);out center 20;').then(function (r) { return osmItems(r, "nuclear", "medium", "Nuclear site"); });
  };
  LIVE.osmPipelines = function () {
    return overpass('[out:json][timeout:25];way["man_made"="pipeline"](12,42,19,54);out center 30;').then(function (r) { return osmItems(r, "pipelines", "high", "Pipeline"); });
  };
  LIVE.osmStorage = function () {
    return overpass('[out:json][timeout:25];nwr["man_made"="storage_tank"](12,42,19,54);out center 30;').then(function (r) { return osmItems(r, "storage", "medium", "Storage tank"); });
  };
  LIVE.osmDatacenters = function () {
    return overpass('[out:json][timeout:25];nwr["building"="data_center"](12,42,19,54);out center 20;').then(function (r) { return osmItems(r, "datacenters", "medium", "Data center"); });
  };
  LIVE.osmRoads = function () {
    return overpass('[out:json][timeout:25];way["highway"="trunk"](12,42,19,54);out center 30;').then(function (r) { return osmItems(r, "roads", "medium", "Trunk road"); });
  };
  LIVE.osmIndustry = function () {
    return overpass('[out:json][timeout:25];nwr["landuse"="industrial"](12,42,19,54);out center 30;').then(function (r) { return osmItems(r, "industry", "medium", "Industrial area"); });
  };
  LIVE.osmMinerals = function () {
    return overpass('[out:json][timeout:25];nwr["landuse"="quarry"](12,42,19,54);out center 30;').then(function (r) { return osmItems(r, "minerals", "medium", "Quarry"); });
  };

  LIVE.safecast = function () {
    return jinaJSON("https://api.safecast.org/measurements.json?limit=100", 45000).then(function (arr) {
      return (arr || []).filter(function (m) {
        return m.latitude != null && m.longitude != null && m.latitude > 5 && m.latitude < 45 && m.longitude > 20 && m.longitude < 75;
      }).slice(0, 40).map(function (m) {
        return {
          id: "sc" + m.id, lat: m.latitude, lon: m.longitude,
          name: "قراءة إشعاع " + m.value + " " + (m.unit || "cpm"),
          nameEn: "Radiation reading " + m.value + " " + (m.unit || "cpm"),
          detail: "قياس من شبكة Safecast، الجهاز " + (m.device_id || "—") + "، التاريخ " + (m.captured_at || "").slice(0, 10) + ".",
          detailEn: "Safecast network measurement, device " + (m.device_id || "—") + ", date " + (m.captured_at || "").slice(0, 10) + ".",
          sev: m.value > 100 ? "high" : "low", time: m.captured_at || new Date().toISOString(),
          source: "Safecast (live)", url: "https://safecast.org"
        };
      });
    });
  };

  LIVE.spaceflight = function () {
    return fetchJSON(S.spaceflight.url).then(function (j) {
      state.live.spaceflight = (j.results || []).slice(0, 8);
      return [];
    }).catch(function () { return []; });
  };

  LIVE.wbFuel = function () {
    return wb("EG.ELC.ACCS.ZS").then(function (j) {
      var v = j[1] && j[1][0];
      if (!v || v.value == null) {
        return [{
          id: "fuel-ref", lat: 15.37, lon: 44.19,
          name: "نقص الوقود — صنعاء (مؤشر مرجعي)", nameEn: "Fuel shortage — Sanaa (reference indicator)",
          detail: "لا تتوفر قراءة حديثة لمؤشر الكهرباء في البنك الدولي؛ يُعرض الموقع المرجعي فقط.",
          detailEn: "No recent World Bank electricity reading available; reference location shown only.",
          sev: "high", time: new Date().toISOString(), source: "World Bank (no recent value)", url: "https://data.worldbank.org/indicator/EG.ELC.ACCS.ZS?locations=YE"
        }];
      }
      return [{
        id: "wb-elec", lat: 15.37, lon: 44.19,
        name: "الوصول للكهرباء في اليمن: " + (v.value != null ? v.value.toFixed(1) + "%" : "—"),
        nameEn: "Yemen electricity access: " + (v.value != null ? v.value.toFixed(1) + "%" : "—"),
        detail: "مؤشر البنك الدولي EG.ELC.ACCS.ZS لسنة " + v.date + " — مؤشر على ضعف إمداد الطاقة.",
        detailEn: "World Bank indicator EG.ELC.ACCS.ZS for " + v.date + " — proxy for energy supply stress.",
        sev: v.value != null && v.value < 70 ? "high" : "medium", time: new Date().toISOString(),
        source: "World Bank (live)", url: "https://data.worldbank.org/indicator/EG.ELC.ACCS.ZS?locations=YE"
      }];
    });
  };

  LIVE.wbEconomy = function () {
    return wb("NY.GDP.MKTP.CD").then(function (j) {
      state.live.worldbank = j;
      var v = j[1] && j[1][0];
      if (!v) return [];
      return [{
        id: "wb-gdp", lat: 15.37, lon: 44.19,
        name: "الناتج المحلي لليمن: " + (v.value ? (v.value / 1e9).toFixed(1) + " مليار دولار" : "—"),
        nameEn: "Yemen GDP: " + (v.value ? (v.value / 1e9).toFixed(1) + " billion USD" : "—"),
        detail: "البنك الدولي NY.GDP.MKTP.CD لسنة " + v.date + ".",
        detailEn: "World Bank NY.GDP.MKTP.CD for " + v.date + ".",
        sev: "medium", time: new Date().toISOString(), source: "World Bank (live)", url: "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD?locations=YE"
      }];
    });
  };

  LIVE.wbFragility = function () {
    return wb("SP.DYN.LE00.IN").then(function (j) {
      var v = j[1] && j[1][0];
      if (!v) return [];
      return [{
        id: "wb-life", lat: 15.37, lon: 44.19,
        name: "متوسط العمر المتوقع: " + (v.value != null ? v.value.toFixed(1) + " سنة" : "—"),
        nameEn: "Life expectancy: " + (v.value != null ? v.value.toFixed(1) + " yrs" : "—"),
        detail: "مؤشر البنك الدولي SP.DYN.LE00.IN لسنة " + v.date + " — مؤشر هشاشة بشرية.",
        detailEn: "World Bank SP.DYN.LE00.IN for " + v.date + " — human fragility proxy.",
        sev: v.value != null && v.value < 68 ? "high" : "medium", time: new Date().toISOString(),
        source: "World Bank (live)", url: "https://data.worldbank.org/indicator/SP.DYN.LE00.IN?locations=YE"
      }];
    });
  };

  LIVE.wbResilience = function () {
    return wb("IT.NET.USER.ZS").then(function (j) {
      var v = j[1] && j[1][0];
      if (!v) return [];
      return [{
        id: "wb-net", lat: 15.37, lon: 44.19,
        name: "مستخدمو الإنترنت: " + (v.value != null ? v.value.toFixed(1) + "%" : "—"),
        nameEn: "Internet users: " + (v.value != null ? v.value.toFixed(1) + "%" : "—"),
        detail: "مؤشر البنك الدولي IT.NET.USER.ZS لسنة " + v.date + " — مؤشر مرونة رقمية.",
        detailEn: "World Bank IT.NET.USER.ZS for " + v.date + " — digital resilience proxy.",
        sev: v.value != null && v.value < 40 ? "high" : "medium", time: new Date().toISOString(),
        source: "World Bank (live)", url: "https://data.worldbank.org/indicator/IT.NET.USER.ZS?locations=YE"
      }];
    });
  };

  LIVE.water = function () {
    return Promise.all([
      fetchJSON("https://marine-api.open-meteo.com/v1/marine?latitude=13&longitude=45&current=wave_height").catch(function () { return null; }),
      wb("ER.H2O.FWTL.ZS").catch(function () { return null; })
    ]).then(function (res) {
      var out = [];
      if (res[0] && res[0].current) {
        out.push({
          id: "wave", lat: 13, lon: 45,
          name: "ارتفاع الموج — خليج عدن: " + res[0].current.wave_height + " م",
          nameEn: "Wave height — Gulf of Aden: " + res[0].current.wave_height + " m",
          detail: "قياس حي من Open-Meteo Marine API.",
          detailEn: "Live reading from Open-Meteo Marine API.",
          sev: res[0].current.wave_height > 2.5 ? "high" : "low", time: new Date().toISOString(),
          source: "Open-Meteo Marine (live)", url: "https://open-meteo.com"
        });
      }
      if (res[1] && res[1][1] && res[1][1][0]) {
        var v = res[1][1][0];
        out.push({
          id: "wb-water", lat: 15.37, lon: 44.19,
          name: "سحب المياه العذبة: " + (v.value != null ? v.value.toFixed(1) + "% من الموارد" : "—"),
          nameEn: "Freshwater withdrawal: " + (v.value != null ? v.value.toFixed(1) + "% of resources" : "—"),
          detail: "البنك الدولي ER.H2O.FWTL.ZS لسنة " + v.date + ".",
          detailEn: "World Bank ER.H2O.FWTL.ZS for " + v.date + ".",
          sev: v.value != null && v.value > 100 ? "high" : "medium", time: new Date().toISOString(),
          source: "World Bank (live)", url: "https://data.worldbank.org/indicator/ER.H2O.FWTL.ZS?locations=YE"
        });
      }
      return out;
    });
  };

  LIVE.ioda = function () {
    var now = Math.floor(Date.now() / 1000), from = now - 7 * 86400;
    return fetchJSON("https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events?from=" + from + "&until=" + now + "&limit=20").then(function (j) {
      var data = j.data || [];
      state.live.ioda = data;
      return data.map(function (e) {
        var loc = e.location || "";
        var isCountry = loc.indexOf("country/") === 0;
        var cc = isCountry ? loc.split("/")[1] : "";
        var coords = { YE: [15.5, 47.5], SA: [24, 45], AE: [24, 54], EG: [26, 30], DJ: [11.5, 43], ER: [15, 39], SO: [5, 46], OM: [21, 57] }[cc];
        if (!coords) return null;
        return {
          id: "ioda" + e.start + loc, lat: coords[0], lon: coords[1],
          name: "انقطاع إنترنت — " + (e.location_name || loc),
          nameEn: "Internet outage — " + (e.location_name || loc),
          detail: "المدة " + Math.round((e.duration || 0) / 60) + " دقيقة، المصدر " + (e.datasource || "—") + "، الحالة " + (e.status || "—") + ".",
          detailEn: "Duration " + Math.round((e.duration || 0) / 60) + " min, source " + (e.datasource || "—") + ", status " + (e.status || "—") + ".",
          sev: (e.duration || 0) > 3600 ? "high" : "medium",
          time: new Date((e.start || now) * 1000).toISOString(), source: "IODA (live)", url: "https://ioda.inetintel.cc.gatech.edu"
        };
      }).filter(Boolean);
    });
  };

  LIVE.cisaKev = function () {
    return jinaJSON("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", 60000).catch(function () {
      return fetchJSON("https://api.first.org/data/v1/epss?cve=CVE-2024-3400", 20000).then(function () { return { vulnerabilities: [] }; });
    }).then(function (j) {
      var v = (j.vulnerabilities || []).slice(-15).reverse();
      state.live.kev = v;
      return v.map(function (x) {
        return {
          id: x.cveID, lat: 15.37, lon: 44.19,
          name: "CVE مستغل فعلياً: " + x.cveID + " — " + (x.vendorProject || ""),
          nameEn: "Actively exploited CVE: " + x.cveID + " — " + (x.vendorProject || ""),
          detail: (x.vulnerabilityName || "") + " | " + (x.product || "") + " | أُضيف " + (x.dateAdded || "") + " | مهلة " + (x.dueDate || "") + ".",
          detailEn: (x.vulnerabilityName || "") + " | " + (x.product || "") + " | added " + (x.dateAdded || "") + " | due " + (x.dueDate || "") + ".",
          sev: "high", time: x.dateAdded || new Date().toISOString(),
          source: "CISA KEV (live)", url: "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
        };
      });
    });
  };

  LIVE.nvd = function () {
    return fetchJSON("https://services.nvd.nist.gov/rest/json/cves/2.0?resultsPerPage=10&pubStartDate=" + new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 19) + ".000&pubEndDate=" + new Date().toISOString().slice(0, 19) + ".000", 30000).then(function (j) {
      var v = j.vulnerabilities || [];
      state.live.nvd = v;
      return v.map(function (x) {
        var c = x.cve || {};
        var desc = (c.descriptions || []).filter(function (d) { return d.lang === "en"; })[0];
        return {
          id: c.id, lat: 15.37, lon: 44.19,
          name: "ثغرة جديدة: " + c.id, nameEn: "New CVE: " + c.id,
          detail: (desc && desc.value || "").slice(0, 240),
          detailEn: (desc && desc.value || "").slice(0, 240),
          sev: "medium", time: c.published || new Date().toISOString(),
          source: "NIST NVD (live)", url: "https://nvd.nist.gov/vuln/detail/" + c.id
        };
      });
    });
  };

  LIVE.sanctions = function () {
    return jina("https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/CONS_PRIM.CSV", 60000).then(function (csv) {
      var lines = csv.split("\n").filter(function (l) { return /yemen/i.test(l); }).slice(0, 25);
      state.live.sanctions = lines;
      return lines.map(function (l, i) {
        var parts = l.split(",");
        var nm = (parts[1] || parts[0] || "").replace(/"/g, "").trim();
        return {
          id: "ofac" + i, lat: 15.37, lon: 44.19,
          name: "عقوبات OFAC — " + nm, nameEn: "OFAC sanctions — " + nm,
          detail: "قائمة OFAC (CONS_PRIM) — سطر يحتوي اليمن: " + l.slice(0, 180),
          detailEn: "OFAC list (CONS_PRIM) — Yemen-related entry: " + l.slice(0, 180),
          sev: "high", time: new Date().toISOString(), source: "OFAC (live)",
          url: "https://sanctionssearch.ofac.treas.gov"
        };
      });
    });
  };

  LIVE.disease = function () {
    return Promise.all([
      fetchJSON("https://disease.sh/v3/covid-19/countries/YEM").catch(function () { return null; }),
      fetchJSON("https://api.rss2json.com/v1/api.json?rss_url=" + encodeURIComponent("https://www.who.int/rss-feeds/news-english.xml"), 30000).catch(function () { return null; })
    ]).then(function (res) {
      var out = [];
      if (res[0]) {
        var d = res[0];
        out.push({
          id: "covid-ye", lat: 15.37, lon: 44.19,
          name: "كوفيد-19 في اليمن: " + d.cases + " حالة",
          nameEn: "COVID-19 in Yemen: " + d.cases + " cases",
          detail: "الوفيات " + d.deaths + "، المتعافون " + d.recovered + "، آخر تحديث " + new Date(d.updated).toISOString().slice(0, 10) + ".",
          detailEn: "Deaths " + d.deaths + ", recovered " + d.recovered + ", updated " + new Date(d.updated).toISOString().slice(0, 10) + ".",
          sev: "medium", time: new Date(d.updated).toISOString(), source: "disease.sh (live)", url: "https://disease.sh"
        });
      }
      if (res[1] && res[1].items) {
        res[1].items.slice(0, 5).forEach(function (it, i) {
          out.push({
            id: "who" + i, lat: 15.37, lon: 44.19,
            name: "WHO: " + it.title, nameEn: "WHO: " + it.title,
            detail: "نشرة منظمة الصحة العالمية — " + (it.pubDate || ""),
            detailEn: "WHO news release — " + (it.pubDate || ""),
            sev: "medium", time: it.pubDate || new Date().toISOString(),
            source: "WHO RSS (live)", url: it.link
          });
        });
      }
      return out;
    });
  };

  LIVE.unhcr = function () {
    return fetchJSON("https://api.unhcr.org/population/v1/population/?limit=2&year=2024&coo=YEM").then(function (j) {
      var it = (j.items || [])[0];
      if (!it) return [];
      return [{
        id: "unhcr-ye", lat: 15.37, lon: 44.19,
        name: "نازحون داخلياً في اليمن: " + (it.idps || 0).toLocaleString(),
        nameEn: "IDPs in Yemen: " + (it.idps || 0).toLocaleString(),
        detail: "لاجئون " + (it.refugees || 0).toLocaleString() + "، طالبو لجوء " + (it.asylum_seekers || 0).toLocaleString() + "، سنة " + it.year + " (UNHCR).",
        detailEn: "Refugees " + (it.refugees || 0).toLocaleString() + ", asylum seekers " + (it.asylum_seekers || 0).toLocaleString() + ", year " + it.year + " (UNHCR).",
        sev: "high", time: new Date().toISOString(), source: "UNHCR (live)", url: "https://www.unhcr.org/countries/yemen"
      }];
    });
  };

  /* GDELT headline feeds — no coordinates, shown in layer section */
  var gdeltQueue = Promise.resolve();
  function gdelt(query) {
    var u = "https://api.gdeltproject.org/api/v2/doc/doc?query=" + encodeURIComponent(query) + "&mode=artlist&maxrecords=8&format=json&timespan=7d";
    var run = function () {
      return fetchJSON(u, 25000).catch(function () { return jinaJSON(u, 50000); }).then(function (j) {
        return (j.articles || []).map(function (a, i) {
        return {
          id: "gdelt" + i, name: a.title, nameEn: a.title,
          detail: "GDELT — " + (a.domain || "") + " — " + (a.seendate || ""),
          detailEn: "GDELT — " + (a.domain || "") + " — " + (a.seendate || ""),
          time: a.seendate || new Date().toISOString(), source: "GDELT (live)", url: a.url
        };
      });
      }).catch(function () { return []; });
    };
    var p = gdeltQueue.then(function () { return new Promise(function (res) { setTimeout(res, 5200); }); }).then(run);
    gdeltQueue = p.catch(function () {});
    return p;
  }
  LIVE.gdeltHotspots = function () { return gdelt("Yemen (Houthi OR Sanaa OR Aden)"); };
  LIVE.gdeltConflict = function () { return gdelt("Yemen (clashes OR fighting OR front)"); };
  LIVE.gdeltMissiles = function () { return gdelt("Yemen (missile OR ballistic)"); };
  LIVE.gdeltDrones = function () { return gdelt("Yemen (drone OR UAV)"); };
  LIVE.gdeltProtests = function () { return gdelt("Yemen (protest OR demonstration)"); };
  LIVE.gdeltYemen = function () { return gdelt("Yemen (alert OR warning OR security)"); };
  LIVE.gdeltJamming = function () { return gdelt("Yemen (GPS jamming OR interference)"); };

  /* ================= LIVE LOADER ================= */
  function loadLayerLive(layer) {
    if (!layer.live || !LIVE[layer.live]) return Promise.resolve();
    state.status[layer.id] = { state: "loading", count: 0, at: new Date().toISOString() };
    renderLayerList();
    return LIVE[layer.live]().then(function (items) {
      items = items || [];
      var geo = items.filter(function (it) { return it.lat != null && it.lon != null; });
      var feed = items.filter(function (it) { return it.lat == null || it.lon == null; });
      geo.forEach(function (it) { addEvent(layer, it, { live: true }); });
      state.feeds[layer.id] = feed;
      state.status[layer.id] = { state: "live", count: geo.length + feed.length, at: new Date().toISOString() };
      updateCounts();
      renderLayerList();
      renderLayerSections();
      renderIntel();
      return items;
    }).catch(function (e) {
      state.status[layer.id] = { state: "error", count: 0, at: new Date().toISOString(), note: String(e && e.message || e) };
      renderLayerList();
      renderLayerSections();
      return [];
    });
  }

  /* ================= NEWS ================= */
  function rss2json(feedUrl, sourceName) {
    var u = "https://api.rss2json.com/v1/api.json?rss_url=" + encodeURIComponent(feedUrl);
    return fetchJSON(u, 25000).then(function (j) {
      if (!j || j.status !== "ok" || !j.items) return [];
      return j.items.map(function (it) { return { title: it.title, url: it.link, date: it.pubDate, source: sourceName }; });
    }).catch(function () { return []; });
  }
  function loadNews() {
    var jobs = [
      rss2json("https://feeds.bbci.co.uk/news/world/rss.xml", "BBC World"),
      rss2json("https://www.aljazeera.com/xml/rss/all.xml", "Al Jazeera"),
      rss2json("https://www.iaea.org/feeds/news", "IAEA"),
      rss2json("https://www.who.int/rss-feeds/news-english.xml", "WHO")
    ];
    return Promise.all(jobs).then(function (res) {
      var all = [].concat.apply([], res);
      var seen = {}, uniq = [];
      all.forEach(function (n) { if (n.title && !seen[n.title]) { seen[n.title] = 1; uniq.push(n); } });
      if (uniq.length) state.news = uniq.slice(0, 30);
      renderNews(); renderTickers();
      return state.news;
    });
  }
  function renderNews() {
    var host = document.getElementById("newsList");
    if (!state.news.length) { host.innerHTML = '<div class="news-empty">' + t("noData") + "</div>"; return; }
    host.innerHTML = state.news.map(function (n) {
      return '<a class="news-item" href="' + esc(n.url) + '" target="_blank" rel="noopener">' +
        '<div class="t">' + esc(n.title) + "</div>" +
        '<div class="m"><span class="src">' + esc(n.source || "") + "</span><span>" + esc(n.date ? fmtDate(n.date) + " " + fmtTime(n.date) : "") + "</span></div></a>";
    }).join("");
    document.getElementById("newsCount").textContent = state.news.length;
    document.getElementById("newsMeta").textContent = t("updated") + ": " + fmtTime(new Date());
  }
  function renderFeeds() {
    var host = document.getElementById("feedList");
    var items = [];
    (state.live.usgs || []).slice(0, 6).forEach(function (f) {
      items.push({ title: "M" + (f.properties.mag || 0).toFixed(1) + " — " + (f.properties.place || ""), url: f.properties.url, source: "USGS", date: new Date(f.properties.time).toISOString() });
    });
    (state.live.eonet || []).slice(0, 6).forEach(function (e) {
      items.push({ title: e.title, url: e.link || "https://eonet.gsfc.nasa.gov", source: "NASA EONET", date: (e.geometry && e.geometry[e.geometry.length - 1] && e.geometry[e.geometry.length - 1].date) || "" });
    });
    (state.live.spaceflight || []).slice(0, 5).forEach(function (a) {
      items.push({ title: a.title, url: a.url, source: a.news_site || "Spaceflight", date: a.published_at });
    });
    if (!items.length) { host.innerHTML = '<div class="news-empty">' + t("noData") + "</div>"; return; }
    host.innerHTML = items.map(function (n) {
      return '<a class="news-item" href="' + esc(n.url) + '" target="_blank" rel="noopener">' +
        '<div class="t">' + esc(n.title) + "</div>" +
        '<div class="m"><span class="src">' + esc(n.source) + "</span><span>" + esc(n.date ? fmtDate(n.date) + " " + fmtTime(n.date) : "") + "</span></div></a>";
    }).join("");
    document.getElementById("feedCount").textContent = items.length;
  }

  /* ================= TICKERS ================= */
  function tickerItem(text, cls) { return '<span class="ticker-item">' + (cls ? '<span class="dot"></span>' : "") + text + "</span>"; }
  function renderTickers() {
    var breaking = state.news.slice(0, 10).map(function (n) { return tickerItem("<b>" + esc(n.source || "") + "</b> " + esc(n.title), true); });
    if (!breaking.length) breaking = [tickerItem("لا توجد عناوين متاحة حالياً")];
    var bHtml = breaking.join("");
    document.getElementById("tickerBreaking").innerHTML = bHtml + bHtml;

    var w = state.live.weather && state.live.weather.current;
    var energy = [];
    if (w) energy.push(tickerItem("<b>صنعاء</b> 🌡 " + w.temperature_2m + "°م · 💨 " + w.wind_speed_10m + " كم/س · 🌧 " + w.precipitation + " مم"));
    var wb = state.live.worldbank;
    if (wb && wb[1] && wb[1][0]) {
      var gdp = wb[1][0].value;
      energy.push(tickerItem("<b>اليمن</b> 💰 الناتج المحلي " + (gdp ? (gdp / 1e9).toFixed(1) + " مليار دولار" : "—") + " (" + wb[1][0].date + ")"));
    }
    energy.push(tickerItem("<b>الطاقة</b> 🛢 خط مأرب–بلحاف · ⚡ نقص الوقود في صنعاء وعدن"));
    energy.push(tickerItem("<b>الطاقة</b> 🔌 كابلات SEA-ME-WE 5 وAAE-1 عبر باب المندب"));
    var eHtml = energy.join("");
    document.getElementById("tickerEnergy").innerHTML = eHtml + eHtml;

    var forecast = [];
    if (w) forecast.push(tickerItem("<b>تنبؤ</b> 🌤 صنعاء: " + w.temperature_2m + "°م — الرياح " + w.wind_speed_10m + " كم/س"));
    var usgs = state.live.usgs || [];
    forecast.push(tickerItem("<b>تنبؤ زلزالي</b> 🌋 " + usgs.length + " حدث بقوة 2.5+ خلال 24 ساعة (USGS)"));
    var iss = state.live.iss;
    if (iss) forecast.push(tickerItem("<b>مدار</b> 🛰 ISS عند " + iss.latitude.toFixed(1) + "°, " + iss.longitude.toFixed(1) + "° — ارتفاع " + Math.round(iss.altitude) + " كم"));
    forecast.push(tickerItem("<b>تنبؤ</b> 📈 مؤشرات المخاطر: اليمن — هشاشة مرتفعة / مرونة منخفضة"));
    var fHtml = forecast.join("");
    document.getElementById("tickerForecast").innerHTML = fHtml + fHtml;
  }

  /* ================= LIVE INTEL ================= */
  function renderIntel() {
    var groups = [
      { id: "milactivity", icon: "⚔️", ar: "النشاط العسكري", en: "Military Activity" },
      { id: "cyberthreats", icon: "🔓", ar: "التهديدات السيبرانية", en: "Cyber Threats" },
      { id: "nuclear", icon: "☢️", ar: "الشأن النووي", en: "Nuclear Affairs" },
      { id: "sanctions", icon: "🚫", ar: "العقوبات", en: "Sanctions" },
      { id: "hotspots", icon: "🕵️", ar: "الاستخبارات", en: "Intelligence" },
      { id: "ships", icon: "🚢", ar: "الأمن البحري", en: "Maritime Security" }
    ];
    var host = document.getElementById("intelGrid");
    host.innerHTML = groups.map(function (g) {
      var liveItems = state.events.filter(function (e) { return e.layerId === g.id; }).slice(0, 4);
      var feedItems = (state.feeds[g.id] || []).slice(0, 3);
      var lis = liveItems.map(function (e) { return "<li>" + esc(state.lang === "ar" ? e.name : e.nameEn) + " — " + esc((state.lang === "ar" ? e.detail : e.detailEn).slice(0, 90)) + "</li>"; }).join("");
      lis += feedItems.map(function (f) { return "<li>" + esc(f.name) + "</li>"; }).join("");
      return '<div class="intel-card"><h3>' + g.icon + " " + esc(state.lang === "ar" ? g.ar : g.en) + "</h3>" +
        "<ul>" + (lis || "<li>" + t("noData") + "</li>") + "</ul>" +
        '<span class="stamp">' + t("updated") + ": " + fmtTime(new Date()) + "</span></div>";
    }).join("");
    document.getElementById("intelMeta").textContent = t("updated") + ": " + fmtTime(new Date());
  }

  /* ================= LAYER SECTIONS ================= */
  function renderLayerSections() {
    var host = document.getElementById("layerSections");
    host.innerHTML = LAYERS.map(function (l) {
      var cnt = (state.markers[l.id] || []).length;
      var feedCnt = (state.feeds[l.id] || []).length;
      var st = state.status[l.id];
      var kindLabel = l.kind === "live" ? t("liveTag") : l.kind === "base" ? t("baseTag") : l.kind === "hybrid" ? (t("liveTag") + " + " + t("refTag")) : t("refTag");
      var stTxt = l.kind === "reference" ? t("refNote") : (st ? (st.state === "live" ? t("liveOk") : st.state === "error" ? t("liveErr") : "…") : "…");
      return '<div class="layer-card" data-layer="' + l.id + '">' +
        '<div class="lc-head"><div class="lc-ic">' + l.icon + '</div><div><h3>' + esc(layerName(l)) + '</h3>' +
        '<div class="lc-sub">' + esc(l.id) + " · " + kindLabel + " · " + esc(stTxt) + "</div></div></div>" +
        "<p>" + esc(l.source) + "</p>" +
        '<div class="lc-foot"><span class="lc-count">' + (l.kind === "base" ? (state.lang === "ar" ? "طبقة أساس" : "base layer") : cnt + " " + t("items") + (feedCnt ? " + " + feedCnt + " " + t("feedOnly") : "")) + "</span>" +
        '<a href="#" data-open="' + l.id + '">' + t("openSection") + " →</a></div></div>";
    }).join("");
    host.querySelectorAll("[data-open]").forEach(function (a) {
      a.addEventListener("click", function (e) { e.preventDefault(); openLayerModal(a.getAttribute("data-open")); });
    });
    document.getElementById("layersMeta").textContent = LAYERS.length + " " + (state.lang === "ar" ? "طبقة" : "layers");
  }

  function openLayerModal(layerId) {
    var layer = layerById(layerId);
    if (!layer) return;
    var items = state.events.filter(function (e) { return e.layerId === layerId; });
    var feed = state.feeds[layerId] || [];
    var st = state.status[layerId];
    document.getElementById("modalTitle").textContent = layer.icon + " " + layerName(layer);
    document.getElementById("modalSub").textContent = layer.source + " · " + items.length + " " + t("items") +
      (st ? " · " + (st.state === "live" ? t("liveOk") : st.state === "error" ? t("liveErr") : "…") : "");
    var rows = items.map(function (e) {
      return "<tr><td>" + esc(state.lang === "ar" ? e.name : e.nameEn) + "</td><td>" + e.lat.toFixed(4) + ", " + e.lon.toFixed(4) +
        "</td><td>" + esc((SEV[e.sev] || SEV.medium)[state.lang]) + "</td><td>" + esc(fmtTime(e.time)) + "</td></tr>";
    }).join("");
    var feedHtml = "";
    if (feed.length) {
      feedHtml = '<h4 style="margin:16px 0 8px">' + t("feedOnly") + "</h4><ul class=\"feed-list\">" +
        feed.map(function (f) {
          return "<li>" + (f.url ? '<a href="' + esc(f.url) + '" target="_blank" rel="noopener">' + esc(f.name) + "</a>" : esc(f.name)) +
            ' <span class="meta">' + esc(f.source || "") + "</span></li>";
        }).join("") + "</ul>";
    }
    document.getElementById("modalBody").innerHTML =
      '<table><thead><tr><th>' + (state.lang === "ar" ? "الحدث" : "Event") + "</th><th>" + t("coordinates") + "</th><th>" + t("severity") + "</th><th>" + t("time") + "</th></tr></thead><tbody>" +
      (rows || '<tr><td colspan="4">' + t("noData") + "</td></tr>") + "</tbody></table>" + feedHtml +
      '<div style="margin-top:14px"><button class="btn primary sm" id="modalFocus">🎯 ' + t("focus") + "</button></div>";
    document.getElementById("modalBack").classList.add("open");
    var mf = document.getElementById("modalFocus");
    if (mf) mf.addEventListener("click", function () {
      if (items.length) {
        var b = window.L.latLngBounds(items.map(function (e) { return [e.lat, e.lon]; }));
        state.map.fitBounds(b.pad(0.3));
      }
      document.getElementById("modalBack").classList.remove("open");
    });
  }

  /* ================= I18N ================= */
  function applyLang() {
    document.documentElement.lang = state.lang;
    document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      var k = el.getAttribute("data-i18n");
      if (I18N[state.lang][k]) el.textContent = I18N[state.lang][k];
    });
    document.querySelectorAll("[data-i18n-ph]").forEach(function (el) {
      var k = el.getAttribute("data-i18n-ph");
      if (I18N[state.lang][k]) el.setAttribute("placeholder", I18N[state.lang][k]);
    });
    document.getElementById("btnLang").textContent = state.lang === "ar" ? "🌐 English" : "🌐 العربية";
    renderLayerList(); renderLayerSections(); renderIntel(); renderNews(); renderTickers(); updateCounts();
  }

  /* ================= BOOT ================= */
  function boot() {
    window.addEventListener("storage", function (event) {
      if (event.key !== "yogi_admin_v1") return;
      var prefs = {};
      try { prefs = JSON.parse(event.newValue || "{}"); } catch (e) {}
      LAYERS.forEach(function (layer) {
        var enabled = !(prefs.layers && prefs.layers[layer.id] === false);
        if (state.active[layer.id] !== enabled) setLayerActive(layer.id, enabled, true);
      });

      // Reconcile custom markers exactly with the saved admin list (including deletions).
      var customItems = Array.isArray(prefs.custom) ? prefs.custom : [];
      var wanted = {};
      customItems.forEach(function (item) {
        if (item && item.id && item.layerId) wanted[item.layerId + ":" + item.id] = item;
      });
      Object.keys(state.markers).forEach(function (layerId) {
        state.markers[layerId] = (state.markers[layerId] || []).filter(function (marker) {
          var ev = marker && marker._ev;
          if (!ev || !ev.id || ev.id.indexOf(layerId + ":custom-") !== 0 || wanted[ev.id]) return true;
          if (state.map && state.map.hasLayer(marker)) state.map.removeLayer(marker);
          return false;
        });
      });
      state.events = state.events.filter(function (item) {
        return item.id.indexOf(item.layerId + ":custom-") !== 0 || !!wanted[item.id];
      });
      customItems.forEach(function (custom) {
        var layer = layerById(custom.layerId);
        var id = custom.layerId + ":" + custom.id;
        var exists = state.events.some(function (item) { return item.id === id; });
        if (layer && !exists) addEvent(layer, custom);
      });
      updateCounts();
    });
    window.__yogi = state;
    initMap();

    // Restore local layer preferences saved by the administration tools.
    var adminPrefs = null;
    try { adminPrefs = JSON.parse(localStorage.getItem("yogi_admin_v1") || "null"); } catch (e) {}
    LAYERS.forEach(function (l) { state.active[l.id] = !(adminPrefs && adminPrefs.layers && adminPrefs.layers[l.id] === false); });
    if (state.active.satellite && !state.active.terrain) setBase("satellite");
    if (state.active.daynight) toggleDayNight(true);

    // render reference datasets for every layer that has them
    LAYERS.forEach(function (l) {
      if (l.kind === "reference" || l.kind === "hybrid") renderLayer(l);
    });

    // admin custom events
    try {
      var admin = JSON.parse(localStorage.getItem("yogi_admin_v1") || "null");
      if (admin) {
        (admin.custom || []).forEach(function (c) {
          var layer = layerById(c.layerId);
          if (layer) addEvent(layer, c);
        });
      }
    } catch (e) {}

    // live fetchers for every layer that declares one
    LAYERS.forEach(function (l) { if (l.live && state.active[l.id]) loadLayerLive(l); });

    // news + feeds
    loadNews().then(function () { renderFeeds(); });
    loadSpaceflightFeed();

    renderLayerList(); renderLayerSections(); renderIntel(); updateCounts();

    document.getElementById("layerSearch").addEventListener("input", renderLayerList);
    document.getElementById("btnLang").addEventListener("click", function () { state.lang = state.lang === "ar" ? "en" : "ar"; applyLang(); });
    document.getElementById("btnRefresh").addEventListener("click", function () {
      LAYERS.forEach(function (l) { if (l.live && state.active[l.id]) loadLayerLive(l); });
      loadNews(); loadSpaceflightFeed(); updateCounts();
    });
    document.getElementById("drawerClose").addEventListener("click", closeDrawer);
    document.getElementById("modalClose").addEventListener("click", function () { document.getElementById("modalBack").classList.remove("open"); });
    document.getElementById("modalBack").addEventListener("click", function (e) { if (e.target === this) this.classList.remove("open"); });

    setInterval(function () {
      var now = new Date();
      document.getElementById("clockUtc").textContent = now.toISOString().slice(11, 19);
      document.getElementById("clockLocal").textContent = now.toLocaleTimeString("ar-YE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }, 1000);

    // auto refresh every 3 minutes
    setInterval(function () {
      LAYERS.forEach(function (l) { if (l.live && state.active[l.id]) loadLayerLive(l); });
      loadNews();
    }, 180000);
  }

  function loadSpaceflightFeed() {
    fetchJSON(S.spaceflight.url).then(function (j) {
      state.live.spaceflight = (j.results || []).slice(0, 8);
      renderFeeds(); renderTickers();
    }).catch(function () {});
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
