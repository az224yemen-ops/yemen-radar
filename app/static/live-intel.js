/* YOSIN Ar — ADSB.lol live ADS-B display. Source data only; no synthetic tracks. */
(function(){
  if(typeof L==="undefined"||typeof map==="undefined")return;
  var layer=L.layerGroup().addTo(map),enabled=true,busy=false;
  window.toggleRealAircraft=function(btn){
    enabled=!enabled;
    if(enabled){layer.addTo(map);status("جارٍ تحديث بيانات الحركة الجوية الحقيقية…");refresh();}
    else{map.removeLayer(layer);status("تم إخفاء طبقة الطيران الحقيقي");}
    var toggle=document.getElementById("yrAdsbToggle");if(toggle)toggle.checked=enabled;
    if(btn)btn.textContent=enabled?"إخفاء الحركة الجوية":"تتبع الحركة الجوية";
  };
  var host=document.getElementById("layersBox");
  var panel=document.createElement("section");
  panel.className="yr-adsb-panel";
  panel.innerHTML='<button class="yr-adsb-heading" id="yrAdsbExpand" type="button" aria-expanded="false"><span>✈ الطيران المدني — ADS-B</span><span id="yrAdsbStatus">جارٍ الاتصال بالمصدر…</span><span class="yr-adsb-chevron">⌄</span></button><div class="yr-adsb-details" id="yrAdsbDetails" hidden><div class="yr-adsb-actions"><label><input id="yrAdsbToggle" type="checkbox" checked> إظهار الطبقة</label><button id="yrAdsbRefresh" type="button">تحديث</button></div><small>المصدر: <a href="https://www.adsb.lol/docs/open-data/api" target="_blank" rel="noopener">ADSB.lol</a> · تتغير منطقة الرصد مع مركز الخريطة · ODbL 1.0</small></div>';
  if(host){host.appendChild(panel);}
  var css=document.createElement("style");
  css.textContent="#layersBox .yr-adsb-panel{margin-top:7px;border:1px solid #24516b;border-radius:6px;overflow:hidden;background:#071321;color:#cfe3f5;font:11px/1.6 Segoe UI,Tahoma,sans-serif}#layersBox .yr-adsb-heading{width:100%;display:flex;align-items:center;gap:7px;padding:7px 8px;background:#0c1c2b;border:0;color:#00d9ef;text-align:right;cursor:pointer;font-size:11px}#layersBox #yrAdsbStatus{margin-inline-start:auto;color:#a8bdce;font-size:10px}#layersBox .yr-adsb-chevron{color:#7f9caf}#layersBox .yr-adsb-details{padding:7px 8px;background:#091522}#layersBox .yr-adsb-actions{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:2px 0 6px}#layersBox .yr-adsb-actions label{display:flex;align-items:center;gap:5px}#layersBox .yr-adsb-actions button{background:#12263c;border:1px solid #24516b;color:#cfe3f5;padding:3px 8px;border-radius:5px}#layersBox .yr-adsb-panel small{color:#86a3bb}#layersBox .yr-adsb-panel a{color:#00e5ff}.yr-adsb-plane{font-size:17px;color:#00e5ff;text-shadow:0 0 7px #00e5ff}";
  document.head.appendChild(css);
  document.addEventListener("click",function(e){if(e.target&&e.target.closest("#yrAdsbExpand")){var d=document.getElementById("yrAdsbDetails"),b=document.getElementById("yrAdsbExpand"),open=d.hidden;d.hidden=!open;b.setAttribute("aria-expanded",String(open));var ch=b.querySelector(".yr-adsb-chevron");if(ch)ch.textContent=open?"⌃":"⌄";}});
  function status(s){var e=document.getElementById("yrAdsbStatus");if(e)e.textContent=s;}
  function safe(v){return String(v==null?"":v).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  function updateFlightsLayer(data){
    var states=data.states||[];layer.clearLayers();var count=0;
    states.forEach(function(s){
      if(!Array.isArray(s)||s.length<11||s[5]==null||s[6]==null)return;
      var lat=Number(s[6]),lon=Number(s[5]);if(!Number.isFinite(lat)||!Number.isFinite(lon))return;
      var hdg=Number.isFinite(s[10])?s[10]:0;
      var icon=L.divIcon({className:"",html:'<span class="yr-adsb-plane" style="display:block;transform:rotate('+hdg+'deg)">▲</span>',iconSize:[20,20],iconAnchor:[10,10]});
      var pop='<div class="popup-card"><b>✈ '+safe((s[1]||"").trim()||s[0])+'</b><br>التسجيل: '+safe(s[2]||"غير محدد")+'<br>الارتفاع: '+(s[7]==null?"غير متاح":Math.round(s[7])+" م")+'<br>السرعة: '+(s[9]==null?"غير متاحة":Math.round(s[9]*3.6)+" كم/س")+'<br><small>ADSB.lol · ICAO24: '+safe(s[0])+'</small></div>';
      L.marker([lat,lon],{icon:icon}).bindPopup(pop).addTo(layer);count++;
    });
    if(!enabled)map.removeLayer(layer);
    var stamp=data.fetched_at?new Date(data.fetched_at).toLocaleTimeString("ar"):"";
    status(count+" طائرة ضمن نطاق الخريطة · "+(data.cached?"مخزنة مؤقتاً":"استجابة الخادم")+" · "+stamp+(data.status==="stale"?" · آخر بيانات متاحة":""));
  }
  window.updateFlightsLayer=updateFlightsLayer;
  window.markSourceDown=function(source){
    if(source==="flights")status("مصدر الطيران غير متاح حالياً؛ لم تُعرض بيانات قديمة على أنها مباشرة.");
  };
  async function refresh(){
    if(busy)return;busy=true;status("جارٍ جلب بيانات ADSB.lol…");
    try{
      var center=map.getCenter();
      var url="/api/flights?lat="+encodeURIComponent(center.lat.toFixed(3))+"&lon="+encodeURIComponent(center.lng.toFixed(3))+"&radius=250";
      var response=await fetch(url,{cache:"no-store"});
      if(!response.ok)throw new Error("HTTP "+response.status);
      updateFlightsLayer(await response.json());
    }catch(err){status("تعذر الوصول إلى مصدر ADSB.lol. لن نعرض مواقع طائرات وهمية.");}
    finally{busy=false;}
  }
  document.addEventListener("change",function(e){if(e.target&&e.target.id==="yrAdsbToggle"){enabled=e.target.checked;enabled?layer.addTo(map):map.removeLayer(layer);}});
  document.addEventListener("click",function(e){if(e.target&&e.target.id==="yrAdsbRefresh")refresh();});
  refresh();
  map.on("moveend",function(){if(enabled)refresh();});
  setInterval(function(){if(enabled)refresh();},60000);
})();

/* NASA EONET natural hazards: source-backed public events only. */
(function(){
  if(typeof L==="undefined"||typeof map==="undefined")return;
  var layer=L.layerGroup(),enabled=false,busy=false;
  var host=document.getElementById("layersBox");if(!host)return;
  var panel=document.createElement("section");panel.className="yr-eonet-panel";
  panel.innerHTML='<div class="yr-eonet-head"><b>🌋 الكوارث الطبيعية — NASA EONET</b><span id="yrEonetStatus">لم يتم التحديث بعد</span></div><div class="yr-eonet-actions"><label><input id="yrEonetToggle" type="checkbox"> إظهار الأحداث</label><button id="yrEonetRefresh" type="button">تحديث</button></div><div class="yr-eonet-filters"><label>النوع <select id="yrEonetCategory"><option value="">كل الأنواع</option></select></label><label>الفترة <select id="yrEonetPeriod"><option value="all">كل الفترات</option><option value="1">24 ساعة</option><option value="7">7 أيام</option><option value="30">30 يوماً</option></select></label></div><small>المصدر: <a href="https://eonet.gsfc.nasa.gov/" target="_blank" rel="noopener">NASA EONET</a> · أحداث طبيعية منشورة علناً؛ المواقع كما يوفرها المصدر.</small>';
  host.appendChild(panel);
  var css=document.createElement("style");
  css.textContent="#layersBox .yr-eonet-panel{margin-top:7px;padding:8px;border:1px solid #31513f;border-radius:6px;background:#091a18;color:#cfe3f5;font:11px/1.6 Segoe UI,Tahoma,sans-serif}#layersBox .yr-eonet-head{display:flex;gap:8px;justify-content:space-between;align-items:center;color:#8de0ae}#layersBox #yrEonetStatus{font-size:9px;color:#9fb5aa}#layersBox .yr-eonet-actions{display:flex;justify-content:space-between;align-items:center;margin:6px 0}#layersBox .yr-eonet-actions label{display:flex;gap:5px;align-items:center}#layersBox .yr-eonet-actions button{background:#122b25;border:1px solid #37604a;color:#d7eee0;border-radius:4px;padding:3px 8px}#layersBox .yr-eonet-filters{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:6px 0}#layersBox .yr-eonet-filters label{display:flex;flex-direction:column;gap:3px;color:#9bb4a7;font-size:10px}#layersBox .yr-eonet-filters select{min-width:0;width:100%;background:#10251f;color:#d7eee0;border:1px solid #37604a;border-radius:4px;padding:4px;font-size:10px}#layersBox .yr-eonet-panel small{color:#9bb4a7}#layersBox .yr-eonet-panel a{color:#8de0ae}";
  document.head.appendChild(css);
  var allEvents=[];
  function status(t){var el=document.getElementById("yrEonetStatus");if(el)el.textContent=t;}
  function esc(v){return String(v==null?"":v).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  function drawEvents(){
    layer.clearLayers();
    var category=document.getElementById("yrEonetCategory").value;
    var days=document.getElementById("yrEonetPeriod").value;
    var cutoff=days==="all"?0:Date.now()-Number(days)*86400000,shown=0;
    allEvents.forEach(function(e){
      var date=Date.parse(e.date||"");
      if(category&&e.category!==category)return;
      if(cutoff&&(!Number.isFinite(date)||date<cutoff))return;
      var lat=Number(e.latitude),lon=Number(e.longitude);
      if(!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180)return;
      var html='<div class="popup-card"><b>'+esc(e.title)+'</b><br>النوع: '+esc(e.category)+'<br>تاريخ المصدر: '+esc(e.date||"غير متاح")+'<br><small>NASA EONET · إحداثيات الحدث كما وردت في المصدر</small>'+(e.source_url?'<br><a href="'+esc(e.source_url)+'" target="_blank" rel="noopener noreferrer">المصدر الأصلي ↗</a>':"")+(e.url?'<br><a href="'+esc(e.url)+'" target="_blank" rel="noopener noreferrer">سجل الحدث ↗</a>':"")+'</div>';
      L.circleMarker([lat,lon],{radius:6,color:"#78d69a",weight:2,fillColor:"#276b49",fillOpacity:.9}).bindPopup(html).addTo(layer);shown++;
    });
    if(enabled)layer.addTo(map);
    status(shown+" من "+allEvents.length+" حدثاً · حسب التصفية");
  }
  async function refresh(){
    if(busy)return;busy=true;status("جارٍ جلب بيانات NASA…");
    try{
      var r=await fetch("/api/live/earth-events",{cache:"no-store"});if(!r.ok)throw new Error("HTTP "+r.status);
      var data=await r.json(),events=data.events||[];allEvents=events;
      var select=document.getElementById("yrEonetCategory"),previous=select.value;
      var categories=Array.from(new Set(events.map(function(e){return e.category||"حدث طبيعي";}))).sort();
      select.innerHTML='<option value="">كل الأنواع</option>'+categories.map(function(v){return '<option value="'+esc(v)+'">'+esc(v)+'</option>';}).join('');
      if(categories.indexOf(previous)>=0)select.value=previous;
      drawEvents();
      var stamp=data.fetched_at?new Date(data.fetched_at).toLocaleTimeString("ar"):"";
      status(events.length+" حدثاً · "+(data.cached?"مخزن مؤقتاً":"تحديث من NASA")+" · "+stamp+(data.stale?" · آخر نسخة متاحة":""));
    }catch(err){status("المصدر غير متاح؛ لا توجد بيانات جديدة.");}
    finally{busy=false;}
  }
  document.getElementById("yrEonetToggle").addEventListener("change",function(e){enabled=e.target.checked;if(enabled)layer.addTo(map);else map.removeLayer(layer);});
  document.getElementById("yrEonetRefresh").addEventListener("click",refresh);
  document.getElementById("yrEonetCategory").addEventListener("change",drawEvents);
  document.getElementById("yrEonetPeriod").addEventListener("change",drawEvents);
  refresh();setInterval(refresh,900000);
})();

/* MyShipTracking AIS: real positions from the server proxy only. */
(function(){
  var select=document.getElementById("marineAreaSelect");
  var refreshButton=document.getElementById("marineRefresh");
  var showButton=document.getElementById("marineShowMap");
  var statusEl=document.getElementById("marinePanelStatus");
  var statsEl=document.getElementById("marinePanelStats");
  var feedEl=document.getElementById("marinePanelFeed");
  if(!select||!refreshButton||!statusEl||!statsEl||!feedEl)return;

  var busy=false,lastPayload=null;
  var vesselLayer=(typeof L!=="undefined")?L.layerGroup():null;
  var areaViews={
    gulf_aden:{center:[12.7,48.0],zoom:6},
    red_sea:{center:[20.0,38.0],zoom:5},
    arabian_sea:{center:[16.5,57.0],zoom:5},
    oman_gulf:{center:[24.0,58.0],zoom:6}
  };
  function esc(v){
    return String(v==null?"":v).replace(/[&<>"']/g,function(c){
      return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];
    });
  }
  function stamp(v){
    if(!v)return "غير متاح";
    var d=new Date(v);
    return Number.isNaN(d.getTime())?esc(v):d.toLocaleString("ar",{timeZone:"UTC",hour12:false})+" UTC";
  }
  function showError(message){
    statusEl.textContent="تعذر تحديث AIS: "+message;
    statsEl.innerHTML="";
    feedEl.innerHTML='<p class="muted">لم يتم استلام بيانات سفن. لن تُعرض مواقع تقديرية.</p>';
  }
  function draw(payload){
    var vessels=Array.isArray(payload.vessels)?payload.vessels:[];
    if(vesselLayer)vesselLayer.clearLayers();
    vessels.forEach(function(v){
      var lat=Number(v.latitude),lon=Number(v.longitude);
      if(!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180)return;
      if(vesselLayer){
        var marker=L.circleMarker([lat,lon],{radius:5,color:"#45c8ff",weight:2,fillColor:"#087da5",fillOpacity:.9});
        marker.bindPopup('<b>'+esc(v.name||"سفينة دون اسم")+'</b><br>MMSI: '+esc(v.mmsi||"غير متاح")+
          '<br>السرعة: '+esc(v.speed_knots==null?"غير متاحة":v.speed_knots+" عقدة")+
          '<br>الاتجاه: '+esc(v.course_degrees==null?"غير متاح":v.course_degrees+"°")+
          '<br>آخر استقبال AIS: '+stamp(v.observed_at)+'<br><small>MyShipTracking · AIS أرضي</small>');
        marker.addTo(vesselLayer);
      }
    });
    statsEl.innerHTML=
      '<article class="monitorCard"><b>'+vessels.length+'</b><small>سفن مستلمة من المصدر</small></article>'+
      '<article class="monitorCard"><b>'+esc(payload.coverage||"—")+'</b><small>منطقة الرصد</small></article>'+
      '<article class="monitorCard"><b>'+stamp(payload.observed_at)+'</b><small>أحدث وقت استقبال ضمن النتائج</small></article>';
    if(!vessels.length){
      feedEl.innerHTML='<p class="muted">اتصل المصدر، لكنه لم يُرجع مواقع سفن حديثة ضمن هذه المنطقة. لا يعني ذلك وجود سفن أو عدم وجودها خارج تغطية AIS الأرضي.</p>';
    }else{
      feedEl.innerHTML=vessels.slice(0,100).map(function(v){
        return '<article class="card"><div><b>'+esc(v.name||"سفينة دون اسم")+'</b>'+
          '<p>MMSI: '+esc(v.mmsi||"غير متاح")+' · النوع: '+esc(v.vessel_type||"غير محدد")+'</p>'+
          '<small>السرعة: '+esc(v.speed_knots==null?"—":v.speed_knots+" عقدة")+
          ' · الاتجاه: '+esc(v.course_degrees==null?"—":v.course_degrees+"°")+
          ' · الاستقبال: '+stamp(v.observed_at)+'</small></div></article>';
      }).join("");
    }
    var mode=payload.cached?"بيانات مخزنة مؤقتاً":"استجابة جديدة";
    statusEl.textContent=(payload.status==="online"?"متصل":"الحالة: "+payload.status)+
      " · "+vessels.length+" سفينة · "+mode+" · جلب "+stamp(payload.fetched_at);
  }
  async function refresh(){
    if(busy)return;
    busy=true;refreshButton.disabled=true;refreshButton.textContent="جارٍ التحديث…";
    statusEl.textContent="جارٍ الاتصال بخادم المرصد ومصدر MyShipTracking…";
    try{
      var area=select.value||"gulf_aden";
      var response=await fetch("/api/live/ais/myshiptracking?area="+encodeURIComponent(area),{cache:"no-store"});
      var payload=await response.json().catch(function(){return {};});
      if(!response.ok)throw new Error(payload.detail||("HTTP "+response.status));
      if(payload.status==="unconfigured")throw new Error(payload.message||"مفتاح API غير مضبوط في الخادم");
      if(payload.status==="error")throw new Error(payload.message||payload.code||"رفض المصدر الطلب");
      lastPayload=payload;draw(payload);
    }catch(err){
      showError(err&&err.message?err.message:"خطأ اتصال غير معروف");
    }finally{
      busy=false;refreshButton.disabled=false;refreshButton.textContent="تحديث AIS الآن";
    }
  }
  refreshButton.addEventListener("click",refresh);
  select.addEventListener("change",refresh);
  if(showButton)showButton.addEventListener("click",function(){
    if(!lastPayload){refresh();return;}
    if(typeof map==="undefined"||!map){statusEl.textContent="تعذر العثور على الخريطة الرئيسية.";return;}
    if(vesselLayer){
      vesselLayer.addTo(map);
      var view=areaViews[select.value]||areaViews.gulf_aden;
      var tab=document.querySelector('#tabs button[data-panel="mapPanel"]');
      if(tab)tab.click();
      map.setView(view.center,view.zoom);
      setTimeout(function(){
        map.invalidateSize(true);
        if(vesselLayer.getLayers().length)map.fitBounds(vesselLayer.getBounds().pad(0.18),{maxZoom:8});
        statusEl.textContent="تم عرض "+vesselLayer.getLayers().length+" موقع سفينة على الخريطة.";
      },220);
      showButton.textContent="إخفاء السفن من الخريطة";
      showButton.onclick=function(){
        map.removeLayer(vesselLayer);
        showButton.textContent="إظهار السفن على الخريطة";
        showButton.onclick=null;
      };
    }
  });
  refresh();
})();
