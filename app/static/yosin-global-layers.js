/* YOSIN Ar — global layer catalog. UI registry only; it never fabricates source data. */
(function () {
  "use strict";
  if (window.YOSINGlobalLayers) return;

  const ITEMS = [
    ["terrain","استكشاف الأرض","خرائط أساس","BASE","basemap-light"],
    ["satellite","صور الأقمار الصناعية","خرائط أساس","BASE","basemap-sat"],
    ["hotspots","بؤر الأحداث","الأحداث","LIVE","events"],
    ["conflict","الأحداث والنزاعات","الأحداث","LIVE","events"],
    ["bases","مواقع عسكرية مرجعية","مراجع جغرافية","PENDING",""],
    ["nuclear","المنشآت النووية المرجعية","مراجع جغرافية","PENDING",""],
    ["gamma","مؤشرات الإشعاع","مراجع جغرافية","PENDING",""],
    ["radiation","رصد الإشعاع البيئي","مراجع جغرافية","PENDING",""],
    ["spaceports","مراكز الإطلاق الفضائي","مراجع جغرافية","PENDING",""],
    ["cables","كابلات الاتصالات البحرية","البنية التحتية","PENDING",""],
    ["pipelines","شبكات خطوط الأنابيب","البنية التحتية","PENDING",""],
    ["storage","مرافق التخزين","البنية التحتية","PENDING",""],
    ["fuel","مرافق الطاقة والوقود","البنية التحتية","PENDING",""],
    ["datacenters","مراكز البيانات","البنية التحتية","PENDING",""],
    ["milactivity","النشاط العسكري — سياق عام","تحليل ومراجع","PENDING",""],
    ["ships","حركة الملاحة البحرية","النقل","LIVE","ships"],
    ["shipping","ممرات الشحن البحرية","النقل","PENDING",""],
    ["flights","حركة الطيران المدني ADS-B","النقل","LIVE","aircraft"],
    ["missiles","مؤشرات الصواريخ — سياق تاريخي","تحليل ومراجع","PENDING",""],
    ["drones","تصنيف الطائرات غير المأهولة","النقل","LIMITED","uav"],
    ["flightdelays","تأخيرات الطيران","النقل","PENDING",""],
    ["airemergency","تنبيهات الطيران العامة","النقل","PENDING",""],
    ["protests","الاحتجاجات العامة","الأحداث","PENDING",""],
    ["ucdp","بيانات النزاعات الموثقة","الأحداث","PENDING",""],
    ["displacement","النزوح والاحتياجات الإنسانية","الإنساني","PENDING",""],
    ["climate","مؤشرات المناخ","البيئة","PENDING",""],
    ["weather","الطقس","البيئة","PENDING",""],
    ["roads","شبكات الطرق","البنية التحتية","PENDING",""],
    ["yemenalerts","تنبيهات اليمن المعتمدة","الأحداث","LIVE","events"],
    ["netoutages","انقطاعات الشبكة","الاتصالات","PENDING",""],
    ["cyberthreats","مؤشرات التهديدات السيبرانية","الاتصالات","PENDING",""],
    ["cyberincidents","الحوادث السيبرانية المنشورة","الاتصالات","PENDING",""],
    ["natural","الأحداث الطبيعية — NASA EONET","البيئة","LIVE","eonet"],
    ["fires","حرائق الغطاء الأرضي","البيئة","PENDING",""],
    ["straits","المضائق والممرات البحرية","النقل","PENDING",""],
    ["economy","المؤشرات الاقتصادية","الاقتصاد","PENDING",""],
    ["minerals","المعادن والموارد","الاقتصاد","PENDING",""],
    ["jamming","مؤشرات التشويش المنشورة","الاتصالات","PENDING",""],
    ["orbital","الأقمار الصناعية المدارية","الفضاء","LIVE","sats"],
    ["fragility","مؤشرات الهشاشة","التحليل","PENDING",""],
    ["resilience","مؤشرات الصمود","التحليل","PENDING",""],
    ["sanctions","قوائم العقوبات المنشورة","التحليل","PENDING",""],
    ["industry","النشاط الصناعي","الاقتصاد","PENDING",""],
    ["water","الموارد المائية","البيئة","PENDING",""],
    ["daynight","تعاقب الليل والنهار","الفضاء","PENDING",""],
    ["cameras","الكاميرات العامة المتاحة","مصادر مرئية","LIVE","cameras"],
    ["disease","المؤشرات الصحية المنشورة","الإنساني","PENDING",""]
  ].map(([id,name,group,status,liveKey]) => ({id,name,group,status,liveKey}));

  const STATUS = {
    BASE:["طبقة أساس","base"], LIVE:["مصدر حي عبر المنصة","live"],
    LIMITED:["تغطية محدودة / تصنيف غير قطعي","limited"],
    PENDING:["غير موصول بعد — لا تُعرض بيانات مصطنعة","pending"]
  };
  const state = { query:"", group:"الكل" };
  let modal;

  function esc(v){return String(v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
  function launch(){
    if(document.getElementById("yrGlobalLayersLaunch")) return;
    const rail=document.getElementById("rail");
    if(!rail) return;
    const btn=document.createElement("button");
    btn.id="yrGlobalLayersLaunch";btn.type="button";btn.className="rail-btn yr-catalog-launch";
    btn.title="فهرس الطبقات العالمية";
    btn.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></svg><span class="lbl">الطبقات</span><span class="cnt">47</span>';
    btn.addEventListener("click",open);
    rail.appendChild(btn);
  }
  function ensureModal(){
    if(modal) return;
    modal=document.createElement("div");
    modal.id="yrGlobalLayersModal";modal.className="yr-catalog-backdrop";modal.hidden=true;
    modal.innerHTML='<section class="yr-catalog" role="dialog" aria-modal="true" aria-labelledby="yrCatalogTitle"><header><div><b id="yrCatalogTitle">فهرس الطبقات العالمية</b><small>47 طبقة · نطاق عالمي مع تركيز على اليمن والبحر الأحمر والخليج</small></div><button type="button" class="yr-catalog-close" aria-label="إغلاق">×</button></header><div class="yr-catalog-tools"><input type="search" id="yrCatalogSearch" placeholder="ابحث عن طبقة…" autocomplete="off"><select id="yrCatalogGroup" aria-label="تصنيف الطبقات"><option>الكل</option></select><span id="yrCatalogCount"></span></div><div class="yr-catalog-legend"><span class="live">متصل بالمصدر</span><span class="base">خرائط أساس</span><span class="limited">محدود</span><span class="pending">قيد الربط</span></div><div class="yr-catalog-list" id="yrCatalogList"></div><footer>الحالة تعكس الربط البرمجي الحالي، ولا تعني توافر تغطية مستمرة. الطبقات غير الموصولة لا تعرض مواقع أو بيانات افتراضية.</footer></section>';
    document.body.appendChild(modal);
    modal.querySelector(".yr-catalog-close").addEventListener("click",close);
    modal.addEventListener("click",e=>{if(e.target===modal)close();});
    modal.querySelector("#yrCatalogSearch").addEventListener("input",e=>{state.query=e.target.value;render();});
    modal.querySelector("#yrCatalogGroup").addEventListener("change",e=>{state.group=e.target.value;render();});
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!modal.hidden)close();});
    const groups=["الكل",...new Set(ITEMS.map(x=>x.group))];
    modal.querySelector("#yrCatalogGroup").innerHTML=groups.map(x=>'<option value="'+esc(x)+'">'+esc(x)+'</option>').join("");
  }
  function render(){
    if(!modal)return;
    const q=state.query.trim().toLocaleLowerCase("ar");
    const rows=ITEMS.filter(x=>(state.group==="الكل"||x.group===state.group)&&(!q||(x.name+" "+x.id+" "+x.group).toLocaleLowerCase("ar").includes(q)));
    modal.querySelector("#yrCatalogCount").textContent=rows.length+" / 47";
    modal.querySelector("#yrCatalogList").innerHTML=rows.map(x=>{
      const st=STATUS[x.status], canToggle=!!x.liveKey;
      return '<article class="yr-catalog-row"><div class="yr-catalog-main"><b>'+esc(x.name)+'</b><small>'+esc(x.group)+' · <span class="'+st[1]+'">'+esc(st[0])+'</span></small></div>'+(canToggle?'<button type="button" class="yr-catalog-action" data-layer="'+esc(x.liveKey)+'">'+(x.status==="BASE"?"تفعيل":"عرض / إخفاء")+'</button>':'<span class="yr-catalog-soon">قيد الإتاحة</span>')+'</article>';
    }).join("")||'<p class="yr-catalog-empty">لا توجد طبقات مطابقة.</p>';
    modal.querySelectorAll("[data-layer]").forEach(btn=>btn.addEventListener("click",()=>{
      const key=btn.dataset.layer;
      if(key==="basemap-light"||key==="basemap-sat"){if(typeof window.setBasemap==="function")window.setBasemap(key==="basemap-light"?"light":"sat");btn.classList.add("active");return;}
      const target=document.querySelector('#rail .rail-btn[data-layer="'+CSS.escape(key)+'"]');
      if(target)target.click();
      else { const row=document.querySelector('#layersList .lay[data-l="'+CSS.escape(key)+'"]'); if(row)row.click(); }
      btn.classList.toggle("active");
    }));
  }
  function open(){ensureModal();render();modal.hidden=false;document.body.classList.add("yr-catalog-open");const input=modal.querySelector("#yrCatalogSearch");input.focus();}
  function close(){if(modal){modal.hidden=true;document.body.classList.remove("yr-catalog-open");}}
  function init(){
    launch();
    const rail=document.getElementById("rail");
    if(rail)new MutationObserver(launch).observe(rail,{childList:true});
    ensureModal();
    window.YOSINGlobalLayers={items:ITEMS,open,close};
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init,{once:true});else init();
})();