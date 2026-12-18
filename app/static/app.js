const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
let map=null, pins=[];
let IS_ADMIN=false;
async function api(url,opts={}){let r=await fetch(url,opts);if(r.status===401){if(!opts.method||opts.method==="GET"){throw Error("انتهت الجلسة")}$("#app").classList.add("hide");$("#login").classList.remove("hide");throw Error("انتهت الجلسة")}if(!r.ok){let j={};try{j=await r.json()}catch{}throw Error(j.detail||"حدث خطأ")}return (r.headers.get("content-type")||"").includes("json")?r.json():r.text()}
function toast(t){let x=$("#toast");x.textContent=t;x.classList.add("show");setTimeout(()=>x.classList.remove("show"),2500)}
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
$("#logout").onclick=()=>fetch("/api/logout",{method:"POST"}).then(()=>location.reload());
async function check(){
 try{
  await api("/api/me");
  IS_ADMIN=true;
  $("#app").classList.remove("hide");
  document.body.classList.remove("guest");
  await dashboard();
 }catch(err){
  IS_ADMIN=false;
  // Authentication is handled only by the server-side /admin gate.
  // Never display a second login overlay inside the admin application.
  location.replace("/admin");
 }
}
$$("aside button[data-view]").forEach(b=>{
  b.onclick=()=>{
    $$("aside button").forEach(x=>x.classList.remove("sel"));
    b.classList.add("sel");

    $$(".view").forEach(x=>x.classList.add("hide"));
    $("#"+b.dataset.view).classList.remove("hide");

    load(b.dataset.view);

    if(b.dataset.view==="home"){
      setTimeout(()=>{
        if(map) map.invalidateSize();
      },500);
    }
  };
});function initMap(){
  const container = document.getElementById("map");
  if(!container) return;

  if(!map){
    map = L.map("map", {
      zoomControl: true,
      scrollWheelZoom: true
    }).setView([15.5, 45.5], 5);

    L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
  {
    attribution: "Tiles © Esri",
    maxZoom: 19
  }
).addTo(map);

    setTimeout(() => {
    map.invalidateSize();
  }, 300);
  }
}
let liveMap = null;

async function initLiveMap(){
  const container = document.getElementById("liveMap");
  if(!container) return;

  if(!liveMap){
    liveMap = L.map("liveMap").setView([15.5,45.5],5);

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{
      attribution:"© OpenStreetMap"
    }).addTo(liveMap);

    liveMarkers = L.layerGroup().addTo(liveMap);
  }

  setTimeout(()=>liveMap.invalidateSize(),200);

  const rows = await api("/api/events");
  liveMarkers.clearLayers();

  let count = 0;

  rows.forEach(e=>{
    const lat = Number(e.latitude);
    const lng = Number(e.longitude);

    if(!Number.isFinite(lat) || !Number.isFinite(lng)) return;
    if(lat < -90 || lat > 90 || lng < -180 || lng > 180) return;
    if(!e.latitude || !e.longitude) return;

    L.marker([lat,lng])
      .bindPopup(`<strong>${esc(e.title)}</strong><br>${esc(e.country || "")}<br>${esc(e.location || "")}`)
      .addTo(liveMarkers);

    count++;
  });

  document.getElementById("liveMapInfo").innerHTML =
    `<p>عدد الأحداث ذات الإحداثيات الصالحة: <strong>${count}</strong></p>`;
}

async function dashboard(){let d=await api("/api/dashboard");$("#nEvents").textContent=d.events;$("#nSources").textContent=d.sources;$("#nVerify").textContent=d.verifications;$("#nAlerts").textContent=d.alerts;$("#latest").innerHTML=d.latest.map(eventCard).join("")||"لا توجد أحداث مسجلة بعد.";initMap();pins.forEach(p=>map.removeLayer(p));pins=[];d.latest.forEach(e=>{let a=Number(e.latitude),b=Number(e.longitude);if(Number.isFinite(a)&&Number.isFinite(b)&&e.latitude!==""&&e.longitude!=="")pins.push(L.marker([a,b]).addTo(map).bindPopup(esc(e.title)))})}


