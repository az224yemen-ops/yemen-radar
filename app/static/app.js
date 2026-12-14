const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
let map=null, pins=[];
let IS_ADMIN=false;
async function api(url,opts={}){let r=await fetch(url,opts);if(r.status===401){if(!opts.method||opts.method==="GET"){throw Error("انتهت الجلسة")}$("#app").classList.add("hide");$("#login").classList.remove("hide");throw Error("انتهت الجلسة")}if(!r.ok){let j={};try{j=await r.json()}catch{}throw Error(j.detail||"حدث خطأ")}return (r.headers.get("content-type")||"").includes("json")?r.json():r.text()}
function toast(t){let x=$("#toast");x.textContent=t;x.classList.add("show");setTimeout(()=>x.classList.remove("show"),2500)}
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function validCoordinates(e){const lat=e?.latitude,lng=e?.longitude;if(lat===null||lat===undefined||lng===null||lng===undefined||String(lat).trim()===""||String(lng).trim()==="")return false;const a=Number(lat),b=Number(lng);return Number.isFinite(a)&&Number.isFinite(b)&&a>=-90&&a<=90&&b>=-180&&b<=180;}
// إزالة أي بيانات دخول قديمة من شريط العنوان دون إعادة إرسالها.
if (location.search && /(?:^|[?&])(username|password)=/i.test(location.search)) {
  history.replaceState(null, "", location.pathname);
}
// إرسال بيانات الدخول حصراً في جسم POST، وعدم وضعها في عنوان URL.
const loginForm = $("#loginForm");
if (loginForm) {
  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = loginForm.querySelector('button[type="submit"]');
    const errorBox = $("#loginError");
    button.disabled = true;
    errorBox.textContent = "";
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        body: new FormData(loginForm),
        credentials: "same-origin",
        redirect: "follow"
      });
      if (!response.ok) {
        let detail = "تعذر تسجيل الدخول";
        try { detail = (await response.json()).detail || detail; } catch {}
        throw new Error(detail);
      }
      const session = await fetch("/api/me", {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store"
      });
      if (!session.ok) throw new Error("تم قبول البيانات لكن لم تُحفظ جلسة الدخول. أعد المحاولة.");
      IS_ADMIN = true;
      $("#login").classList.add("hide");
      $("#app").classList.remove("hide");
      document.body.classList.remove("guest");
      await dashboard();
    } catch (error) {
      errorBox.textContent = error.message || "تعذر تسجيل الدخول";
    } finally {
      button.disabled = false;
    }
  });
}
$("#logout").onclick=()=>fetch("/api/logout",{method:"POST"}).then(()=>location.reload());
async function check(){
 try{
  await api("/api/me");
  IS_ADMIN=true;
  $("#login").classList.add("hide");
  $("#app").classList.remove("hide");
  document.body.classList.remove("guest");
  await dashboard();
 }catch{
  IS_ADMIN=false;
  $("#app").classList.add("hide");
  $("#login").classList.remove("hide");
  document.body.classList.add("guest");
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
    if(!validCoordinates(e)) return;
    const lat = Number(e.latitude);
    const lng = Number(e.longitude);

    L.marker([lat,lng])
      .bindPopup(`<strong>${esc(e.title)}</strong><br>${esc(e.country || "")}<br>${esc(e.location || "")}`)
      .addTo(liveMarkers);

    count++;
  });

  document.getElementById("liveMapInfo").innerHTML =
    `<p>عدد الأحداث ذات الإحداثيات الصالحة: <strong>${count}</strong></p>`;
}

async function dashboard(){let d=await api("/api/dashboard");$("#nEvents").textContent=d.events;$("#nSources").textContent=d.sources;$("#nVerify").textContent=d.verifications;$("#nAlerts").textContent=d.alerts;$("#latest").innerHTML=d.latest.map(eventCard).join("")||"لا توجد أحداث مسجلة بعد.";initMap();pins.forEach(p=>map.removeLayer(p));pins=[];d.latest.forEach(e=>{if(validCoordinates(e)){let a=Number(e.latitude),b=Number(e.longitude);pins.push(L.marker([a,b]).addTo(map).bindPopup(esc(e.title)))}})}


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

const ADMIN_VIEWS=["events","verify","sources","alerts","admin","analysis"];
async function load(v){
 if(ADMIN_VIEWS.includes(v)&&!IS_ADMIN){$("#login").classList.remove("hide");$("#app").classList.add("hide");return}
 try{
  if(v==="home")await dashboard();
  if(v==="live-map")await initLiveMap();
  if(v==="events")await loadEvents();
  if(v==="verify")await loadVerifications();
  if(v==="sources")await loadSources();
  if(v==="alerts")await loadAlerts();
  if(v==="analysis")await loadAnalysis();
  if(v==="admin")$("#auditList").innerHTML=(await api("/api/audit")).map(eventCard).join("")||"لا توجد عمليات مسجلة.";
 }catch(e){toast(e.message||"تعذر تحميل القسم");}
}

