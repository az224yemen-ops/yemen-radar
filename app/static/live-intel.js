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
  panel.innerHTML='<button class="yr-adsb-heading" id="yrAdsbExpand" type="button" aria-expanded="false"><span>✈ الطيران المرصود — ADS-B</span><span id="yrAdsbStatus">جارٍ الاتصال بالمصدر…</span><span class="yr-adsb-chevron">⌄</span></button><div class="yr-adsb-details" id="yrAdsbDetails" hidden><div class="yr-adsb-actions"><label><input id="yrAdsbToggle" type="checkbox" checked> إظهار الطبقة</label><button id="yrAdsbRefresh" type="button">تحديث</button></div><small>المصدر: <a href="https://www.adsb.lol/docs/open-data/api" target="_blank" rel="noopener">ADSB.lol</a> · بيانات مفتوحة ODbL 1.0</small></div>';
  if(host){host.textContent="مصادر الأحداث: قاعدة المرصد";host.appendChild(panel);}
  var css=document.createElement("style");
  css.textContent="#layersBox .yr-adsb-panel{margin-top:7px;border:1px solid #24516b;border-radius:6px;overflow:hidden;background:#071321;color:#cfe3f5;font:11px/1.6 Segoe UI,Tahoma,sans-serif}#layersBox .yr-adsb-heading{width:100%;display:flex;align-items:center;gap:7px;padding:7px 8px;background:#0c1c2b;border:0;color:#00d9ef;text-align:right;cursor:pointer;font-size:11px}#layersBox #yrAdsbStatus{margin-inline-start:auto;color:#a8bdce;font-size:10px}#layersBox .yr-adsb-chevron{color:#7f9caf}#layersBox .yr-adsb-details{padding:7px 8px;background:#091522}#layersBox .yr-adsb-actions{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:2px 0 6px}#layersBox .yr-adsb-actions label{display:flex;align-items:center;gap:5px}#layersBox .yr-adsb-actions button{background:#12263c;border:1px solid #24516b;color:#cfe3f5;padding:3px 8px;border-radius:5px}#layersBox .yr-adsb-panel small{color:#86a3bb}#layersBox .yr-adsb-panel a{color:#00e5ff}.yr-adsb-plane{font-size:17px;color:#00e5ff;text-shadow:0 0 7px #00e5ff}";
  document.head.appendChild(css);
  document.addEventListener("click",function(e){if(e.target&&e.target.closest("#yrAdsbExpand")){var d=document.getElementById("yrAdsbDetails"),b=document.getElementById("yrAdsbExpand"),open=d.hidden;d.hidden=!open;b.setAttribute("aria-expanded",String(open));var ch=b.querySelector(".yr-adsb-chevron");if(ch)ch.textContent=open?"⌃":"⌄";}});
  function status(s){var e=document.getElementById("yrAdsbStatus");if(e)e.textContent=s;}
  function safe(v){return String(v==null?"":v).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  async function refresh(){
    if(busy)return;busy=true;status("جارٍ جلب بيانات ADSB.lol…");
    try{
      var response=await fetch("/api/live/aircraft",{cache:"no-store"});
      if(!response.ok)throw new Error("HTTP "+response.status);
      var data=await response.json(),states=data.states||[];
      layer.clearLayers();var count=0;
      states.forEach(function(s){
        if(s.length<11||s[5]==null||s[6]==null)return;
        var lat=Number(s[6]),lon=Number(s[5]);if(!Number.isFinite(lat)||!Number.isFinite(lon))return;
        var hdg=Number.isFinite(s[10])?s[10]:0;
        var icon=L.divIcon({className:"",html:'<span class="yr-adsb-plane" style="display:block;transform:rotate('+hdg+'deg)">▲</span>',iconSize:[20,20],iconAnchor:[10,10]});
        var pop='<div class="popup-card"><b>✈ '+safe((s[1]||"").trim()||s[0])+'</b><br>التسجيل: '+safe(s[2]||"غير محدد")+'<br>الارتفاع: '+(s[7]==null?"غير متاح":Math.round(s[7])+" م")+'<br>السرعة: '+(s[9]==null?"غير متاحة":Math.round(s[9]*3.6)+" كم/س")+'<br><small>ADSB.lol · ICAO24: '+safe(s[0])+'</small></div>';
        L.marker([lat,lon],{icon:icon}).bindPopup(pop).addTo(layer);count++;
      });
      if(!enabled)map.removeLayer(layer);
      var stamp=data.fetched_at?new Date(data.fetched_at).toLocaleTimeString("ar"):"";
      status(count+" طائرة مرصودة · "+(data.cached?"بيانات مخزنة مؤقتاً":"تحديث من المصدر")+" · "+stamp+(data.status==="stale"?" · آخر بيانات متاحة":""));
    }catch(err){status("تعذر الوصول إلى مصدر ADSB.lol. لن نعرض مواقع طائرات وهمية.");}
    finally{busy=false;}
  }
  document.addEventListener("change",function(e){if(e.target&&e.target.id==="yrAdsbToggle"){enabled=e.target.checked;enabled?layer.addTo(map):map.removeLayer(layer);}});
  document.addEventListener("click",function(e){if(e.target&&e.target.id==="yrAdsbRefresh")refresh();});
  refresh();setInterval(refresh,900000);
})();