function eventCard(e){
 let link = "";
 if(e.source_url && /^https?:\/\//i.test(e.source_url)){
  link = `<a href="${esc(e.source_url)}" target="_blank" rel="noopener noreferrer">قراءة الخبر ↗</a>`;
 }
 return `<article class="card">
  <div>
   <b>${esc(e.title||e.claim||e.name||e.action||"حدث دون عنوان")}</b>
   <p>${esc(e.summary||e.evidence||e.notes||e.details||"لا يوجد ملخص متاح.")}</p>
   <small>المصدر: ${esc(e.source_name||"غير محدد")}</small>
   <p>${link}</p>
  </div>
  <span class="tag">${esc(e.status||e.verdict||e.reliability||e.severity||"قيد المراجعة")}</span>
 </article>`;
}

const ADMIN_VIEWS=["events","verify","sources","alerts","assessments","admin","monitorSources"];
async function load(v){
 if(ADMIN_VIEWS.includes(v)&&!IS_ADMIN){location.replace("/admin");return}
 if(v==="home")dashboard();if(v==="live-map")await initLiveMap();if(v==="events")loadEvents();if(v==="verify")$("#verifyList").innerHTML=(await api("/api/verifications")).map(eventCard).join("");if(v==="sources")loadSources();if(v==="monitorSources")loadMonitorSources();if(v==="alerts")loadAlerts();if(v==="assessments")loadAssessments();if(v==="admin")$("#auditList").innerHTML=(await api("/api/audit")).map(eventCard).join("")}

