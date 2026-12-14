/* YOSIN Ar — verified live aircraft layer (OpenSky ADS-B) */
(function () {
  "use strict";
  if (typeof L === "undefined" || typeof map === "undefined") return;
  var layer = L.layerGroup().addTo(map), visible = true, lastPayload = null;
  var esc = function (v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
  }); };
  var style = document.createElement("style");
  style.textContent = ".yr-live-panel{background:rgba(5,13,23,.96);color:#cfe3f5;border:1px solid #24516b;border-radius:9px;padding:10px 12px;min-width:210px;box-shadow:0 5px 22px #0009;font:12px/1.6 Segoe UI,Tahoma,sans-serif;direction:rtl}.yr-live-head{display:flex;align-items:center;justify-content:space-between;gap:12px;color:#00e5ff;font-weight:800;margin-bottom:5px}.yr-live-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:#2dff8a;margin-left:5px;box-shadow:0 0 8px #2dff8a}.yr-live-row{display:flex;align-items:center;gap:7px;margin-top:6px}.yr-live-panel button{background:#12263c;color:#cfe3f5;border:1px solid #24516b;border-radius:5px;padding:4px 8px;cursor:pointer}.yr-live-panel a{color:#00e5ff;text-decoration:none}.yr-live-meta{color:#86a3bb;font-size:10px;margin-top:5px}.yr-live-plane{font-size:17px;color:#00e5ff;text-shadow:0 0 7px #00e5ff}@media(max-width:600px){.yr-live-panel{min-width:185px;padding:8px 10px}}";
  document.head.appendChild(style);
  var control = L.control({position:"bottomright"});
  control.onAdd = function () {
    var box = L.DomUtil.create("div", "yr-live-control");
    box.innerHTML = '<div class="yr-live-panel"><div class="yr-live-head"><span><i class="yr-live-dot"></i>الطيران المرصود فعلياً</span><span id="yrLiveCount">—</span></div><div id="yrLiveStatus">جارٍ الاتصال بمصدر ADS-B…</div><div class="yr-live-row"><label><input id="yrLiveToggle" type="checkbox" checked> إظهار الطائرات</label><button id="yrLiveRefresh" type="button">تحديث</button></div><div class="yr-live-meta">المصدر: <a href="https://opensky-network.org/" target="_blank" rel="noopener">OpenSky Network</a></div><div class="yr-live-meta" id="yrLiveTime">النطاق: البحر الأحمر وخليج عدن وشبه الجزيرة العربية</div></div>';
    L.DomEvent.disableClickPropagation(box); L.DomEvent.disableScrollPropagation(box); return box;
  };
  control.addTo(map);
  function render(payload) {
    lastPayload = payload; layer.clearLayers();
    (payload.aircraft || []).forEach(function (a) {
      var heading = Number.isFinite(a.heading) ? a.heading : 0;
      var icon = L.divIcon({className:"",html:'<div class="yr-live-plane" style="transform:rotate('+heading+'deg)">▲</div>',iconSize:[20,20],iconAnchor:[10,10]});
      var marker = L.marker([a.latitude,a.longitude],{icon:icon});
      var altitude = a.altitude_m == null ? "غير متاح" : Math.round(a.altitude_m)+" م";
      var speed = a.velocity_ms == null ? "غير متاح" : Math.round(a.velocity_ms*3.6)+" كم/س";
      marker.bindPopup('<div class="popup-card"><h4>✈ '+esc(a.callsign || a.icao24 || "طائرة")+'</h4>الدولة: '+esc(a.origin_country || "غير محدد")+'<br>الارتفاع: '+altitude+'<br>السرعة: '+speed+'<br>الحالة: '+(a.on_ground ? "على الأرض" : "في الجو")+'<br><small>المصدر: OpenSky ADS-B · ICAO24: '+esc(a.icao24)+'</small></div>');
      layer.addLayer(marker);
    });
    if (!visible) map.removeLayer(layer);
    var count=document.getElementById("yrLiveCount"), status=document.getElementById("yrLiveStatus"), time=document.getElementById("yrLiveTime");
    if(count) count.textContent=String(payload.count || 0);
    if(status) status.textContent=payload.status==="stale" ? "بيانات مخزنة مؤقتاً — تعذر التحديث" : (payload.count ? "استقبال ADS-B · بيانات فعلية" : "المصدر متصل؛ لا توجد طائرات مرئية حالياً");
    if(time) time.textContent="آخر رصد من المصدر: "+(payload.updated_at ? new Date(payload.updated_at).toLocaleString("ar") : "غير متاح")+(payload.cache_age_seconds ? " · عمر البيانات "+Math.round(payload.cache_age_seconds/60)+" د" : "");
  }
  async function load() {
    var status=document.getElementById("yrLiveStatus");
    if(status && !lastPayload) status.textContent="جارٍ جلب بيانات الطيران…";
    try {
      var response=await fetch("/api/live/aircraft",{cache:"no-store"}), payload=await response.json();
      if(!response.ok) throw new Error(payload.detail || "المصدر غير متاح");
      render(payload);
    } catch(error) { if(status) status.textContent="تعذر الاتصال بمصدر الطيران: "+error.message; }
  }
  document.addEventListener("change",function(e){if(e.target && e.target.id==="yrLiveToggle"){visible=e.target.checked;visible?layer.addTo(map):map.removeLayer(layer);}});
  document.addEventListener("click",function(e){if(e.target && e.target.id==="yrLiveRefresh") load();});
  load(); setInterval(load,90000);
})();