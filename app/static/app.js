const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
let map=null, pins=[];
let IS_ADMIN=false;
async function api(url,opts={}){let r=await fetch(url,opts);if(r.status===401){location.replace("/admin");throw Error("انتهت الجلسة")}if(!r.ok){let j={};try{j=await r.json()}catch{}throw Error(j.detail||"حدث خطأ")}return (r.headers.get("content-type")||"").includes("json")?r.json():r.text()}
function toast(t){let x=$("#toast");x.textContent=t;x.classList.add("show");setTimeout(()=>x.classList.remove("show"),2500)}
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}

function normalizeAdminSearch(value){
 return String(value??"").toLowerCase()
  .replace(/[\\u064B-\\u065F\\u0670\\u0640]/g,"")
  .replace(/[أإآ]/g,"ا").replace(/ى/g,"ي").trim();
}
let adminSearchTimer=null;
function openAdminSearch(){
 const modal=$("#adminSearchModal"),input=$("#adminSearchInput");
 if(!modal||!input)return;
 modal.classList.remove("hide");input.value="";
 $("#adminSearchResults").innerHTML='<div class="admin-search-empty">اكتب كلمتين على الأقل لبدء البحث.</div>';input.focus();
}
function closeAdminSearch(){$("#adminSearchModal")?.classList.add("hide");}
async function runAdminGlobalSearch(query){
 const q=normalizeAdminSearch(query),out=$("#adminSearchResults");
 if(q.length<2){out.innerHTML='<div class="admin-search-empty">اكتب كلمتين على الأقل لبدء البحث.</div>';return;}
 out.innerHTML='<div class="admin-search-empty">جارٍ البحث في سجلات المرصد…</div>';
 try{
  const [events,sources,checks,alerts,assessments]=await Promise.all([
   api("/api/events"),api("/api/sources"),api("/api/verifications"),api("/api/alerts"),api("/api/assessments")
  ]);
  const groups=[
   {view:"events",label:"حدث",rows:events,fields:["title","summary","source_name","country","location","category"]},
   {view:"sources",label:"مصدر",rows:sources,fields:["name","url","source_type","reliability","notes"]},
   {view:"verify",label:"تحقق",rows:checks,fields:["claim","verdict","evidence","analyst"]},
   {view:"alerts",label:"تنبيه",rows:alerts,fields:["title","details","severity"]},
   {view:"assessments",label:"تقييم",rows:assessments,fields:["title","region","status","evidence","confidence"]}
  ];
  const results=[];
  groups.forEach(g=>(Array.isArray(g.rows)?g.rows:[]).forEach(row=>{
   const hay=normalizeAdminSearch(g.fields.map(k=>row[k]||"").join(" "));
   if(hay.includes(q)){
    const title=row.title||row.name||row.claim||"سجل دون عنوان";
    const detail=row.summary||row.details||row.notes||row.evidence||row.region||row.url||row.verdict||"";
    results.push({view:g.view,label:g.label,title,detail:String(detail).slice(0,220)});
   }
  }));
  const shown=results.slice(0,40);
  out.innerHTML=shown.length?shown.map(r=>`
   <button type="button" class="admin-search-result" data-search-view="${r.view}">
    <b>${esc(r.title)}</b><small>${esc(r.label)} · ${esc(r.detail||"لا توجد تفاصيل إضافية")}</small>
   </button>`).join(""):'<div class="admin-search-empty">لا توجد نتائج مطابقة في السجلات المتاحة.</div>';
  out.querySelectorAll("[data-search-view]").forEach(btn=>btn.addEventListener("click",()=>{
   const view=btn.dataset.searchView;closeAdminSearch();
   const nav=document.querySelector('aside button[data-view="'+view+'"]');if(nav)nav.click();
   if(view==="events"){$("#search").value=query;loadEvents();}
  }));
  if(results.length>40)out.insertAdjacentHTML("beforeend",'<div class="admin-search-empty">تظهر أول 40 نتيجة فقط. أضف كلمات أدق لتضييق البحث.</div>');
 }catch(err){out.innerHTML='<div class="admin-search-empty">تعذر إكمال البحث: '+esc(err.message)+'</div>';}
}
$("#adminSearchBtn")?.addEventListener("click",openAdminSearch);
$("#closeAdminSearch")?.addEventListener("click",closeAdminSearch);
$("#adminSearchModal")?.addEventListener("click",e=>{if(e.target.id==="adminSearchModal")closeAdminSearch();});
$("#adminSearchInput")?.addEventListener("input",e=>{
 clearTimeout(adminSearchTimer);const value=e.target.value;
 adminSearchTimer=setTimeout(()=>runAdminGlobalSearch(value),220);
});
document.addEventListener("keydown",e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&$("#adminSearchModal")){
  e.preventDefault();openAdminSearch();
 }
 if(e.key==="Escape")closeAdminSearch();
});

$("#logout").onclick=()=>fetch("/api/logout",{method:"POST"}).then(()=>location.reload());
if($("#refreshPipeline"))$("#refreshPipeline").onclick=refreshPipeline;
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