async function loadEvents(){
 let rows=await api("/api/events?q="+encodeURIComponent($("#search").value));

 $("#eventTable").innerHTML=`
 <div class="table">
 <table>
 <thead>
 <tr>
 <th>العنوان</th>
 <th>الدولة</th>
 <th>التصنيف</th>
 <th>الحالة</th>
 <th>إجراء</th>
 </tr>
 </thead>
 <tbody>
 ${rows.map(e=>`
 <tr>
 <td class="event-title-cell">
 <div class="event-title-text">${esc(e.title)}</div>
 </td>
 <td>${esc(e.country)}</td>
 <td>${esc(e.category)}</td>
 <td>${esc(e.status)}</td>
 <td class="event-actions">
 <button onclick="editEvent(${e.id})">تعديل</button>
 <button class="muted" onclick="removeEvent(${e.id})">حذف</button>
 </td>
 </tr>
 `).join("")}
 </tbody>
 </table>
 </div>`;
}$("#search").oninput=()=>loadEvents();
$("#newEvent").onclick=()=>{$("#eventForm").reset();$("#eventForm").elements.id.value="";$("#eventForm").classList.remove("hide")};
$("#cancel").onclick=()=>$("#eventForm").classList.add("hide");
$("#eventForm").onsubmit=async e=>{e.preventDefault();let d=Object.fromEntries(new FormData(e.target)),id=d.id;delete d.id;await api(id?"/api/events/"+id:"/api/events",{method:id?"PUT":"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});e.target.classList.add("hide");toast("تم حفظ الحدث");loadEvents();dashboard()};
window.editEvent=async id=>{let e=(await api("/api/events")).find(x=>x.id===id),f=$("#eventForm");Object.keys(e).forEach(k=>{if(f.elements[k])f.elements[k].value=e[k]??""});f.classList.remove("hide");f.scrollIntoView({behavior:"smooth"})};
window.removeEvent=async id=>{if(confirm("حذف الحدث؟")){await api("/api/events/"+id,{method:"DELETE"});loadEvents();dashboard()}};
$("#verifyForm").onsubmit=async e=>{e.preventDefault();await api("/api/verifications",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();load("verify");dashboard();toast("حُفظ سجل التحقق")};
const assessmentForm=$("#assessmentForm");
if(assessmentForm){
 assessmentForm.onsubmit=async e=>{
  e.preventDefault();
  const raw=Object.fromEntries(new FormData(e.target));
  const localToIso=value=>value?new Date(value).toISOString():"";
  raw.assessed_at=localToIso(raw.assessed_at);
  raw.expires_at=localToIso(raw.expires_at);
  raw.source_urls=String(raw.source_urls||"").split(/\\r?\\n/).map(x=>x.trim()).filter(Boolean);
  try{
   await api("/api/assessments",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(raw)});
   e.target.reset();loadAssessments();toast("تم حفظ التقييم الموثق");
  }catch(err){toast(err.message||"تعذر حفظ التقييم");}
 };
}
async function loadAssessments(){
 const rows=await api("/api/assessments");
 const host=$("#assessmentList");
 if(!host)return;
 host.innerHTML=rows.map(x=>{
  const expired=!!x.expired||x.status==="منتهي";
  const urls=(x.source_urls||[]).map(url=>/^https?:\\/\\//i.test(url)?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>`:"").filter(Boolean).join(" · ");
  return `<article class="card assessment-card">
   <div><b>${esc(x.title)}</b><p>${esc(x.region)} · ${esc(x.level)} · الثقة: ${esc(x.confidence)}</p>
   <p>${esc(x.evidence)}</p><small>تاريخ التقييم: ${esc(x.assessed_at||"غير متاح")} · ينتهي: ${esc(x.expires_at||"غير محدد")}</small>
   <p>${urls}</p></div>
   <span class="tag">${expired?"منتهي":esc(x.status)}</span>
  </article>`;
 }).join("")||"<p>لا توجد تقييمات مسجلة بعد.</p>";
}
const monitorSourceForm=$("#monitorSourceForm");
if(monitorSourceForm){monitorSourceForm.onsubmit=async e=>{e.preventDefault();try{await api("/api/admin/monitor-sources",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();loadMonitorSources();toast("تم تسجيل المصدر");}catch(err){toast(err.message)}};}
async function loadMonitorSources(){let rows=await api("/api/admin/monitor-sources");$("#monitorSourceList").innerHTML=rows.map(x=>`<article class="card"><div><b>${esc(x.name)}</b><p>${esc(x.kind)} · <a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.url)}</a></p><small>${esc(x.description||"لا توجد ملاحظات")}</small></div><span class="tag">${x.active?"نشط":"متوقف"}</span><button onclick="toggleMonitorSource(${x.id},${!x.active})">${x.active?"إيقاف النشر":"تفعيل النشر"}</button><button class="muted" onclick="deleteMonitorSource(${x.id})">حذف</button></article>`).join("")||"<p>لا توجد مصادر مسجلة بعد.</p>"}
window.toggleMonitorSource=async(id,active)=>{await api("/api/admin/monitor-sources/"+id,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({active})});loadMonitorSources()};
window.deleteMonitorSource=async id=>{if(confirm("حذف هذا المصدر نهائياً؟")){await api("/api/admin/monitor-sources/"+id,{method:"DELETE"});loadMonitorSources()}};
$("#sourceForm").onsubmit=async e=>{e.preventDefault();await api("/api/sources",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();loadSources();dashboard();toast("أُضيف المصدر")};
async function loadSources(){let a=await api("/api/sources");$("#sourceList").innerHTML=a.map(x=>`<article class="card"><div><b>${esc(x.name)}</b><p>${esc(x.url)} · ${esc(x.source_type)}</p></div><span class="tag">${esc(x.reliability)}</span><button class="muted" onclick="removeSource(${x.id})">حذف</button></article>`).join("")}
window.removeSource=async id=>{if(confirm("حذف المصدر؟")){await api("/api/sources/"+id,{method:"DELETE"});loadSources();dashboard()}};
$("#alertForm").onsubmit=async e=>{e.preventDefault();await api("/api/alerts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();loadAlerts();dashboard();toast("تم إنشاء التنبيه")};
async function loadAlerts(){let a=await api("/api/alerts");$("#alertList").innerHTML=a.map(x=>`<article class="card"><div><b>${esc(x.title)}</b><p>${esc(x.details)}</p><span class="tag">${esc(x.severity)} · ${x.acknowledged?"مغلق":"مفتوح"}</span></div>${x.acknowledged?"":`<button onclick="ackAlert(${x.id})">تأكيد الاطلاع</button>`}</article>`).join("")}
window.ackAlert=async id=>{await api(`/api/alerts/${id}/ack`,{method:"POST"});loadAlerts();dashboard()};
$("#ingest").onclick=async()=>{try{let d=await api("/api/ingest/gdelt",{method:"POST"});toast("تم استيراد "+d.added+" مادة");dashboard()}catch(e){toast(e.message)}};
$("#ingestRss").onclick=async()=>{
 try{
  let d=await api("/api/ingest/rss",{method:"POST"});
  toast("تم استيراد "+d.added+" مادة عبر RSS");
  dashboard();
 }catch(e){
  toast(e.message);
 }
};
$("#ingestUSGS").onclick=async()=>{
 try{
  let d=await api("/api/ingest/usgs",{method:"POST"});
  toast("تم استيراد "+d.added+" حدث زلزالي من USGS");
  dashboard();
 }catch(e){
  toast(e.message);
 }
};
$("#copyMemo").onclick=async()=>{await navigator.clipboard.writeText($("#memo").value);toast("تم نسخ المذكرة")};
check();