async function loadEvents(){
 let rows=await api("/api/events?q="+encodeURIComponent($("#search").value));
 const category=$("#eventCategory")?.value||"", status=$("#eventStatus")?.value||"";
 rows=rows.filter(e=>(!category||e.category===category)&&(!status||e.status===status));
 $("#eventTable").innerHTML=`
 <div class="table-meta">عدد النتائج: <strong>${rows.length}</strong></div>
 <table><thead><tr>
 <th>العنوان والمصدر</th><th>الدولة / الموقع</th><th>التصنيف</th><th>الثقة</th><th>الحالة</th><th>تاريخ النشر</th><th>إجراء</th>
 </tr></thead><tbody>
 ${rows.map(e=>{const sourceLink=e.source_url&&/^https?:\\/\\//i.test(e.source_url)?`<a href="${esc(e.source_url)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>`:"";return `<tr>
 <td><div class="event-title-text">${esc(e.title)}</div><small>${esc(e.source_name||"مصدر غير محدد")}</small>${sourceLink?`<br><small>${sourceLink}</small>`:""}</td>
 <td>${esc(e.country||"—")}<br><small>${esc(e.location||"")}</small></td>
 <td>${esc(e.category||"—")}</td><td>${esc(e.confidence||"غير محدد")}</td>
 <td>${esc(e.status||"قيد المراجعة")}</td><td>${esc(e.published_at||"—")}</td>
 <td class="event-actions"><button onclick="editEvent(${e.id})">تعديل</button><button class="muted" onclick="removeEvent(${e.id})">حذف</button></td>
 </tr>`}).join("")||'<tr><td colspan="7">لا توجد نتائج مطابقة.</td></tr>'}
 </tbody></table>`;
}
$("#search").oninput=()=>loadEvents();
$("#eventCategory")?.addEventListener("change",loadEvents);
$("#eventStatus")?.addEventListener("change",loadEvents);

async function loadVerifications(){
 const rows=await api("/api/verifications");
 $("#verifyTotal").textContent=rows.length;
 $("#verifyPending").textContent=rows.filter(x=>x.verdict==="غير محسوم").length;
 $("#verifyTrue").textContent=rows.filter(x=>["صحيح","صحيح جزئياً"].includes(x.verdict)).length;
 $("#verifyFalse").textContent=rows.filter(x=>["مضلل","زائف"].includes(x.verdict)).length;
 const q=($("#verifySearch")?.value||"").trim().toLowerCase(), verdict=$("#verifyVerdict")?.value||"";
 const filtered=rows.filter(x=>(!verdict||x.verdict===verdict)&&(!q||[x.claim,x.evidence,x.analyst].map(v=>String(v||"")).join(" ").toLowerCase().includes(q)));
 $("#verifyList").innerHTML=filtered.map(x=>`<article class="card"><div><b>${esc(x.claim)}</b><p>${esc(x.evidence||"لا توجد أدلة مدونة بعد.")}</p><small>المحلل: ${esc(x.analyst||"—")} · ${esc(x.created_at||"")}</small></div><span class="tag">${esc(x.verdict)}</span></article>`).join("")||"لا توجد سجلات تحقق مطابقة.";
}
$("#verifySearch")?.addEventListener("input",loadVerifications);
$("#verifyVerdict")?.addEventListener("change",loadVerifications);

function renderBars(target,entries){
 const el=$(target);if(!el)return;
 const max=Math.max(1,...entries.map(x=>x[1]));
 el.innerHTML=entries.length?entries.map(([name,value])=>`<div style="display:grid;grid-template-columns:minmax(80px,1fr) 3fr auto;gap:9px;align-items:center;margin:9px 0;font-size:12px"><span>${esc(name)}</span><span style="height:9px;background:#203448;border-radius:8px;overflow:hidden"><i style="display:block;width:${Math.max(2,value/max*100)}%;height:100%;background:#62d2b2;border-radius:8px"></i></span><b>${value}</b></div>`).join(""):"لا توجد بيانات كافية.";
}
async function loadAnalysis(){
 const [events,verifications]=await Promise.all([api("/api/events"),api("/api/verifications")]);
 $("#analysisEvents").textContent=events.length;
 $("#analysisPlaces").textContent=new Set(events.map(e=>e.country||e.location).filter(Boolean)).size;
 $("#analysisMapped").textContent=events.filter(validCoordinates).length;
 $("#analysisOpenClaims").textContent=verifications.filter(x=>x.verdict==="غير محسوم").length;
 const countBy=(arr,key)=>{const m={};arr.forEach(x=>{const k=x[key]||"غير مصنف";m[k]=(m[k]||0)+1});return Object.entries(m).sort((a,b)=>b[1]-a[1]).slice(0,8)};
 renderBars("#categoryChart",countBy(events,"category"));
 renderBars("#countryChart",countBy(events,"country"));
 renderBars("#verdictChart",countBy(verifications,"verdict"));
}
$("#newEvent").onclick=()=>{$("#eventForm").reset();$("#eventForm").elements.id.value="";$("#eventForm").classList.remove("hide")};
$("#cancel").onclick=()=>$("#eventForm").classList.add("hide");
$("#eventForm").onsubmit=async e=>{e.preventDefault();let d=Object.fromEntries(new FormData(e.target)),id=d.id;delete d.id;await api(id?"/api/events/"+id:"/api/events",{method:id?"PUT":"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(d)});e.target.classList.add("hide");toast("تم حفظ الحدث");loadEvents();dashboard()};
window.editEvent=async id=>{let e=(await api("/api/events")).find(x=>x.id===id),f=$("#eventForm");Object.keys(e).forEach(k=>{if(f.elements[k])f.elements[k].value=e[k]??""});f.classList.remove("hide");f.scrollIntoView({behavior:"smooth"})};
window.removeEvent=async id=>{if(confirm("حذف الحدث؟")){await api("/api/events/"+id,{method:"DELETE"});loadEvents();dashboard()}};
$("#verifyForm").onsubmit=async e=>{e.preventDefault();await api("/api/verifications",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();load("verify");dashboard();toast("حُفظ سجل التحقق")};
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
