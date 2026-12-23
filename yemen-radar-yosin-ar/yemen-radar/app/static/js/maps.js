/* الخرائط الأربع المستقلة + الموحدة — رادار YOSIN Ar */
(function () {
  "use strict";
  const YR = window.YR;
  const MAPS = {
    conflict: {
      title: "خريطة الصراع والأحداث",
      layers: ["conflict", "hotspots", "missiles", "drones", "protests", "yemenalerts", "ucdp", "bases", "nuclear", "sanctions", "jamming", "straits"],
      center: [15.5, 45], zoom: 5,
    },
    airspace: {
      title: "خريطة المجال الجوي والفضاء",
      layers: ["flights", "milactivity", "flightdelays", "aeremergency", "orbital", "spaceports", "satellite", "daynight"],
      center: [15.5, 45], zoom: 5,
    },
    ships: {
      title: "خريطة السفن والملاحة",
      layers: ["ships", "shipping", "straits", "cables", "water", "jamming"],
      center: [15.5, 45], zoom: 5,
    },
    earth: {
      title: "خريطة الأرض والبيئة",
      layers: ["natural", "fires", "weather", "climate", "water", "disease", "radiation", "displacement", "netoutages", "terrain", "roads", "pipelines", "storage", "minerals", "industry", "economy", "fragility", "resilience", "fuel", "datacenters", "gamma", "cameras", "cyberthreats", "cyberincidents", "yemen_priority"],
      center: [15.5, 45], zoom: 5,
    },
    unified: {
      title: "الخريطة الموحدة — جميع الطبقات",
      layers: null, // كل الطبقات
      center: [15.5, 45], zoom: 4,
    },
  };

  let allLayers = [];
  let map = null;
  let current = "conflict";
  let active = {};
  let markers = {};
  let cache = {};

  function initMap() {
    map = YR.makeMap("bigMap", { center: [15.5, 45], zoom: 5, base: "dark" });
    const sel = document.getElementById("mapBasemap");
    sel.innerHTML = Object.keys(YR.BASEMAPS).map(k => `<option value="${k}">${YR.BASEMAPS[k].name}</option>`).join("");
    YR.bindBasemap(map, sel);
  }

  function layerSet() {
    const cfg = MAPS[current];
    if (!cfg.layers) return allLayers;
    return allLayers.filter(l => cfg.layers.includes(l.id));
  }

  function renderLayerList() {
    const q = (document.getElementById("mapLayerSearch").value || "").trim().toLowerCase();
    const list = layerSet().filter(l => !q || (l.ar + " " + l.en + " " + l.id).toLowerCase().includes(q));
    document.getElementById("mapLayerCount").textContent = list.length + " طبقة";
    document.getElementById("mapLayerList").innerHTML = list.map(l => `
      <label class="item" style="display:flex;gap:8px;cursor:pointer">
        <input type="checkbox" data-layer="${YR.esc(l.id)}" ${active[l.id] ? "checked" : ""}
               style="width:15px;height:15px;margin-top:2px;accent-color:#00e5ff">
        <span style="flex:1;min-width:0">
          <span class="item-title" style="display:block">${l.icon || "•"} ${YR.esc(l.ar)}</span>
          <span class="item-meta"><span class="tag ${l.kind === "live" ? "green" : l.kind === "hybrid" ? "orange" : l.kind === "base" ? "cyan" : "gray"}">${l.kind}</span></span>
        </span>
      </label>`).join("") || '<div class="empty">لا توجد طبقات</div>';
    document.getElementById("mapLayerList").querySelectorAll("[data-layer]").forEach(cb => {
      cb.addEventListener("change", () => {
        active[cb.dataset.layer] = cb.checked;
        if (cb.checked) loadLayer(cb.dataset.layer);
        else clearLayer(cb.dataset.layer);
      });
    });
  }

  function clearLayer(id) {
    if (markers[id]) { map.removeLayer(markers[id]); delete markers[id]; }
  }

  async function loadLayer(id) {
    const layer = allLayers.find(l => l.id === id);
    if (!layer || layer.kind === "base") return;
    if (cache[id]) { drawLayer(id, cache[id]); return; }
    try {
      const d = await YR.api(`/api/layers/${encodeURIComponent(id)}/data`);
      cache[id] = d;
      drawLayer(id, d);
    } catch (e) { /* تجاهل بصمت */ }
  }

  function drawLayer(id, d) {
    clearLayer(id);
    const layer = allLayers.find(l => l.id === id);
    if (!layer || !d || !d.items || !d.items.length) return;
    const color = layer.color || "#00e5ff";
    const g = L.layerGroup();
    d.items.forEach(it => {
      if (it.lat == null || it.lon == null) return;
      const mk = L.circleMarker([it.lat, it.lon], {
        radius: 5, color: color, fillColor: color, fillOpacity: 0.55, weight: 1.5,
      });
      mk.bindPopup(`<b>${YR.esc(it.title || layer.ar)}</b><br>${YR.esc(it.detail || "")}`);
      g.addLayer(mk);
    });
    g.addTo(map);
    markers[id] = g;
  }

  function switchMap(key) {
    current = key;
    const cfg = MAPS[key];
    document.getElementById("mapTitle").textContent = cfg.title;
    map.setView(cfg.center, cfg.zoom);
    // إعادة تعيين التفعيل
    active = {};
    layerSet().forEach(l => { active[l.id] = l.kind !== "base"; });
    Object.keys(markers).forEach(k => clearLayer(k));
    renderLayerList();
    layerSet().filter(l => active[l.id] && l.kind !== "base").slice(0, 10).forEach(l => loadLayer(l.id));
  }

  document.addEventListener("DOMContentLoaded", async () => {
    initMap();
    try {
      const d = await YR.api("/api/layers");
      allLayers = d.layers;
    } catch (e) { YR.toast("تعذر تحميل الطبقات", "err"); return; }
    document.querySelectorAll("#mapTabs .tab").forEach(t => {
      t.addEventListener("click", () => {
        document.querySelectorAll("#mapTabs .tab").forEach(x => x.classList.remove("active"));
        t.classList.add("active");
        switchMap(t.dataset.map);
      });
    });
    document.getElementById("mapLayerSearch").addEventListener("input", renderLayerList);
    document.getElementById("mapRefresh").addEventListener("click", () => {
      cache = {};
      layerSet().filter(l => active[l.id] && l.kind !== "base").forEach(l => loadLayer(l.id));
      YR.toast("تم التحديث", "ok");
    });
    switchMap("conflict");
  });
})();
