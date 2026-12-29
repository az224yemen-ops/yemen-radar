/* YOSIN Ar — authenticated administration controller */
(function(){
"use strict";
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function compactLinks(value){
 const raw=String(value==null?"":value), re=new RegExp("https?://[^\\s<>\\\"']+","g");
 let out="",last=0,m;
 while((m=re.exec(raw))){
  out+=esc(raw.slice(last,m.index));
  let url=m[0].replace(/[),.;،؛]+$/,"");
  let suffix=m[0].slice(url.length);
  out+='<a class="admin-compact-link" href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">فتح الرابط</a>'+esc(suffix);
  last=re.lastIndex;
 }
 return out+esc(raw.slice(last));
}
const msg=t=>{let x=$("#toast");if(x){x.textContent=t;x.classList.add("show");setTimeout(()=>x.classList.remove("show"),2400);}};
async function req(url,method="GET",body){let r=await fetch(url,{method,credentials:"same-origin",cache:"no-store",headers:{"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});let t=await r.text(),d={};try{d=t?JSON.parse(t):{};}catch(e){d=t;}if(r.status===401){location.href="/admin";throw Error("انتهت جلسة المدير");}if(!r.ok)throw Error(d.detail||("HTTP "+r.status));return d;}
const post=(u,d)=>req(u,"POST",d||{}),put=(u,d)=>req(u,"PUT",d||{}),del=u=>req(u,"DELETE");
const fd=f=>Object.fromEntries(new FormData(f).entries());
const dt=v=>v?String(v).replace("T"," ").slice(0,19):"—";
function view(id){$$(".view").forEach(x=>x.classList.toggle("hide",x.id!==id));$$("[data-view]").forEach(x=>x.classList.toggle("sel",x.dataset.view===id));localStorage.setItem("yr_admin_last_view",id);({home:dashboard,events:events,sources:sources,verify:checks,alerts:alerts,assessments:assessments,workflow:workflow,markets:markets,admin:audit}[id]||function(){})(); }
$$("[data-view]").forEach(b=>b.addEventListener("click",()=>view(b.dataset.view)));
$("#logout")?.addEventListener("click",()=>{let f=document.createElement("form");f.method="post";f.action="/api/logout";document.body.appendChild(f);f.submit();});

async function initMap(){const el=$("#map");if(!el||!window.L)return;try{const map=L.map(el,{scrollWheelZoom:false}).setView([15.5,47.5],5);L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"© OpenStreetMap contributors",maxZoom:18}).addTo(map);const g=await req("/api/geojson");const layer=L.geoJSON(g,{pointToLayer:(feature,latlng)=>L.circleMarker(latlng,{radius:6,color:"#22d3ee",fillColor:"#ffb020",fillOpacity:.8,weight:1}),onEachFeature:(feature,marker)=>{const p=feature.properties||{};marker.bindPopup("<b>"+esc(p.title)+"</b><br>"+esc(p.location||p.country||""));}}).addTo(map);if(layer.getBounds().isValid())map.fitBounds(layer.getBounds().pad(.12));setTimeout(()=>map.invalidateSize(),150);}catch(e){const note=document.createElement("p");note.className="pub-note";note.textContent="تعذر تحميل خريطة الأحداث: "+e.message;el.appendChild(note);}}
async function ingest(url,label,b){try{if(b)b.disabled=true;msg("جارٍ تشغيل "+label+"…");const d=await post(url,{});msg(label+" — أضيف "+(d.added??0)+" · فُحص "+(d.scanned??d.checked??0));await dashboard();await workflow();}catch(e){msg("تعذر "+label+": "+e.message);}finally{if(b)b.disabled=false;}}
$("#ingestRss")?.addEventListener("click",e=>ingest("/api/ingest/rss","استيراد RSS",e.currentTarget));
$("#ingestUSGS")?.addEventListener("click",e=>ingest("/api/ingest/usgs","استيراد USGS",e.currentTarget));
$("#ingest")?.addEventListener("click",e=>ingest("/api/ingest/gdelt","استيراد GDELT",e.currentTarget));
$("#refreshPipeline")?.addEventListener("click",dashboard);
function sourceDetailText(value){
  let data=value;
  for(let i=0;i<2&&typeof data==="string";i++){try{data=JSON.parse(data);}catch(e){break;}}
  if(data&&typeof data==="object"){
    if(typeof data.summary==="string")return data.summary;
    if(data.diagnostics&&typeof data.diagnostics.summary==="string")return data.diagnostics.summary;
    return "سُجلت المحاولة؛ تفاصيل العينات محفوظة في سجل التشخيص.";
  }
  let text=String(data||"").trim();
  const urlStart=text.indexOf("https://");
  if(urlStart>=0)text=text.slice(0,urlStart)+"[رابط مخفي]";
  return text?text.slice(0,180):"لا توجد تفاصيل إضافية.";
}
async function dashboard(){try{let [d,o,p]=await Promise.all([req("/api/dashboard"),req("/api/admin/operations"),req("/api/ingest/status")]);["events","sources","verifications","alerts"].forEach((k,i)=>$("#"+["nEvents","nSources","nVerify","nAlerts"][i]).textContent=d[k]||0);$("#latest").innerHTML=(d.latest||[]).map(x=>"<article class='admin-card'><b>"+esc(x.title)+"</b><p>"+esc(x.summary)+"</p><small>"+esc(x.source_name)+" · "+dt(x.published_at)+"</small></article>").join("")||"<p class='muted'>لا توجد أحداث مسجلة.</p>";$("#pipelineNote").textContent=(p.pipeline_note||"حالة الاستيعاب")+" · "+dt(p.server_time);$("#pipelineSources").innerHTML=Object.entries(p.sources||{}).map(([k,v])=>"<article class='admin-card'><b>"+esc(k)+"</b><p>"+esc(v.status==="attempt_recorded"?"آخر محاولة مسجلة":"لم تسجل محاولة بعد")+"</p><small>"+compactLinks(sourceDetailText(v.details))+"</small><small>"+dt(v.last_attempt_at)+"</small></article>").join("");$("#pipelineStorage").innerHTML=[["إجمالي الأحداث",p.storage?.events_total],["مصادر الرصد المهيأة",d.monitor_sources],["أسماء مصادر الأحداث",d.event_source_names],["روابط المصادر المسجلة",d.event_source_urls],["ذات إحداثيات",p.storage?.geolocated_events],["بانتظار المراجعة",o.queue_pending],["رصد أولي",o.ticker_preliminary],["منشور",o.ticker_published],["مستبعد",o.rejected]].map(x=>"<article><span>"+x[0]+"</span><strong>"+(x[1]??0)+"</strong></article>").join("");}catch(e){msg(e.message);}}
let ev=[];
async function events(){try{ev=await req("/api/admin/workflow");renderEvents(ev);}catch(e){msg(e.message);}}
function renderEvents(a){$("#eventTable").innerHTML="<div class='table-scroll'><table><thead><tr><th>#</th><th>الحدث</th><th>المصدر</th><th>الحالة</th><th></th></tr></thead><tbody>"+a.map(x=>{let locked=x.workflow_status==="approved"||x.ticker_status==="published",published=x.workflow_status==="approved"&&x.ticker_status==="published";let edit=published?"<button data-revision='"+x.id+"'>إنشاء مسودة تعديل</button>":locked?"<button disabled>حالة النشر تتطلب مراجعة</button>":"<button data-edit='"+x.id+"'>تعديل</button>";return "<tr><td>"+x.id+"</td><td><b>"+esc(x.title)+"</b><small>"+esc(x.country)+" · "+esc(x.location)+"</small></td><td>"+esc(x.source_name)+"</td><td>"+esc(x.workflow_status||x.status)+"</td><td>"+edit+" <button class='danger' data-rm='"+x.id+"'>حذف</button></td></tr>";}).join("")+"</tbody></table></div>";$$("[data-edit]").forEach(b=>b.onclick=()=>{let x=ev.find(z=>z.id==b.dataset.edit),f=$("#eventForm");Object.keys(x).forEach(k=>{let z=f.elements[k];if(z)z.value=x[k]||"";});f.classList.remove("hide");});$$("[data-revision]").forEach(b=>b.onclick=async()=>{try{await req("/api/admin/events/"+b.dataset.revision+"/revision","POST",{});msg("تم إنشاء مسودة مستقلة تحت المراجعة؛ بقيت النسخة المنشورة كما هي.");events();}catch(e){msg("تعذر إنشاء مسودة التعديل: "+e.message);}});$$("[data-rm]").forEach(b=>b.onclick=async()=>{if(confirm("حذف الحدث نهائياً؟"))try{await del("/api/events/"+b.dataset.rm);events();}catch(e){msg(e.message);}});}
$("#search")?.addEventListener("input",e=>renderEvents(ev.filter(x=>(x.title+" "+x.summary+" "+x.country+" "+x.location).toLowerCase().includes(e.target.value.toLowerCase()))));
$("#newEvent")?.addEventListener("click",()=>{$("#eventForm").reset();$("#eventForm").elements.id.value="";$("#eventForm").classList.remove("hide");});
$("#cancel")?.addEventListener("click",()=>$("#eventForm").classList.add("hide"));
$("#eventForm")?.addEventListener("submit",async e=>{e.preventDefault();let d=fd(e.currentTarget),id=d.id;delete d.id;try{await req(id?"/api/events/"+id:"/api/events",id?"PUT":"POST",d);msg("تم حفظ الحدث");e.currentTarget.classList.add("hide");events();dashboard();}catch(x){msg(x.message);}});
async function sources(){renderCenterSourceHealth();try{let [a,b]=await Promise.all([req("/api/sources"),req("/api/admin/source-blocks")]);$("#sourceList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.name)+"</b><p>"+esc(x.url)+"</p><small>"+esc(x.source_type)+" · "+esc(x.reliability)+"</small><button class='danger' data-srcdel='"+x.id+"'>حذف</button></article>").join("");$("#sourceBlockList").innerHTML=b.map(x=>"<article class='admin-card'><b>"+esc(x.domain||x.source_name)+"</b><p>"+esc(x.reason)+"</p><button data-unblock='"+x.id+"'>رفع الحظر</button></article>").join("");$$("[data-srcdel]").forEach(x=>x.onclick=async()=>{try{await del("/api/sources/"+x.dataset.srcdel);sources();}catch(e){msg(e.message);}});$$("[data-unblock]").forEach(x=>x.onclick=async()=>{try{await del("/api/admin/source-blocks/"+x.dataset.unblock);sources();}catch(e){msg(e.message);}});}catch(e){msg(e.message);}}
$("#sourceForm")?.addEventListener("submit",async e=>{e.preventDefault();try{await post("/api/sources",fd(e.currentTarget));e.currentTarget.reset();sources();msg("تمت إضافة المصدر");}catch(x){msg(x.message);}});
async function alerts(){try{let a=await req("/api/alerts");$("#alertList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.title)+"</b><p>"+esc(x.details)+"</p><small>"+esc(x.severity)+"</small>"+(!x.acknowledged?" <button data-ack='"+x.id+"'>إغلاق</button>":" · مغلق")+"</article>").join("");$$("[data-ack]").forEach(b=>b.onclick=async()=>{try{await post("/api/alerts/"+b.dataset.ack+"/ack");alerts();}catch(e){msg(e.message);}});}catch(e){msg(e.message);}}
$("#alertForm")?.addEventListener("submit",async e=>{e.preventDefault();try{await post("/api/alerts",fd(e.currentTarget));e.currentTarget.reset();alerts();msg("تم إنشاء التنبيه");}catch(x){msg(x.message);}});
async function assessments(){try{let a=await req("/api/assessments");$("#assessmentList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.title)+"</b><p>"+esc(x.region)+" · "+esc(x.level)+" · "+esc(x.status)+"</p><p>"+esc(x.evidence)+"</p><small>"+esc(x.confidence)+"</small></article>").join("");}catch(e){msg(e.message);}}
$("#assessmentForm")?.addEventListener("submit",async e=>{e.preventDefault();let d=fd(e.currentTarget);d.source_urls=d.source_urls.split(/\r?\n/).filter(Boolean);try{await post("/api/assessments",d);e.currentTarget.reset();assessments();msg("تم حفظ التقييم");}catch(x){msg(x.message);}});
async function checks(){try{let a=await req("/api/admin/fact-checks");$("#verifyList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.claim)+"</b><p>"+esc(x.verdict)+" · "+esc(x.publication_status)+" · "+esc(x.research_status)+"</p><div class='actions'><button data-editfc='"+x.id+"'>تحرير</button><button data-research='"+x.id+"'>بحث أولي</button><button data-fcaudit='"+x.id+"'>فحص اكتمال</button>"+(x.publication_status==="published"?"<button data-unpub='"+x.id+"'>إلغاء النشر</button>":"<button data-pub='"+x.id+"'>نشر</button>")+"</div></article>").join("");$("[data-editfc]").forEach(b=>b.onclick=async()=>{try{let rows=await req("/api/admin/fact-checks"),x=rows.find(z=>z.id==b.dataset.editfc);if(!x)return;window.yrEditingFactCheck=x.id;let f=$("#factCheckForm");f.elements.claim.value=x.claim||"";f.elements.verdict.value=x.verdict||"غير محسوم";f.elements.confirmed_facts.value=x.confirmed_facts||"";f.elements.unverified_claims.value=x.unverified_claims||"";f.elements.missing_evidence.value=x.missing_evidence||"";f.elements.report.value=x.report||"";f.elements.evidence.value=x.evidence||"";f.elements.sources_text.value=(x.sources||[]).map(s=>[s.title,s.url,s.publisher,s.notes].join(" | ")).join("\n");f.scrollIntoView({behavior:"smooth"});msg("تم تحميل ملف التحقق للتحرير");}catch(e){msg(e.message);}});$("[data-research]").forEach(b=>b.onclick=()=>fc("/api/admin/fact-checks/"+b.dataset.research+"/research"));$$("[data-fcaudit]").forEach(b=>b.onclick=()=>fc("/api/admin/fact-checks/"+b.dataset.fcaudit+"/audit"));$$("[data-pub]").forEach(b=>b.onclick=()=>fc("/api/admin/fact-checks/"+b.dataset.pub+"/publish"));$$("[data-unpub]").forEach(b=>b.onclick=()=>fc("/api/admin/fact-checks/"+b.dataset.unpub+"/unpublish"));}catch(e){msg(e.message);}}
async function fc(u){try{let d=await post(u);msg(d.notice||d.message||"تم تنفيذ الإجراء");checks();}catch(e){msg(e.message);}}
$("#factCheckForm")?.addEventListener("submit",async e=>{e.preventDefault();let d=fd(e.currentTarget);d.sources=d.sources_text.split(/\r?\n/).filter(Boolean).map(s=>{let p=s.split("|");return {title:(p[0]||"مصدر").trim(),url:(p[1]||"").trim(),publisher:(p[2]||"").trim(),notes:(p[3]||"").trim()};});delete d.sources_text;try{let r=window.yrEditingFactCheck?await put("/api/admin/fact-checks/"+window.yrEditingFactCheck,d):await post("/api/admin/fact-checks",d);window.yrEditingFactCheck=null;msg("تم حفظ ملف التحقق "+(r.slug||""));e.currentTarget.reset();checks();}catch(x){msg(x.message);}});
$("#auditFactCheck")?.addEventListener("click",()=>msg("احفظ ملف التحقق أولاً ثم استخدم فحص الاكتمال من السجل."));
$("#newFactCheck")?.addEventListener("click",()=>{window.yrEditingFactCheck=null;$("#factCheckForm").reset();});
async function workflow(){try{let [a,o]=await Promise.all([req("/api/admin/workflow"),req("/api/admin/operations")]);$("#wfPending").textContent=o.queue_pending;$("#wfPreliminary").textContent=o.ticker_preliminary;$("#wfPublished").textContent=o.ticker_published;$("#wfRejected").textContent=o.rejected;$("#workflowList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.title)+"</b><p>"+esc(x.summary)+"</p><small>"+esc(x.source_name)+" · "+dt(x.published_at)+" · "+esc(x.workflow_status)+"</small><div class='actions'><button data-decision='approve' data-id='"+x.id+"'>نشر نهائي</button><button data-decision='preliminary' data-id='"+x.id+"'>رصد أولي</button><button data-decision='hold' data-id='"+x.id+"'>تعليق</button><button class='danger' data-decision='reject' data-id='"+x.id+"'>استبعاد</button><button data-datecheck='"+x.id+"'>فحص تاريخ الناشر</button></div></article>").join("");$$("[data-decision]").forEach(b=>b.onclick=async()=>{try{await post("/api/admin/events/"+b.dataset.id+"/review",{decision:b.dataset.decision,channels:["breaking"],notes:prompt("ملاحظات المراجع:","")||""});workflow();msg("تم تسجيل القرار");}catch(e){msg(e.message);}});$$("[data-datecheck]").forEach(b=>b.onclick=async()=>{try{let d=await post("/api/admin/events/"+b.dataset.datecheck+"/check-publisher-date");msg(d.message);}catch(e){msg(e.message);}});}catch(e){msg(e.message);}}
$("#refreshWorkflow")?.addEventListener("click",workflow);
async function markets(){try{let [a,s,auto]=await Promise.all([req("/api/admin/ticker"),req("/api/admin/ticker/settings"),req("/api/admin/ticker/auto")]);renderAutoTickerSettings(auto);$("#marketTickerList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.headline)+"</b><p>"+esc(x.channel)+" · "+esc(x.value)+" · "+esc(x.change_text)+"</p><small>"+esc(x.source_name)+" · "+dt(x.observed_at)+"</small><button class='danger' data-tickerdel='"+x.id+"'>حذف</button></article>").join("");[["breaking","Breaking"],["field","Field"],["political_economic","Political"]].forEach(([k,p])=>{let v=s[k]||{};if($("#tick"+p+"Enabled"))$("#tick"+p+"Enabled").checked=v.enabled!==false;if($("#tick"+p+"Speed"))$("#tick"+p+"Speed").value=v.speed_seconds||150;});$$("[data-tickerdel]").forEach(b=>b.onclick=async()=>{try{await del("/api/admin/ticker/"+b.dataset.tickerdel);markets();}catch(e){msg(e.message);}});}catch(e){msg(e.message);}}
function renderAutoTickerSettings(data){
 if(!data)return;
 const energy=data.energy||{},prediction=data.prediction||{};
 if($("#autoEnergyEnabled"))$("#autoEnergyEnabled").checked=!!energy.enabled;
 if($("#autoPredictionEnabled"))$("#autoPredictionEnabled").checked=!!prediction.enabled;
 if($("#autoTickerInterval"))$("#autoTickerInterval").value=String(energy.interval_minutes||prediction.interval_minutes||60);
 const rows=[["الطاقة",energy],["التنبؤ",prediction]];
 const host=$("#autoTickerResults");if(host)host.innerHTML=rows.map(([label,x])=>"<article class='admin-card'><b>"+label+"</b><p>آخر نجاح: "+esc(dt(x.last_success_at))+" · آخر محاولة: "+esc(dt(x.last_attempt_at))+"</p><small>"+(x.enabled?"التحديث التلقائي مفعّل":"التحديث التلقائي متوقف")+" · عناصر آخر تحديث: "+(x.last_items_count||0)+(x.last_error?" · "+esc(x.last_error):"")+"</small></article>").join("");
 if($("#autoTickerStatus"))$("#autoTickerStatus").value=rows.every(([,x])=>x.enabled)?"الشريطان مفعّلان":rows.some(([,x])=>x.enabled)?"تحديث تلقائي جزئي":"التحديث التلقائي متوقف";
}
$("#saveAutoTickerSettings")?.addEventListener("click",async()=>{
 const interval=Number($("#autoTickerInterval")?.value||60);
 try{const data=await put("/api/admin/ticker/auto",{channels:{energy:{enabled:!!$("#autoEnergyEnabled")?.checked,interval_minutes:interval},prediction:{enabled:!!$("#autoPredictionEnabled")?.checked,interval_minutes:interval}}});renderAutoTickerSettings(data);msg("تم حفظ إعدادات التحديث التلقائي");}
 catch(e){msg("تعذر حفظ الإعدادات: "+e.message);}
});
$("#runAutoTickerNow")?.addEventListener("click",async()=>{
 const button=$("#runAutoTickerNow");if(button){button.disabled=true;button.textContent="جارٍ تحديث الشريطين…";}
 try{const result=await post("/api/admin/ticker/auto/run",{channel:"all"});await markets();const rows=result.results||[];msg(rows.map(x=>(x.channel==="energy"?"الطاقة":"التنبؤ")+": "+(x.ok?"تم تحديث "+x.items+" عناصر":"تعذّر التحديث — "+x.error)).join(" | "));}
 catch(e){msg("تعذر تشغيل التحديث: "+e.message);}
 finally{if(button){button.disabled=false;button.textContent="تشغيل التحديث الآن";}}
});
$("#marketTickerForm")?.addEventListener("submit",async e=>{e.preventDefault();let d=fd(e.currentTarget);if(d.observed_at)d.observed_at=new Date(d.observed_at).toISOString();try{await post("/api/admin/ticker",d);e.currentTarget.reset();markets();msg("تم نشر تحديث السوق");}catch(x){msg(x.message);}});
$("#saveTickerSettings")?.addEventListener("click",async()=>{let g=p=>({enabled:$("#tick"+p+"Enabled").checked,speed_seconds:+$("#tick"+p+"Speed").value});try{await put("/api/admin/ticker/settings",{breaking:g("Breaking"),field:g("Field"),political_economic:g("Political")});$("#tickerSettingsStatus").textContent="تم الحفظ";msg("تم حفظ إعدادات الأشرطة");}catch(e){msg(e.message);}});
$("#runRssDryRun")?.addEventListener("click",async()=>{let o=$("#rssDryRunResult");o.textContent="جارٍ الفحص للقراءة فقط…";try{let r=await fetch("/api/qa/rss?feed_url="+encodeURIComponent($("#rssDryRunFeed").value),{method:"POST",credentials:"same-origin"}),d=await r.json();if(!r.ok)throw Error(d.detail||"فشل الفحص");o.innerHTML="<b>محاكاة قراءة فقط — لم يتم الحفظ</b><p>"+esc(d.source)+" · "+d.parsed_count+" مادة</p><p>"+Object.entries(d.counts).map(x=>esc(x[0])+": "+x[1]).join(" · ")+"</p>"+d.items.slice(0,25).map(x=>"<p><b>"+esc(x.decision)+"</b> — "+esc(x.title)+"</p>").join("");}catch(e){o.textContent=e.message;}});
async function audit(){try{let [a,o]=await Promise.all([req("/api/audit"),req("/api/admin/operations")]);$("#auditList").innerHTML=a.map(x=>"<article class='admin-card'><b>"+esc(x.action)+"</b><p>"+compactLinks(x.details)+"</p><small>"+dt(x.created_at)+"</small></article>").join("");$("#auditLabSummary").textContent="مراجعة: "+o.queue_pending+" · أولي: "+o.ticker_preliminary+" · منشور: "+o.ticker_published+" · مستبعد: "+o.rejected;}catch(e){msg(e.message);}}
$("#refreshAuditLab")?.addEventListener("click",audit);
$("#assistantPrepare")?.addEventListener("click",()=>{$("#assistantOutput").textContent="موجز إعداد المهمة: "+$("#assistantPrompt").value+"\n\nهذه الصفحة لا تتصل حالياً بمزود ذكاء اصطناعي؛ يلزم ربط آمن قبل تفعيل التوليد.";});
$("#copyMemo")?.addEventListener("click",()=>navigator.clipboard?.writeText($("#memo").value).then(()=>msg("تم نسخ المذكرة")));
$("#adminSearchBtn")?.addEventListener("click",()=>{$("#adminSearchModal").classList.remove("hide");$("#adminSearchInput").focus();});
$("#closeAdminSearch")?.addEventListener("click",()=>$("#adminSearchModal").classList.add("hide"));
$("#adminSearchInput")?.addEventListener("input",async e=>{let q=e.target.value.trim();if(q.length<2)return;try{let a=await req("/api/admin/workflow?q="+encodeURIComponent(q));$("#adminSearchResults").innerHTML=a.slice(0,25).map(x=>"<div class='admin-search-result'>"+esc(x.title)+"<small>"+esc(x.source_name)+"</small></div>").join("")||"لا توجد نتائج";}catch(x){$("#adminSearchResults").textContent=x.message;}});
const LIVE_BROWSER_SOURCES=[
 {name:"ADSB.lol — تتبع الطيران",url:"https://api.adsb.lol/v2/lat/15/lon/45/dist/250",kind:"json"},
 {name:"OpenSky Network — تتبع الطيران",url:"https://opensky-network.org/api/states/all?lamin=12&lomin=42&lamax=32&lomax=56",kind:"json"},
 {name:"NASA EONET — الأحداث الطبيعية",url:"https://eonet.gsfc.nasa.gov/api/v3/events?limit=1",kind:"json"},
 {name:"USGS — الزلازل",url:"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson",kind:"json"},
 {name:"Digitraffic — AIS البحري",url:"https://meri.digitraffic.fi/api/ais/v1/locations",kind:"json"},
 {name:"Open-Meteo — الطقس",url:"https://api.open-meteo.com/v1/forecast?latitude=15.5&longitude=47.5&current=temperature_2m",kind:"json"}
];
async function probeLiveSource(source){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000),started=performance.now();
 try{
  const response=await fetch(source.url,{method:"GET",mode:"cors",cache:"no-store",signal:controller.signal,headers:{"Accept":"application/json"}});
  if(!response.ok)throw new Error("HTTP "+response.status);
  const body=await response.json();
  if(!body||typeof body!=="object")throw new Error("استجابة غير متوقعة");
  return {name:source.name,status:"online",detail:"استجابة HTTP "+response.status+" · "+Math.round(performance.now()-started)+" ms"};
 }catch(error){
  const detail=error&&error.name==="AbortError"?"انتهت المهلة (8 ثوانٍ)":(error&&error.message==="Failed to fetch"?"تعذر الوصول من المتصفح؛ قد تكون قيود CORS أو الشبكة.":String(error.message||error));
  return {name:source.name,status:"offline",detail:detail};
 }finally{clearTimeout(timer);}
}
function renderCenterSourceHealth(){
 const meta=$("#centerSourceHealthMeta"),host=$("#centerSourceHealthList");if(!meta||!host)return;
 let snapshot=null;try{snapshot=JSON.parse(localStorage.getItem("yr_center_source_health_v1")||"null");}catch(e){}
 host.replaceChildren();
 if(!snapshot||!snapshot.sources||typeof snapshot.sources!=="object"||!Object.keys(snapshot.sources).length){meta.textContent="لم تصل بيانات مراقبة من المركز بعد. افتح الواجهة العامة واترك مركز الاستخبارات يكمل فحص الوحدات أولاً.";host.textContent="لا توجد نتائج مسجلة حتى الآن.";return;}
 const saved=Number(snapshot.savedAt)||0,stale=saved>0&&Date.now()-saved>30*60*1000;
 const fmt=t=>t?new Date(t).toLocaleString("ar-YE",{hour12:false}):"لم ينجح بعد";
 const entries=Object.entries(snapshot.sources).sort((a,b)=>a[0].localeCompare(b[0]));
 const good=entries.filter(([,v])=>v.state==="connected").length;
 meta.textContent="آخر تسجيل: "+(saved?fmt(saved):"غير معروف")+" · مصادر: "+entries.length+" · ناجحة في آخر محاولة: "+good+(stale?" · البيانات قديمة":"");
 entries.forEach(([name,item])=>{
  const card=document.createElement("article");card.className="admin-card";
  const title=document.createElement("b");title.textContent=name;card.appendChild(title);
  const detail=document.createElement("p");detail.textContent="آخر نجاح: "+fmt(item.lastSuccess)+" · آخر محاولة: "+fmt(item.lastAttempt);card.appendChild(detail);
  const counts=document.createElement("small");counts.textContent="نجاح "+(Number(item.ok)||0)+" · فشل "+(Number(item.fail)||0)+(item.error?" · "+String(item.error).slice(0,140):"");card.appendChild(counts);
  const state=document.createElement("p");state.className="pub-note";state.textContent=item.state==="connected"?"متصل في آخر محاولة":"متعثر في آخر محاولة";card.appendChild(state);host.appendChild(card);
 });
}
$("#refreshCenterSourceHealth")?.addEventListener("click",renderCenterSourceHealth);
async function checkLiveSources(){
 const button=$("#checkLiveSources"),status=$("#liveSourceCheckStatus"),host=$("#liveSourceCheckResults");
 if(!button||!status||!host)return;
 button.disabled=true;status.textContent="جارٍ فحص المصادر من هذا المتصفح…";host.innerHTML="";
 try{
  const results=await Promise.all(LIVE_BROWSER_SOURCES.map(probeLiveSource));
  host.innerHTML=results.map(x=>"<article class='admin-card live-source-result'><b>"+esc(x.name)+"</b><p>"+esc(x.status==="online"?"متاح من المتصفح":"تعذر الوصول من المتصفح")+"</p><small>"+esc(x.detail)+"</small></article>").join("");
  const ok=results.filter(x=>x.status==="online").length;
  status.textContent="اكتمل الفحص: "+ok+" من "+results.length+" مصادر استجابت من المتصفح. هذا اختبار اتصال وليس ضماناً لاستمرارية تدفق البيانات.";
 }catch(error){status.textContent="تعذر إكمال الفحص: "+String(error.message||error);}
 finally{button.disabled=false;}
}
$("#checkLiveSources")?.addEventListener("click",checkLiveSources);
async function init(){try{await req("/api/me");$("#app").classList.remove("hide");let v=localStorage.getItem("yr_admin_last_view");view(v&&$("#"+v)?v:"home");}catch(e){location.href="/admin";}}
init();
})();