function renderPipeline(data){
 const sources=data.sources||{};
 const labels={RSS:"استيراد الأخبار RSS",GDELT:"الأحداث GDELT",USGS:"الزلازل USGS"};
 $("#pipelineNote").textContent=data.pipeline_note||"حالة آخر محاولات الاستيعاب ومؤشرات قاعدة البيانات.";
 $("#pipelineSources").innerHTML=Object.entries(labels).map(([key,label])=>{
  const row=sources[key]||{};
  let detail=row.details||"لم تسجل محاولة بعد";
  let parsed=null;
  try{parsed=JSON.parse(detail);if(parsed&&parsed.summary)detail=parsed.summary;}catch{}
  let extra="";
  if(key==="USGS"&&parsed){
   const stateLabels={provider_returned_zero:"لا نتائج ضمن شروط الاستعلام الإقليمي",count_positive_geojson_empty:"العدد موجب لكن GeoJSON فارغ",records_received:"استقبلنا سجلات من USGS",geojson_empty_count_unavailable:"GeoJSON فارغ وعدد المزوّد غير متاح"};
   const state=stateLabels[parsed.result_state]||"لا تتوفر حالة تشخيصية";
   const window=parsed.query_window||{};
   const countStatus=parsed.count_check_status==="success"?"نجح فحص Count API":parsed.count_check_status==="failed"?"فشل فحص Count API":parsed.count_check_status==="invalid_response"?"استجابة Count API غير صالحة":"لم يُفحص Count API";
   const line=(s)=>'<small style="display:block;margin-top:4px;line-height:1.6">'+s+'</small>';
   extra=line('عدد USGS المستقل: '+esc(parsed.provider_count==null?"غير متاح":parsed.provider_count)+' · '+esc(countStatus))+
    (parsed.count_check_error?line('تفاصيل فحص العدد: '+esc(parsed.count_check_error)):"")+
    line('عدد metadata داخل GeoJSON: '+esc(parsed.geojson_metadata_count==null?"غير متاح":parsed.geojson_metadata_count))+
    (parsed.diagnostic_counts?line('فحص دون استيراد — نفس النطاق: M2.0 '+esc(parsed.diagnostic_counts.same_area_mag_2_0??"غير متاح")+' · M1.5 '+esc(parsed.diagnostic_counts.same_area_mag_1_5??"غير متاح")+' · M1.0 '+esc(parsed.diagnostic_counts.same_area_mag_1_0??"غير متاح"))+
     line('النطاق الإقليمي الأوسع عند M2.5: '+esc(parsed.diagnostic_counts.wider_area_mag_2_5??"غير متاح"))+
     line('النطاق العالمي عند M2.5 — فحص فقط: '+esc(parsed.diagnostic_counts.global_area_mag_2_5??"لم يُنفذ")):"")+
    line('حالة الاستجابة: '+esc(state)+' · السجلات المستلمة: '+esc(parsed.scanned??"—"))+
    (window.starttime&&window.endtime?line('الفترة: '+esc(window.starttime)+' إلى '+esc(window.endtime)):"")+
    (window.minmagnitude!=null?line('الحد الأدنى للقوة: '+esc(window.minmagnitude)+' · الحد الأقصى للنتائج: '+esc(window.limit??"—")):"");

  }
  return '<article class="card"><div><b>'+esc(label)+'</b><p>'+esc(String(detail).slice(0,500))+'</p>'+extra+'<small>آخر محاولة: '+esc(row.last_attempt_at||"لا يوجد سجل")+'</small></div><span class="tag">'+esc(row.status==="attempt_recorded"?"سُجلت محاولة":"لم تسجل")+'</span></article>';
 }).join("");
 const storage=data.storage||{};
 const metrics=[["الأحداث المحفوظة",storage.events_total],["أحداث بإحداثيات",storage.geolocated_events],["قائمة المراجعة",storage.review_queue],["مواد منشورة بالشريط",storage.ticker_published]];
 $("#pipelineStorage").innerHTML=metrics.map(([label,value])=>'<article><span>'+esc(label)+'</span><strong>'+esc(value==null?"—":Number(value).toLocaleString("ar"))+'</strong></article>').join("");
}
async function refreshPipeline(){
 try{const data=await api("/api/ingest/status");renderPipeline(data);}
 catch(err){$("#pipelineNote").textContent="تعذر تحميل حالة خطوط الاستيعاب: "+(err.message||"خطأ غير معروف");}
}
async function dashboard(){let d=await api("/api/dashboard");refreshPipeline();$("#nEvents").textContent=d.events;$("#nSources").textContent=d.sources;$("#nVerify").textContent=d.verifications;$("#nAlerts").textContent=d.alerts;$("#latest").innerHTML=d.latest.map(eventCard).join("")||"لا توجد أحداث مسجلة بعد.";initMap();pins.forEach(p=>map.removeLayer(p));pins=[];d.latest.forEach(e=>{let a=Number(e.latitude),b=Number(e.longitude);if(Number.isFinite(a)&&Number.isFinite(b)&&e.latitude!==""&&e.longitude!=="")pins.push(L.marker([a,b]).addTo(map).bindPopup(esc(e.title)))})}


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
function auditActivityCard(row){
 let d=parseAuditDetails(row.details);
 // Some older audit rows stored the JSON payload as a JSON-encoded summary.
 if(typeof d.summary==="string" && /^\s*\{/.test(d.summary)){
  const nested=parseAuditDetails(d.summary);
  if(nested && typeof nested==="object" && nested.summary) d=nested;
 }
 if(row.action==="استيراد GDELT" && d.summary){
  return '<article class="audit-activity-card"><header><b>استيراد GDELT</b><span class="tag">سجل تدقيق</span></header>'+
   '<p class="audit-activity-summary">'+esc(d.summary)+'</p>'+
   '<div class="audit-activity-grid">'+
   '<div><small>أضيفت</small><b>'+Number(d.added||0)+'</b></div>'+
   '<div><small>فُحصت</small><b>'+Number(d.scanned||0)+'</b></div>'+
   '<div><small>مكررة</small><b>'+Number(d.duplicates_skipped||0)+'</b></div>'+
   '<div><small>مستبعدة زمنياً / جغرافياً</small><b>'+Number(d.outside_time_window||0)+' / '+Number(d.region_filtered||0)+'</b></div>'+
   '</div><footer><span>مدة الطلب: '+esc(d.request_elapsed_seconds==null?"غير متاحة":d.request_elapsed_seconds+" ث")+'</span><time>'+esc(row.created_at||"")+'</time></footer></article>';
 }
 if(row.action==="استيراد زلازل USGS" && d.summary){
  return '<article class="audit-activity-card"><header><b>استيراد زلازل USGS</b><span class="tag">سجل تدقيق</span></header>'+
   '<p class="audit-activity-summary">'+esc(d.summary)+'</p>'+
   '<div class="audit-activity-grid">'+
   '<div><small>أضيفت</small><b>'+Number(d.added||0)+'</b></div>'+
   '<div><small>فُحصت</small><b>'+Number(d.scanned||0)+'</b></div>'+
   '<div><small>مكررة</small><b>'+Number(d.duplicates||0)+'</b></div>'+
   '<div><small>محظورة / غير مكتملة</small><b>'+Number(d.blocked||0)+' / '+Number(d.invalid||0)+'</b></div>'+
   '</div><footer><time>'+esc(row.created_at||"")+'</time></footer></article>';
 }
 if(row.action!=="استيراد RSS" || !d.summary) return eventCard(row);
 const b=d.duplicate_breakdown||{}, sources=Array.isArray(d.source_diagnostics)?d.source_diagnostics:[];
 const failed=Array.isArray(d.failed_sources)?d.failed_sources.length:0;
 const count=k=>Number(b[k]||0);
 return `<article class="audit-activity-card">
  <header><b>استيراد RSS</b><span class="tag">سجل تدقيق</span></header>
  <p class="audit-activity-summary">${esc(d.summary)}</p>
  <div class="audit-activity-grid">
   <div><small>تطابق الرابط</small><b>${count("exact_url")}</b></div>
   <div><small>تطابق العنوان</small><b>${count("same_headline")}</b></div>
   <div><small>تشابه الواقعة</small><b>${count("same_incident")}</b></div>
   <div><small>مصادر فاشلة</small><b>${failed}</b></div>
  </div>
  <footer><span>${sources.length} مصادر جرى فحصها</span><time>${esc(row.created_at||"")}</time></footer>
 </article>`;
}

let auditLabFilter = "all";
let auditLabRows = [];
function parseAuditDetails(raw){
 try{return typeof raw==="string"?JSON.parse(raw):raw||{}}catch{return {raw:String(raw||"")}}
}
function auditLabSamples(row){
 const d=parseAuditDetails(row.details), x=parseAuditDetails(d.diagnostics);
 const groups=[
  ["duplicates","المكررات",Array.isArray(x.duplicates)?x.duplicates:[]],
  ["region_filtered","خارج النطاق الجغرافي",Array.isArray(x.region_filtered)?x.region_filtered:[]],
  ["outside_time_window","أقدم من 6 ساعات",Array.isArray(x.outside_time_window)?x.outside_time_window:[]],
  ["missing_date","بلا تاريخ صالح",Array.isArray(x.missing_date)?x.missing_date:[]],
  ["blocked","مصادر محظورة",Array.isArray(x.blocked)?x.blocked:[]],
  ["added","مواد أضيفت",Array.isArray(x.added)?x.added:[]]
 ];
 return {d,x,groups};
}

function renderAuditLab(rows){
 const imports=rows.filter(x=>x.action==="استيراد RSS");
 const latest=imports[0];
 const summary=$("#auditLabSummary");
 const details=$("#auditLabDetails");

 if(!latest){
  summary.innerHTML="<span>لا توجد عمليات استيراد RSS مسجلة بعد.</span>";
  details.innerHTML="";
  return;
 }

 const {d,x,groups}=auditLabSamples(latest);
 const breakdown=d.duplicate_breakdown||{};
const failedSources=Array.isArray(d.failed_sources)?d.failed_sources:[];
const failedSourcesHtml=failedSources.length
 ? failedSources.map(item=>`
   <div class="audit-failure-item">
    <b>${esc(item.source||"مصدر غير معروف")}</b>
    <small>الخطأ: ${esc(item.error||"غير محدد")}</small>
    <small>رمز HTTP: ${esc(item.status_code??"غير متاح")}</small>
    ${item.retry_in_seconds!=null
      ?`<small>إعادة المحاولة بعد: ${esc(item.retry_in_seconds)} ثانية</small>`
      :""}
   </div>
 `).join("")
 :'<p>لا توجد تفاصيل مصادر فاشلة محفوظة.</p>';
 const exactUrl=Number(breakdown.exact_url||0);
 const sameHeadline=Number(breakdown.same_headline||0);
 const sameIncident=Number(breakdown.same_incident||0);
 const duplicateTotal=exactUrl+sameHeadline+sameIncident;

 const chosen=groups.filter(g=>
  auditLabFilter==="all"||g[0]===auditLabFilter
 );

 const nonempty=chosen.filter(g=>g[2].length);
 const visibleSamples=nonempty.reduce((n,g)=>n+g[2].length,0);

 summary.innerHTML=`
  <div>
   <b>${esc(d.summary||"لا يوجد ملخص")}</b>
   <small>سجل العملية #${esc(latest.id)} · ${esc(latest.created_at||"")}</small>
  </div>
  <div class="audit-metrics">
   <span>إجمالي المكررات <b>${duplicateTotal}</b></span>
   <span>تطابق الرابط <b>${exactUrl}</b></span>
   <span>تطابق العنوان <b>${sameHeadline}</b></span>
   <span>تشابه الواقعة <b>${sameIncident}</b></span>
   <span>خارج النطاق <b>${(x.region_filtered||[]).length}</b></span>
   <span>العينات المعروضة <b>${visibleSamples}</b></span>
  </div>
  <section class="audit-failures">
   <h4>تفاصيل المصادر الفاشلة (${failedSources.length})</h4>
   ${failedSourcesHtml}
  </section>`;

 let html=nonempty.map(([key,label,items])=>`
  <section class="audit-sample-group">
   <h3>${esc(label)} <span class="tag">${items.length} عينة</span></h3>
   ${items.map(item=>{
    const title=item.title||item.event_title||"مادة دون عنوان";
    const source=item.source||item.source_name||"مصدر غير محدد";

    const domain=item.url_domain
     ?'<small>نطاق الرابط الوارد: '+esc(item.url_domain)+
      (item.aggregator_url?' · رابط وسيط/مجمّع':'')+'</small>'
     :"";

    const related=item.related_event_title
     ?'<p class="audit-related"><b>الحدث المرتبط:</b> '+
      esc(item.related_event_title)+' · #'+
      esc(item.related_event_id||"")+'</p>'+
      '<small>مصدر الحدث المحفوظ: '+
      esc(item.related_event_source||"غير محدد")+
      (item.related_event_domain?' · '+esc(item.related_event_domain):"")+
      '</small>'
     :"";

    const url=item.url&&/^https?:\/\//i.test(item.url)
     ?'<a href="'+esc(item.url)+
      '" target="_blank" rel="noopener noreferrer">فتح المادة الواردة ↗</a>'
     :"";

    const relatedUrl=item.related_event_url&&/^https?:\/\//i.test(item.related_event_url)
     ?'<a href="'+esc(item.related_event_url)+
      '" target="_blank" rel="noopener noreferrer">فتح رابط الحدث المحفوظ ↗</a>'
     :"";

    
    const matchLabels={
     exact_url:"تطابق الرابط",
     same_headline:"تطابق العنوان",
     same_incident:"تشابه الواقعة"
    };

    const matchKind=item.match_kind||item.match_reason||"";
    const matchLabel=matchLabels[matchKind]||"نوع المطابقة غير مسجل في هذا السجل";

    const duplicateNote=key==="duplicates"
     ?'<div class="audit-duplicate-note">'+
      '<b>نتيجة فحص التكرار:</b> '+esc(matchLabel)+
      (!matchKind?'<small>هذه عملية قديمة؛ لا يمكن تحديد نوع المطابقة دون بيانات إضافية.</small>':'')+
      '</div>'
     :"";

    return '<article class="audit-sample">'+
     '<b>'+esc(title)+'</b>'+
     '<small>المصدر الوارد: '+esc(source)+' · '+esc(item.published_at||"تاريخ غير متاح")+'</small>'+
     domain+related+duplicateNote+
     '<div>'+url+' '+relatedUrl+'</div>'+
     '</article>';

   }).join("")}
  </section>
 `).join("");

 if(auditLabFilter==="duplicates"&&!nonempty.length&&duplicateTotal){
  html='<section class="audit-sample-group">'+
   '<h3>تفصيل المطابقات</h3>'+
   '<article class="audit-sample">'+
   '<b>إجمالي المواد المكررة: '+duplicateTotal+'</b>'+
   '<p>تطابق الرابط: '+Number(breakdown.exact_url||0)+
   ' · تطابق العنوان: '+Number(breakdown.same_headline||0)+
   ' · تشابه الواقعة: '+Number(breakdown.same_incident||0)+'</p>'+
   '<small>لم تُحفظ عينات العناوين لهذه العملية؛ الأرقام مأخوذة من سجل الاستيراد.</small>'+
   '</article></section>';
 }

 details.innerHTML=html||
  '<p class="audit-empty">لا توجد عينات محفوظة ضمن هذا التصنيف في آخر عملية RSS. قد تكون هناك عناصر أكثر من حد العينات المحفوظ.</p>';
}

async function loadAuditLab(){
 const rows=await api("/api/audit");
 auditLabRows=Array.isArray(rows)?rows:[];
 renderAuditLab(auditLabRows);
 $("#auditList").innerHTML=auditLabRows.map(auditActivityCard).join("");
}
$("#refreshAuditLab")?.addEventListener("click",()=>loadAuditLab().catch(e=>toast(e.message)));
$("#auditFilters")?.addEventListener("click",e=>{
 const b=e.target.closest("[data-audit-filter]");if(!b)return;
 auditLabFilter=b.dataset.auditFilter;
 $("#auditFilters button").forEach(x=>x.classList.toggle("sel",x===b));
 if(auditLabRows.length) renderAuditLab(auditLabRows);
 else loadAuditLab().catch(err=>toast(err.message));
});
const ADMIN_VIEWS=["events","verify","sources","alerts","assessments","admin","monitorSources","workflow","markets","assistant"];
async function load(v){
 if(ADMIN_VIEWS.includes(v)&&!IS_ADMIN){location.replace("/admin");return}
 if(v==="home")dashboard();if(v==="live-map")await initLiveMap();if(v==="events")loadEvents();if(v==="verify")loadFactChecks();if(v==="sources")loadSources();if(v==="monitorSources")loadMonitorSources();if(v==="alerts")loadAlerts();if(v==="assessments")loadAssessments();if(v==="workflow")loadWorkflow();if(v==="markets"){loadMarketTicker();loadTickerSettings();}if(v==="assistant")initAssistant();if(v==="admin")await loadAuditLab()}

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
const factCheckForm=$("#factCheckForm");
let editingFactCheckId=null;
async function loadFactChecks(){
 const rows=await api("/api/admin/fact-checks");
 $("#verifyList").innerHTML=rows.map(x=>`<article class="card">
  <div><b>${esc(x.claim)}</b><p>${esc(x.verdict)} · ${esc(x.publication_status==="published"?"منشور":"مسودة")} · ${esc(x.slug)}</p>
  <p>${esc((x.report||"").slice(0,260))}</p>
  <div class="actions"><button type="button" onclick="editFactCheck(${x.id})">فتح وتحرير</button>
  ${x.publication_status==="published"?`<a class="btn" href="/fact-check/${encodeURIComponent(x.slug)}" target="_blank" rel="noopener">فتح المادة العامة</a><button type="button" class="muted" onclick="unpublishFactCheck(${x.id})">إلغاء النشر</button>`:`<button type="button" onclick="researchFactCheck(${x.id})">ابدأ البحث الآلي والتوثيق</button><button type="button" ${x.research_status!=="completed"?"disabled":""} onclick="publishFactCheck(${x.id})">نشر التقرير النهائي</button>`}</div></div></article>`).join("")||"<p>لا توجد مواد تحقق بعد.</p>";
}
function factSources(text){
 return String(text||"").split(/\r?\n/).map(line=>line.trim()).filter(Boolean).map(line=>{
  const p=line.split("|").map(x=>x.trim());
  return {title:p[0]||"مصدر",url:p[1]||"",publisher:p[2]||"",notes:p[3]||"",source_type:(p[4]||"secondary").toLowerCase()==="primary"?"primary":"secondary",comparison:p.slice(5).join(" | ")};
 });
}
window.editFactCheck=async id=>{
 const x=(await api("/api/admin/fact-checks")).find(y=>y.id===id);if(!x)return;
 editingFactCheckId=id;
 const f=factCheckForm;f.elements.claim.value=x.claim||"";f.elements.verdict.value=x.verdict||"غير محسوم";
 f.elements.confirmed_facts.value=x.confirmed_facts||"";f.elements.unverified_claims.value=x.unverified_claims||"";
 f.elements.missing_evidence.value=x.missing_evidence||"";f.elements.report.value=x.report||"";f.elements.evidence.value=x.evidence||"";
 f.elements.sources_text.value=(x.sources||[]).map(s=>[s.title,s.url,s.publisher,s.notes,s.source_type||"secondary",s.comparison||""].join(" | ")).join("\n");
 $("#factCheckStatus").textContent="تحرير المادة: "+x.slug;f.scrollIntoView({behavior:"smooth"});
};
window.researchFactCheck=async id=>{if(!confirm("سيبدأ النظام البحث الآلي عن مواد منشورة حول الادعاء. النتائج الأولية لا تثبت صحته أو زيفه. متابعة البحث؟"))return;try{const r=await api("/api/admin/fact-checks/"+id+"/research",{method:"POST"});toast("اكتمل البحث الأولي: "+r.sources_found+" مادة مكتشفة. يلزم مراجعة المصادر الأصلية قبل النشر.");await loadFactChecks();await window.editFactCheck(id)}catch(e){toast(e.message||"تعذر تنفيذ البحث الآلي")}};
window.publishFactCheck=async id=>{try{await api("/api/admin/fact-checks/"+id+"/publish",{method:"POST"});toast("تم نشر مادة التحقق");loadFactChecks()}catch(e){toast(e.message)}};
window.unpublishFactCheck=async id=>{if(!confirm("إلغاء نشر هذه المادة؟"))return;await api("/api/admin/fact-checks/"+id+"/unpublish",{method:"POST"});loadFactChecks()};
factCheckForm.onsubmit=async e=>{
 e.preventDefault();const f=e.target,d=Object.fromEntries(new FormData(f));
 const payload={claim:d.claim,verdict:d.verdict,confirmed_facts:d.confirmed_facts,unverified_claims:d.unverified_claims,missing_evidence:d.missing_evidence,report:d.report,evidence:d.evidence,sources:factSources(d.sources_text)};
 try{
  if(editingFactCheckId){await api("/api/admin/fact-checks/"+editingFactCheckId,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});toast("تم تحديث مسودة التحقق")}
  else{const created=await api("/api/admin/fact-checks",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});editingFactCheckId=created.id;toast("تم إنشاء ملف التحقق. يمكنك الآن بدء البحث الآلي.")}
  if(editingFactCheckId){$("#factCheckStatus").textContent="رقم الملف: "+editingFactCheckId+" — جاهز لبدء البحث الآلي.";}else{f.reset();$("#factCheckStatus").textContent=""}loadFactChecks();
 }catch(err){toast(err.message||"تعذر حفظ ملف التحقق")}
};
$("#newFactCheck").onclick=()=>{factCheckForm.reset();editingFactCheckId=null;$("#factCheckStatus").textContent="مسودة جديدة";$("#factCheckAudit").textContent=""};
$("#auditFactCheck").onclick=async()=>{
 if(!editingFactCheckId){toast("احفظ المسودة أولاً ثم شغّل فحص الاكتمال");return}
 try{
  const result=await api("/api/admin/fact-checks/"+editingFactCheckId+"/audit",{method:"POST"});
  $("#factCheckAudit").innerHTML="<b>فحص اكتمال الملف: "+result.passed+"/"+result.total+"</b><ul>"+result.checks.map(x=>"<li>"+(x.passed?"✓ ":"⚠ ")+esc(x.label)+"</li>").join("")+"</ul><p>"+esc(result.notice)+"</p>";
 }catch(err){toast(err.message||"تعذر فحص الملف")}
};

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
  const urls=(x.source_urls||[]).map(url=>/^https?:\/\//i.test(url)?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>`:"").filter(Boolean).join(" · ");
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
async function loadSources(){let a=await api("/api/sources");$("#sourceList").innerHTML=a.map(x=>`<article class="card"><div><b>${esc(x.name)}</b><p>${esc(x.url)} · ${esc(x.source_type)}</p></div><span class="tag">${esc(x.reliability)}</span><button class="muted" onclick="removeSource(${x.id})">حذف</button></article>`).join("");await loadSourceBlocks()}
async function loadSourceBlocks(){
 const host=$("#sourceBlockList");if(!host)return;
 const rows=await api("/api/admin/source-blocks");
 host.innerHTML=rows.map(x=>`<article class="card"><div><b>${esc(x.source_name||x.domain||"مصدر غير مسمى")}</b><p>${esc(x.domain||"لا يوجد نطاق محدد")} · ${esc(x.reason||"بلا سبب مسجل")}</p><small>حظر بواسطة: ${esc(x.created_by||"الأدمن")} · ${esc(x.created_at||"")}</small></div><button class="muted" onclick="unblockNewsSource(${x.id})">رفع الحظر</button></article>`).join("")||"<p>لا توجد مصادر محظورة.</p>";
}
window.unblockNewsSource=async id=>{
 if(!confirm("رفع الحظر عن هذا المصدر؟ قد تعود أخباره للظهور عند الاستيراد التالي."))return;
 try{await api("/api/admin/source-blocks/"+id,{method:"DELETE"});toast("تم رفع الحظر");await loadSourceBlocks();}catch(e){toast(e.message||"تعذر رفع الحظر");}
};
window.removeSource=async id=>{if(confirm("حذف المصدر؟")){await api("/api/sources/"+id,{method:"DELETE"});loadSources();dashboard()}};
$("#alertForm").onsubmit=async e=>{e.preventDefault();await api("/api/alerts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});e.target.reset();loadAlerts();dashboard();toast("تم إنشاء التنبيه")};
async function loadAlerts(){let a=await api("/api/alerts");$("#alertList").innerHTML=a.map(x=>`<article class="card"><div><b>${esc(x.title)}</b><p>${esc(x.details)}</p><span class="tag">${esc(x.severity)} · ${x.acknowledged?"مغلق":"مفتوح"}</span></div>${x.acknowledged?"":`<button onclick="ackAlert(${x.id})">تأكيد الاطلاع</button>`}</article>`).join("")}
window.ackAlert=async id=>{await api(`/api/alerts/${id}/ack`,{method:"POST"});loadAlerts();dashboard()};
const dryRunButton=$("#runRssDryRun");
if(dryRunButton){
 dryRunButton.onclick=async()=>{
  const feed=$("#rssDryRunFeed").value, host=$("#rssDryRunResult");
  dryRunButton.disabled=true; host.textContent="جارٍ جلب الخلاصة وفحصها في وضع القراءة فقط…";
  try{
   const result=await api("/api/qa/rss?feed_url="+encodeURIComponent(feed),{method:"POST"});
   const counts=result.counts||{};
   const metric=(label,value)=>'<div><small>'+label+'</small><b>'+Number(value||0).toLocaleString("ar")+'</b></div>';
   const cards=(result.items||[]).map(item=>{
    const issues=(item.quality_issues||[]).map(x=>'<li>'+esc(x)+'</li>').join("");
    const matched=item.matched_event_title?'<p>الحدث المطابق: '+esc(item.matched_event_title)+' · #'+esc(item.matched_event_id)+'</p>':"";
    const url=item.url&&/^https?:\/\//i.test(item.url)?'<a href="'+esc(item.url)+'" target="_blank" rel="noopener noreferrer">فتح المادة ↗</a>':"";
    return '<article class="dry-run-item"><b>'+esc(item.title)+'</b><span class="tag">'+esc(item.decision)+'</span>'+
     '<small>نتيجة منع التكرار: '+esc(item.dedup_status)+'</small>'+matched+
     (issues?'<ul>'+issues+'</ul>':"")+'<div>'+url+'</div></article>';
   }).join("");
   host.innerHTML='<p><b>محاكاة قراءة فقط</b> · '+esc(result.source)+' · '+esc(result.elapsed_seconds)+' ثانية</p>'+
    '<div class="dry-run-metrics">'+metric("مواد محللة",counts.parsed)+metric("مؤهلة للحفظ",counts.would_be_saved)+metric("مكررة",counts.duplicates)+metric("مرفوضة للجودة",counts.quality_rejected)+metric("خارج النافذة",counts.outside_time_window)+metric("خارج النطاق",counts.region_filtered)+metric("مصادر محظورة",counts.blocked)+'</div>'+
    (result.feed_parse_warning?'<p>تحذير تحليل الخلاصة: '+esc(result.feed_parse_warning)+'</p>':"")+
    '<div class="dry-run-list">'+cards+'</div><p class="dry-run-notice">'+esc(result.notice)+'</p>';
  }catch(err){host.textContent="تعذر تنفيذ المحاكاة: "+(err.message||"خطأ غير معروف");}
  finally{dryRunButton.disabled=false;}
 };
}
$("#ingest").onclick=async()=>{try{let d=await api("/api/ingest/gdelt",{method:"POST"});toast("تم استيراد "+d.added+" مادة");dashboard()}catch(e){toast(e.message)}};
$("#ingestRss").onclick=async()=>{
 try{
  let d=await api("/api/ingest/rss",{method:"POST"});
  const failed=Array.isArray(d.failed_sources)?d.failed_sources:[];
  toast("RSS: أضيف "+(d.added||0)+" · مكرر "+(d.duplicates_skipped||0)+" · فشل مصادر "+failed.length);
  const details=[
   "نتيجة فحص RSS",
   "المواد المفحوصة: "+(d.scanned||0),
   "المواد المضافة: "+(d.added||0),
   "المكررات: "+(d.duplicates_skipped||0),
   "أضيفت كمتابعة حديثة (من ساعة إلى 6 ساعات): "+(d.followup_added||0),
   "أقدم من 6 ساعات: "+(d.outside_time_window||0),
   "بلا تاريخ صالح: "+(d.missing_date||0),
   "بلا رابط أو عنوان: "+(d.missing_date_or_link||0),
   "خارج النطاق الجغرافي: "+(d.region_filtered||0),
   "مصادر محظورة: "+(d.blocked||0),
   "مصادر فشل اتصالها: "+failed.length,
   ...failed.map(x=>"• "+x.source+": "+x.error+(x.status_code?" (HTTP "+x.status_code+")":""))
  ];
  alert(details.join("\n"));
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

async function loadWorkflow(){
 const [rows,metrics]=await Promise.all([api("/api/admin/workflow"),api("/api/admin/operations")]);
 $("#wfPending").textContent=metrics.queue_pending;
 $("#wfPreliminary").textContent=metrics.ticker_preliminary;
 $("#wfPublished").textContent=metrics.ticker_published;
 $("#wfRejected").textContent=metrics.rejected;
 $("#workflowList").innerHTML=rows.map(x=>{
  const state={review:"بانتظار المراجعة",approved:"مقبول تحريرياً",rejected:"مستبعد",hold:"موقوف"}[x.workflow_status]||"غير محدد";
  const ticker=x.ticker_status==="preliminary"?"رصد أولي":x.ticker_status==="published"?"منشور":"غير منشور";
  const selected=Array.isArray(x.ticker_channels)?x.ticker_channels:["breaking"];
  const channelChecks=[["breaking","عاجل · تطورات فورية"],["field","رصد ميداني · الخريطة"],["political_economic","متابعة سياسية واقتصادية"]].map(([key,label])=>'<label style="display:inline-flex;gap:6px;margin:5px 10px 5px 0"><input type="checkbox" id="wf-channel-'+x.id+'-'+key+'" '+(selected.includes(key)?"checked":"")+' '+(key==="field"&&!(Number(x.latitude)>=-90&&Number(x.latitude)<=90&&Number(x.longitude)>=-180&&Number(x.longitude)<=180)?"title=\"يتطلب إحداثيات صحيحة\"":"")+'>'+label+'</label>').join("");
  const source=x.source_url&&/^https?:\/\//i.test(x.source_url)?'<a href="'+esc(x.source_url)+'" target="_blank" rel="noopener noreferrer">فتح رابط الوصول ↗</a>':"لا يوجد رابط وصول";
  const publisher=x.publisher_url&&/^https?:\/\//i.test(x.publisher_url)?'<a href="'+esc(x.publisher_url)+'" target="_blank" rel="noopener noreferrer">موقع الناشر ↗</a>':"رابط الناشر الأصلي غير متاح";
  const dateBasis=x.published_date_basis==="updated_fallback"?"وقت التحديث (بديل لغياب تاريخ النشر)":x.published_date_basis==="unknown"?"تاريخ غير محدد":"وقت النشر الأصلي حسب RSS";
   return '<article class="card"><div><b>'+esc(x.title)+'</b><p>'+esc(x.summary||"لا يوجد ملخص")+'</p><small>الناشر الأصلي: '+esc(x.source_name||"غير محدد")+'</small><p>'+publisher+'</p><small>بوابة وصول الخبر: '+esc(x.ingestion_source||"غير محددة")+'</small><p>'+source+'</p><small>وقت النشر: '+esc(x.published_at||"غير متاح")+' · '+esc(dateBasis)+'</small><small>آخر تحديث لدى الناشر: '+esc(x.source_updated_at||"غير متوفر")+'</small><small>وقت وصول المادة إلى المرصد: '+esc(x.ingested_at||"غير متوفر")+'</small><small>تاريخ صفحة الناشر: '+esc(x.publisher_verified_published_at||"لم يُفحص / غير متاح")+'</small><small>تحديث صفحة الناشر: '+esc(x.publisher_verified_updated_at||"غير متاح")+'</small><small>حالة فحص صفحة الناشر: '+esc(({found:"عُثر على تاريخ",not_found:"لم يُعثر على تاريخ",error:"تعذر الفحص",not_checked:"لم يُفحص"})[x.publisher_date_status||"not_checked"]||"غير محدد")+' · وقت الفحص: '+esc(x.publisher_date_checked_at||"—")+'</small><small>حالة المراجعة: '+esc(state)+' · الشريط: '+esc(ticker)+' · الثقة: '+esc(x.confidence||"غير متحقق")+'</small><label>قنوات النشر — اختر شريطاً أو أكثر</label><div>'+channelChecks+'</div><label>ملاحظات المراجع<textarea id="wf-note-'+x.id+'" rows="2">'+esc(x.review_notes||"")+'</textarea></label></div><div class="actions"><button class="muted" onclick="checkPublisherDate('+x.id+')">فحص تاريخ صفحة الناشر</button><button onclick="reviewWorkflow('+x.id+',\'preliminary\')">رصد أولي بالشريط</button><button onclick="reviewWorkflow('+x.id+',\'approve\')">اعتماد ونشر نهائي</button><button class="muted" onclick="reviewWorkflow('+x.id+',\'hold\')">إيقاف</button><button class="muted" onclick="reviewWorkflow('+x.id+',\'reject\')">استبعاد</button><button class="muted" onclick="deleteWorkflowEvent('+x.id+')">حذف الخبر</button><button class="danger" onclick="blockWorkflowSource('+x.id+')">حظر المصدر وحذف أخباره</button></div></article>';
 }).join("")||"<p>لا توجد أحداث في قائمة المراجعة.</p>";
}
window.checkPublisherDate=async id=>{
 if(!confirm("سيجلب المرصد صفحة الناشر لهذا الخبر لاستخراج تاريخ النشر والتحديث المعلن فيها. لن يتغير قرار المراجعة أو حالة النشر. متابعة؟"))return;
 try{
  const result=await api("/api/admin/events/"+id+"/check-publisher-date",{method:"POST"});
  toast(result.message||"اكتمل فحص صفحة الناشر");
  await loadWorkflow();
 }catch(e){toast(e.message||"تعذر فحص صفحة الناشر");}
};
window.reviewWorkflow=async(id,decision)=>{
 const notes=$("#wf-note-"+id)?.value||"";
 const channels=["breaking","field","political_economic"].filter(key=>$("#wf-channel-"+id+"-"+key)?.checked);
 const labels={preliminary:"رصد أولي",approve:"اعتماد ونشر نهائي",hold:"إيقاف",reject:"استبعاد"};
 if(!confirm("تأكيد قرار: "+labels[decision]+"؟"))return;
 try{await api("/api/admin/events/"+id+"/review",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({decision,notes,channels})});toast("تم تسجيل القرار");await loadWorkflow();}
 catch(e){toast(e.message||"تعذر تنفيذ القرار");}
};
$("#refreshWorkflow")?.addEventListener("click",()=>loadWorkflow().catch(e=>toast(e.message)));
window.deleteWorkflowEvent=async id=>{
 if(!confirm("تأكيد حذف هذا الخبر نهائياً من قاعدة بيانات المنصة؟"))return;
 try{await api("/api/events/"+id,{method:"DELETE"});toast("تم حذف الخبر");await loadWorkflow();await dashboard();}catch(e){toast(e.message||"تعذر حذف الخبر");}
};
window.blockWorkflowSource=async id=>{
 const reason=prompt("سبب حظر المصدر؟ سيتم منع جلبه مستقبلاً وحذف الأخبار الموجودة منه.");
 if(reason===null)return;
 if(!confirm("تأكيد حظر المصدر وحذف أخباره الحالية؟"))return;
 try{const result=await api("/api/admin/source-blocks/from-event/"+id,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({reason,remove_existing:true})});toast("تم حظر المصدر وحذف "+result.removed_events+" خبر");await loadWorkflow();await dashboard();if(typeof loadSourceBlocks==="function")await loadSourceBlocks();}catch(e){toast(e.message||"تعذر حظر المصدر");}
};


const marketForm=$("#marketTickerForm");
if(marketForm)marketForm.onsubmit=async e=>{
 e.preventDefault();
 const raw=Object.fromEntries(new FormData(e.target));
 raw.observed_at=raw.observed_at?new Date(raw.observed_at).toISOString():new Date().toISOString();
 try{await api("/api/admin/ticker",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(raw)});e.target.reset();toast("تم نشر تحديث السوق");loadMarketTicker();}
 catch(err){toast(err.message||"تعذر نشر التحديث");}
};
async function loadTickerSettings(){
 const cfg=await api("/api/admin/ticker/settings");
 for(const [key,prefix] of [["breaking","tickBreaking"],["field","tickField"],["political_economic","tickPolitical"]]){
  const row=cfg[key]||{};
  const enabled=$("#"+prefix+"Enabled"),speed=$("#"+prefix+"Speed");
  if(enabled)enabled.checked=!!row.enabled;
  if(speed)speed.value=row.speed_seconds||150;
 }
}
$("#saveTickerSettings")?.addEventListener("click",async()=>{
 const payload={
  breaking:{enabled:$("#tickBreakingEnabled").checked,speed_seconds:Number($("#tickBreakingSpeed").value)},
  field:{enabled:$("#tickFieldEnabled").checked,speed_seconds:Number($("#tickFieldSpeed").value)},
  political_economic:{enabled:$("#tickPoliticalEnabled").checked,speed_seconds:Number($("#tickPoliticalSpeed").value)}
 };
 const status=$("#tickerSettingsStatus");if(status)status.textContent="جارٍ الحفظ…";
 try{
  await api("/api/admin/ticker/settings",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  if(status)status.textContent="تم حفظ الإعدادات.";
  toast("تم حفظ إعدادات الأشرطة");
 }catch(e){if(status)status.textContent=e.message;toast(e.message||"تعذر حفظ الإعدادات");}
});
async function loadMarketTicker(){
 const rows=await api("/api/admin/ticker");
 const host=$("#marketTickerList");if(!host)return;
 host.innerHTML=rows.map(x=>'<article class="card"><div><b>'+esc(x.channel==="energy"?"أسواق الطاقة":"أسواق التنبؤ")+' · '+esc(x.headline)+'</b><p>'+esc(x.value||"")+' '+esc(x.change_text||"")+'</p><small>'+esc(x.source_name)+' · '+esc(x.observed_at)+'</small><p><a href="'+esc(x.source_url)+'" target="_blank" rel="noopener noreferrer">المصدر ↗</a></p></div><button class="muted" onclick="deleteMarketTicker('+x.id+')">حذف التحديث</button></article>').join("")||"<p>لا توجد تحديثات سوقية.</p>";
}
window.deleteMarketTicker=async id=>{if(!confirm("حذف تحديث السوق؟"))return;try{await api("/api/admin/ticker/"+id,{method:"DELETE"});loadMarketTicker();toast("تم حذف التحديث");}catch(e){toast(e.message)}};

let assistantPrepared=false;
function initAssistant(){
 const b=$("#assistantPrepare");if(!b||assistantPrepared)return;assistantPrepared=true;
 b.onclick=async()=>{
  const prompt=$("#assistantPrompt").value.trim();if(prompt.length<8){toast("اكتب سؤالاً أو مهمة أوضح");return;}
  const out=$("#assistantOutput");out.textContent="يجري إعداد موجز من قاعدة المرصد…";
  try{
   const [events,verifications,assessments]=await Promise.all([api("/api/events"),api("/api/verifications"),api("/api/assessments")]);
   const terms=prompt.toLowerCase().split(/\s+/).filter(x=>x.length>2);
   const score=x=>terms.reduce((n,t)=>n+(((x.title||"")+" "+(x.summary||"")+" "+(x.claim||"")+" "+(x.evidence||"")).toLowerCase().includes(t)?1:0),0);
   const related=events.map(x=>({kind:"حدث",row:x,score:score(x)})).concat(verifications.map(x=>({kind:"تحقق",row:x,score:score(x)}))).concat(assessments.map(x=>({kind:"تقييم",row:x,score:score(x)}))).filter(x=>x.score>0).sort((a,b)=>b.score-a.score).slice(0,12);
   const report=["موجز مساعد YOSIN Ar","المهمة: "+prompt,"","تنبيه: موجز آلي محلي يعتمد مطابقة كلمات مع السجلات المتاحة؛ ليس نموذج ذكاء اصطناعي توليدي ولا تحققاً مستقلاً.","","السجلات ذات الصلة:"];
   if(!related.length)report.push("لم أعثر على سجلات مطابقة مباشرة في قاعدة المرصد.");
   related.forEach((x,i)=>report.push((i+1)+". ["+x.kind+"] "+(x.row.title||x.row.claim||"تقييم")+"\n   المصدر: "+(x.row.source_name||x.row.analyst||"غير محدد")+"\n   الحالة: "+(x.row.status||x.row.verdict||"غير محددة")+"\n   الملخص: "+(x.row.summary||x.row.evidence||"غير متوفر")+"\n   الرابط: "+(x.row.source_url||"غير متوفر")));
   report.push("","فجوات التحقق: يلزم فتح المصادر الأصلية، ومقارنة توقيت النشر، والبحث عن مصدر مستقل ثانٍ قبل أي اعتماد تحريري.");
   out.textContent=report.join("\n");
  }catch(err){out.textContent="تعذر إعداد الموجز: "+err.message;}
 };
}

$("#copyMemo").onclick=async()=>{await navigator.clipboard.writeText($("#memo").value);toast("تم نسخ المذكرة")};
check();
