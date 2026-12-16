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


/* Global marine layer control. No vessel positions are drawn until a licensed,
   policy-compliant AIS feed is configured; never synthesize ship locations. */
(function(){
  var host=document.getElementById("layersBox");if(!host||document.getElementById("yrMarinePanel"))return;
  var panel=document.createElement("section");panel.id="yrMarinePanel";
  panel.innerHTML='<div class="yr-marine-head"><b>🚢 الملاحة البحرية العالمية — AIS</b><span id="yrMarineStatus">غير موصول</span></div><div class="yr-marine-actions"><label><input id="yrMarineToggle" type="checkbox"> إظهار طبقة السفن</label><button id="yrMarineRefresh" type="button">فحص الحالة</button></div><div class="yr-marine-meta"><span>نوع البيانات: مواقع AIS للسفن التجارية</span><span>التغطية: عالمية حسب استقبال المصدر</span><span>التحديث: يتطلب وصلة AIS مباشرة مرخّصة</span></div><small>لا توجد حالياً وصلة AIS في الخادم. لن نعرض نقاطاً أو مسارات مصطنعة. التتبع الفردي الفوري للسفن غير متاح هنا؛ يمكن لاحقاً عرض بيانات ملاحة عامة مجمّعة أو متأخرة بعد ربط مصدر مرخّص.</small>';
  host.appendChild(panel);
  var css=document.createElement("style");css.textContent="#layersBox #yrMarinePanel{margin-top:7px;padding:8px;border:1px solid #31566a;border-radius:6px;background:#091725;color:#d5e5ef;font:11px/1.6 Segoe UI,Tahoma,sans-serif}#layersBox .yr-marine-head{display:flex;justify-content:space-between;gap:6px;align-items:center;color:#8bd8e8}#layersBox #yrMarineStatus{font-size:9px;color:#e0bd78}#layersBox .yr-marine-actions{display:flex;justify-content:space-between;align-items:center;margin:6px 0}#layersBox .yr-marine-actions label{display:flex;gap:5px;align-items:center}#layersBox .yr-marine-actions button{background:#122b3b;border:1px solid #31566a;color:#d5e5ef;border-radius:4px;padding:3px 8px}#layersBox .yr-marine-meta{display:grid;gap:3px;color:#9eb5c4;font-size:10px;margin:5px 0}#layersBox #yrMarinePanel small{display:block;color:#9eb5c4;line-height:1.7}";document.head.appendChild(css);
  var toggle=document.getElementById("yrMarineToggle"),status=document.getElementById("yrMarineStatus");
  toggle.addEventListener("change",function(){status.textContent=toggle.checked?"لا توجد وصلة AIS لعرض بيانات فعلية":"الطبقة مخفية";});
  document.getElementById("yrMarineRefresh").addEventListener("click",function(){status.textContent="لم يُضبط مصدر AIS مرخّص بعد";});
})();
