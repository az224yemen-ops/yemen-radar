/* YOSIN Ar — API v1 live aircraft and AIS map bridge.
 * Uses the existing server-side provider adapters only. No generated positions.
 * A source is labelled live only when the response is current and has records.
 */
(function () {
  "use strict";

  var layers = window.YOGI && window.YOGI.LAYERS;
  if (!Array.isArray(layers)) return;

  var flights = layers.find(function (x) { return x.id === "flights"; });
  var ships = layers.find(function (x) { return x.id === "ships"; });
  if (flights) {
    // Replace the legacy direct-browser ADS-B fetcher with the server adapter.
    flights.live = null;
    flights.source = "ADSB.lol عبر واجهة YOSIN Ar API v1";
  }
  if (ships) {
    // The old static reference snapshot is not a live AIS track feed.
    ships.kind = "live";
    ships.source = "Open Waters AIS عبر واجهة YOSIN Ar API v1";
  }

  var state = null;
  var timers = [];
  var refreshSequence = 0;
  var regions = [
    { id: "red_sea_ais", area: "red_sea", label: "البحر الأحمر" },
    { id: "bab_mandeb_ais", area: "bab_mandeb", label: "باب المندب" },
    { id: "gulf_aden_ais", area: "gulf_aden", label: "خليج عدن" },
    { id: "arabian_sea_gulf_ais", area: "arabian_sea", label: "بحر العرب" }
  ];
  var layerIds = ["flights", "ships"];

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch];
    });
  }

  function getStatusPanel() {
    // Resolve only the dedicated right rail; never attach the live panel to the map.
    var host = document.querySelector(".layout > aside#liveFeedSidebar.right-sidebar");
    if (!host) return null;

    var panel = document.getElementById("yosinLiveFeedStatus");
    if (!panel) {
      panel = document.createElement("section");
      panel.id = "yosinLiveFeedStatus";
      panel.setAttribute("aria-live", "polite");
      panel.innerHTML = '<div class="yls-head"><b>تغذية التتبع المباشر</b><span>API v1</span></div><div class="yls-body"></div>';
    }

    // Move the existing panel instead of creating a duplicate or clearing the sidebar.
    panel.className = "yosin-live-status";
    if (panel.parentElement !== host) host.appendChild(panel);

    // Leaflet must recalculate after the map's center column has settled.
    if (state && state.map && typeof state.map.invalidateSize === "function") {
      setTimeout(function () {
        state.map.invalidateSize({ pan: false, debounceMoveend: true });
      }, 200);
    }
    return panel;
  }

  function statusText(status, count, cached) {
    if (cached || status === "stale") return "بيانات مخزنة/متأخرة";
    if (status === "online" && count > 0) return "متصل — لقطة حديثة";
    if (status === "online" && count === 0) return "متصل دون مواقع";
    if (status === "connected_no_positions" || status === "connected_no_data") return "متصل دون مواقع";
    if (status === "partial") return "اتصال جزئي";
    if (status === "rate_limited" || status === "limited") return "مهلة من المصدر";
    if (status === "offline" || status === "error") return "تعذر الاتصال";
    return "لا توجد إشارة مؤكدة";
  }

  var panelRows = {};
  function updatePanel(key, label, status, count, source, updatedAt, cached, note) {
    var panel = getStatusPanel();
    if (!panel) return;
    var body = panel.querySelector(".yls-body");
    var text = statusText(status, count, cached);
    var stamp = updatedAt ? new Date(updatedAt) : null;
    var time = stamp && !isNaN(stamp.getTime()) ? stamp.toLocaleTimeString("ar", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "UTC" }) + " UTC" : "وقت التحديث غير متاح";
    var row = document.getElementById("yls-" + key);
    if (!row) {
      row = document.createElement("div");
      row.id = "yls-" + key;
      row.className = "yls-row";
      body.appendChild(row);
    }
    row.innerHTML = '<div><b>' + escapeHtml(label) + '</b><small>' + escapeHtml(source || "مصدر غير محدد") + '</small></div>' +
      '<div class="yls-meta"><strong>' + escapeHtml(text) + '</strong><small>' + Number(count || 0) + ' سجل · ' + escapeHtml(time) + '</small></div>';
    if (note) row.title = String(note).slice(0, 240);
    panelRows[key] = { status: status, count: Number(count || 0), cached: !!cached };
    syncMapLayerStatus(key);
  }

  function syncMapLayerStatus(key) {
    if (!state || !state.status) return;
    var layerId = key === "aircraft" ? "flights" : (key.indexOf("ais-") === 0 ? "ships" : null);
    if (!layerId) return;
    var rows = layerId === "flights" ? [panelRows.aircraft].filter(Boolean) :
      regions.map(function (region) { return panelRows["ais-" + region.area]; }).filter(Boolean);
    var count = rows.reduce(function (sum, row) { return sum + Number(row.count || 0); }, 0);
    var fresh = rows.some(function (row) {
      return !row.cached && row.count > 0 && (row.status === "online" || row.status === "partial");
    });
    var partial = rows.some(function (row) {
      return row.status !== "online" || row.cached;
    });
    var allFailed = rows.length > 0 && rows.every(function (row) {
      return row.status === "error" || row.status === "offline";
    });
    var layerState = fresh ? (partial ? "partial" : "live") : (allFailed ? "error" : "idle");
    state.status[layerId] = { state: layerState, count: count };
    var badge = document.querySelector('.layer-row[data-layer="' + layerId + '"] .tag');
    if (badge) {
      badge.className = layerState === "error" ? "tag err" : (layerState === "idle" ? "tag ref" : "tag");
      badge.textContent = layerState === "live" ? "حي ✓" :
        (layerState === "partial" ? "جزئي" : (layerState === "error" ? "تعذّر الاتصال" : "لا توجد إشارة"));
    }
  }

  function getRegistryPanel() {
    var panel = document.getElementById("yosinLayerRegistry");
    if (panel) return panel;
    var host = document.querySelector(".sidebar");
    if (!host) return null;
    panel = document.createElement("section");
    panel.id = "yosinLayerRegistry";
    panel.className = "yosin-registry";
    panel.innerHTML = '<div class="yrg-head"><b>سجل الطبقات الرسمي</b><span>48</span></div><div class="yrg-summary">جارٍ مطابقة الطبقات مع واجهات البيانات…</div><div class="yrg-list"></div>';
    var list = host.querySelector("#layerList");
    if (list && list.parentNode) list.parentNode.insertBefore(panel, list.nextSibling);
    else host.appendChild(panel);
    return panel;
  }

  var layerArabicNames = {
    yemen_governorates: "محافظات اليمن", geopolitical_incidents: "الحوادث الجيوسياسية",
    security_deployments: "الانتشار الأمني", diplomatic_missions: "البعثات الدبلوماسية",
    areas_of_interest: "مناطق الاهتمام", verified_field_reports: "التقارير الميدانية المعتمدة",
    civil_adsb: "الطيران المدني ADS-B", military_aviation_feed: "الطيران العسكري",
    air_corridors: "الممرات الجوية", airports_hubs: "المطارات والمحاور",
    flight_delays_notam: "تأخيرات الرحلات وإشعارات NOTAM", aviation_density_grid: "كثافة الحركة الجوية",
    red_sea_ais: "AIS البحر الأحمر", bab_el_mandeb_ais: "AIS باب المندب",
    gulf_of_aden_ais: "AIS خليج عدن", arabian_sea_gulf_ais: "AIS بحر العرب",
    ports_terminals: "الموانئ والمحطات", suez_chokepoints: "قناة السويس والمضائق",
    usgs_earthquakes: "الزلازل USGS", volcanic_activity: "النشاط البركاني",
    tsunami_advisories: "تحذيرات التسونامي", wildfires_thermal: "الحرائق والحرارة",
    floods_storms: "السيول والعواصف", fault_lines_ref: "الصدوع الجيولوجية",
    public_webcams_yemen_reg: "كاميرات اليمن العامة", port_cams_verified: "كاميرات الموانئ المعتمدة",
    traffic_cams_public: "كاميرات المرور العامة", weather_cams: "كاميرات الطقس",
    news_broadcast_nodes: "نقاط البث الإخباري", stream_health_overlay: "سلامة البث المباشر",
    tle_recon_sat: "الأقمار المدارية TLE", weather_sat_tracks: "أقمار الطقس",
    optical_imagery_index: "فهرس الصور البصرية", sar_radar_footprints: "بصمات رادار SAR",
    ground_stations: "المحطات الأرضية", orbit_coverage_belts: "نطاقات التغطية المدارية",
    maritime_risk_zones: "مناطق المخاطر البحرية", geo_alerts_feed: "خلاصة التنبيهات الجغرافية",
    sanctions_restrictions: "العقوبات والقيود", infrastructure_exposure: "تعرض البنية التحتية",
    cyber_comms_advisories: "تحذيرات الاتصالات السيبرانية", escalation_heatmap: "خريطة التصعيد",
    oil_terminals_ref: "محطات النفط المرجعية", lng_pipelines_ref: "خطوط الغاز المسال",
    refineries_hubs: "المصافي ومراكز الطاقة", bunker_fuel_ports: "موانئ وقود السفن",
    freight_route_indices: "مؤشرات مسارات الشحن", commodity_nodes: "عقد السلع الأساسية"
  };
  var categoryArabic = {
    events: "الأحداث", aviation: "الطيران", maritime: "الملاحة البحرية",
    seismic: "الزلازل", cams: "الكاميرات", satellite: "الأقمار الصناعية",
    threats: "التهديدات", markets: "الأسواق"
  };

  function loadLayerRegistry() {
    getJson("/api/v1/maps/layers").then(function (payload) {
      var panel = getRegistryPanel();
      if (!panel) return;
      var rows = Array.isArray(payload.items) ? payload.items : [];
      var adapters = rows.filter(function (item) {
        return item.provider_binding && item.provider_binding.map_adapter_available;
      });
      var summary = panel.querySelector(".yrg-summary");
      summary.textContent = rows.length + " / " + Number(payload.locked_count || 48) +
        " طبقة في السجل · " + adapters.length + " محولات معرفة · حالة التتبع الفعلية في لوحة المصدر أعلى الخريطة";
      var list = panel.querySelector(".yrg-list");
      var query = (document.getElementById("layerSearch") && document.getElementById("layerSearch").value || "").trim().toLowerCase();
      list.innerHTML = rows.filter(function (item) {
        var label = layerArabicNames[item.key] || item.key;
        return !query || (label + " " + item.key + " " + (item.provider || "")).toLowerCase().indexOf(query) >= 0;
      }).map(function (item) {
        var binding = item.provider_binding || {};
        var available = !!binding.map_adapter_available;
        var label = layerArabicNames[item.key] || item.key;
        var provider = binding.source_key || item.provider || "غير محدد";
        var stateLabel = available ? (item.key === "civil_adsb" ? "واجهة الطيران" : "واجهة السفن") :
          (binding.state === "context_only" ? "سياق إخباري فقط" :
          (binding.state === "ingest_only" ? "استيعاب فقط" :
          (binding.state === "reference_only" ? "مرجعي" : "غير موصول")));
        return '<div class="yrg-row"><div><b>' + escapeHtml(label) + '</b><small>' +
          escapeHtml(categoryArabic[item.category] || item.category) + ' · ' + escapeHtml(provider) +
          '</small></div><span class="' + (available ? "ready" : "pending") + '">' +
          escapeHtml(stateLabel) + '</span></div>';
      }).join("") || '<div class="yrg-empty">لا توجد طبقات مطابقة للبحث.</div>';
      panel.dataset.loaded = "true";
    }).catch(function (error) {
      var panel = getRegistryPanel();
      if (!panel) return;
      panel.querySelector(".yrg-summary").textContent = "تعذر تحميل سجل الطبقات من API v1";
      panel.querySelector(".yrg-list").textContent = String(error.message || error);
    });
  }

  function timestampMs(value) {
    if (value == null || value === "") return NaN;
    if (typeof value === "number" || /^\d+(?:\.\d+)?$/.test(String(value).trim())) {
      var numeric = Number(value);
      return numeric > 100000000000 ? numeric : numeric * 1000;
    }
    return Date.parse(String(value));
  }

  function removeLayerTracks(layerId) {
    var old = state.markers[layerId] || [];
    old.forEach(function (marker) {
      if (state.map && state.map.hasLayer(marker)) state.map.removeLayer(marker);
    });
    state.markers[layerId] = [];
    state.events = state.events.filter(function (item) { return item.layerId !== layerId; });
    var countNode = document.querySelector('.layer-row[data-layer="' + layerId + '"] .cnt');
    if (countNode) countNode.textContent = "0";
  }

  function addTrack(layerId, lat, lon, title, detail, source, observedAt, color, id) {
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) return false;
    var layer = layers.find(function (item) { return item.id === layerId; });
    if (!layer || !window.L || !state.map) return false;
    var trackId = layerId + ":" + String(id || (lat + ":" + lon));
    var previous = state.events.find(function (item) { return item.id === trackId; });
    if (previous) {
      var previousTime = timestampMs(previous.time);
      var nextTime = timestampMs(observedAt);
      if (!Number.isFinite(nextTime) || (Number.isFinite(previousTime) && nextTime <= previousTime)) return false;
      (state.markers[layerId] || []).forEach(function (oldMarker) {
        if (oldMarker._yosinTrackId === trackId && state.map.hasLayer(oldMarker)) state.map.removeLayer(oldMarker);
      });
      state.markers[layerId] = (state.markers[layerId] || []).filter(function (oldMarker) {
        return oldMarker._yosinTrackId !== trackId;
      });
      state.events = state.events.filter(function (item) { return item.id !== trackId; });
    }
    var marker = L.circleMarker([lat, lon], {
      radius: layerId === "flights" ? 5 : 6,
      color: color, weight: 1.5, opacity: 0.95,
      fillColor: color, fillOpacity: 0.72
    });
    var popup = '<div class="pop-title">' + escapeHtml(title || (layerId === "flights" ? "طائرة" : "سفينة")) + '</div>' +
      '<div class="pop-meta">' + escapeHtml(source) + '</div>' +
      '<div class="pop-detail">' + escapeHtml(detail || "لا تتوفر تفاصيل إضافية من المصدر.") + '</div>' +
      (observedAt ? '<div class="pop-meta">آخر إشارة AIS: ' + escapeHtml(observedAt) + '</div>' : '<div class="pop-meta">وقت إشارة فردية غير متاح من المصدر</div>') +
      '<div class="pop-coord">' + lat.toFixed(4) + ', ' + lon.toFixed(4) + '</div>';
    marker._yosinTrackId = trackId;
    marker.bindPopup(popup, { maxWidth: 320 });
    if (state.active[layerId] !== false) marker.addTo(state.map);
    state.markers[layerId] = state.markers[layerId] || [];
    state.markers[layerId].push(marker);
    state.events.push({
      id: trackId,
      layerId: layerId, layer: layer, lat: lat, lon: lon,
      name: title || "", nameEn: title || "", detail: detail || "",
      detailEn: detail || "", sev: "low", time: observedAt || new Date().toISOString(),
      source: source, url: "", live: true
    });
    var eventCount = document.getElementById("statEvents");
    if (eventCount) eventCount.textContent = String(state.events.length);
    var layerRow = document.querySelector('.layer-row[data-layer="' + layerId + '"] .cnt');
    if (layerRow) layerRow.textContent = String(state.markers[layerId].length);
    return true;
  }

  async function getJson(url) {
    var controller = new AbortController();
    var timeout = setTimeout(function () { controller.abort(); }, 18000);
    try {
      var response = await fetch(url, { cache: "no-store", credentials: "same-origin", signal: controller.signal });
      if (!response.ok) throw new Error("HTTP " + response.status);
      return await response.json();
    } finally {
      clearTimeout(timeout);
    }
  }

  function aircraftRows(payload, sequence) {
    if (sequence !== refreshSequence) return;
    var rows = Array.isArray(payload.items) ? payload.items : [];
    var count = 0;
    removeLayerTracks("flights");
    if (payload.cached || payload.status === "stale" || payload.status === "offline" || payload.status === "error") {
      updatePanel("aircraft", "الطيران المدني", payload.status || "stale", 0, payload.source, payload.updated_at, !!payload.cached || payload.status === "stale", payload.notice);
      return;
    }
    rows.forEach(function (item) {
      // Existing ADS-B adapter emits OpenSky-compatible state vectors:
      // [icao24, callsign, ..., longitude, latitude, altitude_m, ..., speed_mps, heading]
      var rawLon = Array.isArray(item) ? item[5] : item.longitude;
      var rawLat = Array.isArray(item) ? item[6] : item.latitude;
      if (rawLon == null || rawLat == null) return;
      var lon = Number(rawLon);
      var lat = Number(rawLat);
      var hex = Array.isArray(item) ? item[0] : (item.icao24 || item.hex);
      var callsign = Array.isArray(item) ? item[1] : (item.callsign || item.flight);
      var altitude = Array.isArray(item) ? item[7] : item.altitude_m;
      var speed = Array.isArray(item) ? item[9] : item.velocity;
      var heading = Array.isArray(item) ? item[10] : item.heading;
      var detail = [
        hex ? "ICAO " + hex : "",
        altitude != null ? "ارتفاع " + Math.round(Number(altitude)) + " م" : "",
        speed != null ? "سرعة " + Math.round(Number(speed) * (Array.isArray(item) ? 1 : 1)) + " م/ث" : "",
        heading != null ? "اتجاه " + Math.round(Number(heading)) + "°" : ""
      ].filter(Boolean).join(" · ");
      if (addTrack("flights", lat, lon, String(callsign || hex || "طائرة دون نداء"), detail, payload.source || "ADS-B", payload.updated_at, "#67d8ff", hex)) count++;
    });
    var status = payload.status || "unknown";
    var cached = !!payload.cached || status === "stale";
    updatePanel("aircraft", "الطيران المدني", status, count, payload.source, payload.updated_at, cached, payload.notice);
  }

  function vesselRows(payload, region, sequence) {
    if (sequence !== refreshSequence) return 0;
    var rows = Array.isArray(payload.items) ? payload.items : [];
    var count = 0;
    if (payload.cached || payload.stale || payload.status === "stale" || payload.status === "offline" || payload.status === "error") {
      updatePanel("ais-" + region.area, region.label, payload.status || "stale", 0, payload.source, payload.updated_at, !!payload.cached || !!payload.stale || payload.status === "stale", payload.notice);
      return 0;
    }
    // Keep the shared "ships" map layer but distinguish each region in the popup/status panel.
    rows.forEach(function (item) {
      if (item.latitude == null || item.longitude == null) return;
      var lat = Number(item.latitude), lon = Number(item.longitude);
      var observed = item.observed_at || item.seen || null;
      var observedMs = timestampMs(observed);
      var age = Number.isFinite(observedMs) ? (Date.now() - observedMs) / 1000 : Infinity;
      // Do not plot unknown-age or >30-minute positions as current live tracks.
      if (!Number.isFinite(observedMs) || !Number.isFinite(age) || age < -300 || age > 1800) return;
      var detail = [
        item.mmsi ? "MMSI " + item.mmsi : "",
        item.speed_knots != null ? "سرعة " + item.speed_knots + " عقدة" : "",
        item.course_degrees != null ? "مسار " + item.course_degrees + "°" : "",
        item.station ? "محطة " + item.station : "",
        region.label
      ].filter(Boolean).join(" · ");
      if (addTrack("ships", lat, lon, String(item.name || item.mmsi || "سفينة دون اسم"), detail, item.source || payload.source || "Open Waters AIS", observed, "#45e6c4", item.mmsi)) count++;
    });
    updatePanel("ais-" + region.area, region.label, payload.status, count, payload.source, payload.updated_at, !!payload.cached || !!payload.stale, payload.notice);
    return count;
  }

  async function refreshAircraft(sequence) {
    try {
      var payload = await getJson("/api/v1/tracks/aviation?lat=15.5&lon=47.5&radius=150");
      if (sequence !== refreshSequence) return;
      aircraftRows(payload, sequence);
    } catch (error) {
      if (sequence !== refreshSequence) return;
      removeLayerTracks("flights");
      state.status.flights = { state: "error", count: 0, note: String(error) };
      updatePanel("aircraft", "الطيران المدني", "error", 0, "ADSB.lol", null, false, error.message);
    }
  }

  async function refreshRegion(region, sequence) {
    try {
      var payload = await getJson("/api/v1/tracks/maritime?area=" + encodeURIComponent(region.area));
      if (sequence !== refreshSequence) return;
      vesselRows(payload, region, sequence);
    } catch (error) {
      if (sequence !== refreshSequence) return;
      updatePanel("ais-" + region.area, region.label, "error", 0, "Open Waters AIS", null, false, error.message);
    }
  }

  function refreshAll() {
    if (!state || !state.map) return;
    var sequence = ++refreshSequence;
    removeLayerTracks("ships");
    refreshAircraft(sequence);
    regions.forEach(function (region) { refreshRegion(region, sequence); });
    setTimeout(function () {
      var events = document.getElementById("statEvents");
      if (events) events.textContent = String(state.events.length);
      var live = document.getElementById("statLive");
      if (live) live.textContent = String(Object.keys(panelRows).filter(function (key) {
        var row = panelRows[key];
        return row && (row.status === "online" || row.status === "partial") && !row.cached && row.count > 0;
      }).length);
    }, 250);
  }

  function start() {
    state = window.__yogi;

    // Centralized Leaflet resize hook for the finalized three-column layout.
    function invalidateMapSize() {
      if (state && state.map && typeof state.map.invalidateSize === "function") {
        state.map.invalidateSize(true);
      }
    }

    // Recalculate after the page has fully loaded and whenever the viewport changes.
    window.addEventListener("load", function () {
      setTimeout(invalidateMapSize, 250);
    }, { once: true });
    window.addEventListener("resize", invalidateMapSize, { passive: true });
    if (document.readyState === "complete") {
      setTimeout(invalidateMapSize, 250);
    }
    if (!state || !state.map) return;
    var style = document.createElement("style");
    style.textContent = ".yosin-live-status{position:static!important;display:block;width:100%;max-width:100%;box-sizing:border-box;padding:0;color:#dbe8f7;background:transparent;border:0;box-shadow:none;backdrop-filter:none}" +
      ".yls-head{display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#d9e8f8;margin-bottom:6px}" +
      ".yls-head span{font:10px ui-monospace,monospace;color:#65d9ff}" +
      ".yls-body{display:grid;grid-template-columns:minmax(0,1fr);gap:7px;max-height:none;overflow:visible}" +
      ".yls-row{display:flex;justify-content:space-between;gap:10px;border-top:1px solid #1d3044;padding-top:5px;font-size:10px}" +
      ".yls-row b,.yls-row strong{display:block;font-size:10px}" +
      ".yls-row small{display:block;color:#8fa3bd;font-size:9px;margin-top:2px}" +
      ".yls-meta{text-align:left;flex:0 0 auto}" +
      ".yosin-registry{margin:10px 0;padding:9px;border:1px solid #20364a;border-radius:8px;background:rgba(7,15,25,.96);color:#dbe8f7}" +
      ".yrg-head{display:flex;justify-content:space-between;font-size:11px;color:#d9e8f8}" +
      ".yrg-head span{color:#63d8ff;font:11px ui-monospace,monospace}" +
      ".yrg-summary{margin:5px 0 7px;color:#91a7bf;font-size:9px;line-height:1.6}" +
      ".yrg-list{display:grid;gap:4px;max-height:230px;overflow:auto}" +
      ".yrg-row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:5px 0;border-top:1px solid #1b2d40}" +
      ".yrg-row b{display:block;font-size:10px}.yrg-row small{display:block;color:#8298b2;font-size:9px;margin-top:2px}" +
      ".yrg-row>span{flex:0 0 auto;font-size:9px}.yrg-row .ready{color:#f5c66b}.yrg-row .pending{color:#91a7bf}.yrg-empty{padding:8px;color:#91a7bf;font-size:10px}" +
      "@media(max-width:640px){.yls-body{gap:6px}.yrg-list{max-height:180px}}";
    document.head.appendChild(style);
    getStatusPanel();
    loadLayerRegistry();
    var search = document.getElementById("layerSearch");
    if (search) search.addEventListener("input", loadLayerRegistry);
    refreshAll();
    timers.push(setInterval(refreshAll, 90000));
    // Existing refresh button also refreshes the server-backed live tracks.
    var refreshButton = document.getElementById("btnRefresh");
    if (refreshButton) refreshButton.addEventListener("click", function () { setTimeout(refreshAll, 50); });

    // Recalculate Leaflet dimensions after the three-column layout settles.
    if (state && state.map && typeof state.map.invalidateSize === "function") {
      setTimeout(function () {
        state.map.invalidateSize({ pan: false, debounceMoveend: true });
      }, 200);
    }

    // Keep the map correctly sized when the layout or viewport changes.
    var mapWrap = document.querySelector(".map-wrap");
    if (mapWrap && typeof ResizeObserver !== "undefined") {
      var mapResizeObserver = new ResizeObserver(function () {
        if (state && state.map && typeof state.map.invalidateSize === "function") {
          state.map.invalidateSize({ pan: false, debounceMoveend: true });
        }
      });
      mapResizeObserver.observe(mapWrap);
      timers.push(mapResizeObserver);
    }

    window.addEventListener("beforeunload", function () {
      timers.forEach(function (timer) {
        if (timer && typeof timer.disconnect === "function") timer.disconnect();
        else clearInterval(timer);
      });
    });
  }

  // This file is loaded with defer. At that point the document is often
  // "interactive" but the inline dashboard boot handler has not run yet.
  // Wait for DOMContentLoaded so window.__yogi and its Leaflet map exist.
  if (document.readyState === "loading" || document.readyState === "interactive") {
    document.addEventListener("DOMContentLoaded", start, { once: true });
  } else {
    start();
  }
})();