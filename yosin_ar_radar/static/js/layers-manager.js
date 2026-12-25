(() => {
 const host=document.getElementById("categories"),state=document.getElementById("load-state"),sourceState=document.getElementById("source-state"),checkButton=document.getElementById("check-sources"),mapState=document.getElementById("map-state");
 const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const modes={live_candidate:["قابل للفحص","candidate"],source_candidate:["مصدر مرشح · يحتاج تحققاً","candidate"],reference_only:["مرجعي فقط","reference"],credentials_required:["يتطلب اعتماداً","blocked"],integration_required:["يتطلب تكاملاً","blocked"],editorial_only:["تحرير ومراجعة","reference"],derived_pending:["اشتقاق غير مفعّل","reference"],not_integrated:["غير مدمج","blocked"]};
 async function load(){try{const r=await fetch("/api/v1/maps/layers",{headers:{Accept:"application/json"}});if(!r.ok)throw Error("تعذر تحميل الكتالوج");const d=await r.json();document.getElementById("layer-count").textContent=d.locked_count;host.innerHTML=d.categories.map(c=>`<article class="category"><h3>${esc(c.name)} <small>${c.layers.length} طبقات</small></h3>${c.layers.map(l=>{const m=modes[l.mode]||["غير مهيأ","blocked"];return `<div class="layer"><div class="layer-info"><code dir="ltr">${esc(l.key)}</code><small>${esc(l.label)}</small></div><span class="status ${m[1]}">${m[0]}</span></div>`}).join("")}</article>`).join("");state.textContent="تم تحميل 8 فئات / 48 طبقة"}catch(e){state.textContent=e.message}}
 async function check(){checkButton.disabled=true;sourceState.textContent="جارٍ فحص نقاط النهاية العامة بمهلة محدودة…";try{const r=await fetch("/api/v1/maps/sources/check",{headers:{Accept:"application/json"}});if(!r.ok)throw Error("فشل فحص المصادر");const d=await r.json();sourceState.innerHTML=`استجابت ${d.reachable} من ${d.checked} نقاط فحص. <b>البيانات الحية المعتمدة: 0</b>`;document.getElementById("source-results").innerHTML=d.results.map(x=>`<div class="source-result"><span>${esc(x.key)}</span><b class="${x.reachable?"ok":"bad"}">${x.reachable?"متاح تقنياً":"غير متاح / غير مهيأ"}</b><small>${esc(x.detail||"")}</small></div>`).join("")}catch(e){sourceState.textContent=e.message}finally{checkButton.disabled=false}}
 let map=null,activeBase=null;const activeLayers={},baseLayers={};
 if(window.L&&document.getElementById("live-map")){
  map=L.map("live-map",{worldCopyJump:true}).setView([15.2,48.2],5);
  baseLayers.osm=L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:"© OpenStreetMap contributors"});
  baseLayers.esri=L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",{maxZoom:19,attribution:"Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics"});
  activeBase=baseLayers.osm.addTo(map);
  setTimeout(()=>map.invalidateSize(),100);
 }
 document.querySelectorAll("[data-basemap]").forEach(button=>button.addEventListener("click",()=>{
  const next=baseLayers[button.dataset.basemap];if(!map||!next)return;
  if(activeBase)map.removeLayer(activeBase);activeBase=next.addTo(map);
  mapState.textContent=button.dataset.basemap==="esri"?"خريطة الصور المرجعية من Esri.":"خريطة الطرق والحدود من OpenStreetMap.";
 }));
 async function loadMapLayer(key,button){
  if(!map){mapState.textContent="تعذر تحميل مكتبة الخريطة.";return}
  if(button)button.disabled=true;
  mapState.textContent="جارٍ طلب بيانات المصدر…";
  try{
   const r=await fetch("/api/v1/maps/layers/"+encodeURIComponent(key)+"/data",{headers:{Accept:"application/json"}});
   const data=await r.json();
   if(!r.ok)throw Error(data.detail||"تعذر تحميل بيانات الطبقة");
   if(activeLayers[key]){map.removeLayer(activeLayers[key]);delete activeLayers[key]}
   if(data.geojson&&data.geojson.features&&data.geojson.features.length){
    activeLayers[key]=L.geoJSON(data.geojson,{
     pointToLayer:(feature,latlng)=>L.circleMarker(latlng,{radius:key==="usgs_earthquakes"?7:5,color:key==="usgs_earthquakes"?"#ffb020":"#00d8ef",weight:1,fillOpacity:.82}),
     onEachFeature:(feature,layer)=>{
      const p=feature.properties||{};
      const lines=key==="usgs_earthquakes"
       ? `<b>زلزال ${esc(p.magnitude)}</b><br>${esc(p.place)}<br>${esc(p.time)}`
       : `<b>طائرة ${esc(p.callsign||p.icao24)}</b><br>ICAO: ${esc(p.icao24)}<br>الارتفاع: ${esc(p.altitude_baro)}<br>السرعة: ${esc(p.ground_speed_kt)} عقدة<br>عمر الموقع: ${esc(p.position_age_seconds)} ثانية`;
      layer.bindPopup(lines);
     }
    }).addTo(map);
   }
   const label=key==="usgs_earthquakes"?"زلازل USGS":"الطيران ADS-B";
   mapState.textContent=data.status==="live"?`${label}: ${data.record_count} سجل؛ استلمت بيانات من المصدر.`:data.status==="stale"?`${label}: ${data.record_count} سجل، لكن المواقع ليست حديثة بما يكفي.`:`${label}: لم يُرجع المصدر سجلات حالية.`;
  }catch(e){mapState.textContent=e.message}
  finally{if(button)button.disabled=false}
 }
 document.querySelectorAll("[data-map-layer]").forEach(button=>button.addEventListener("click",()=>loadMapLayer(button.dataset.mapLayer,button)));
 const clear=document.getElementById("clear-map");
 if(clear)clear.addEventListener("click",()=>{Object.values(activeLayers).forEach(layer=>map&&map.removeLayer(layer));Object.keys(activeLayers).forEach(key=>delete activeLayers[key]);mapState.textContent="تم مسح طبقات البيانات."});
 checkButton.addEventListener("click",check);load();
})();