/* YOSIN Ar Admin V5 — restored legacy operations tools.
   Additive extension: does not replace or modify existing V5 panels or controls. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
    return ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" })[c];
  }); };
  var api = async function (url, method, body) {
    var r = await fetch(url, {
      method: method || "GET", credentials: "same-origin", cache: "no-store",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body)
    });
    var raw = await r.text(), data = {};
    try { data = raw ? JSON.parse(raw) : {}; } catch (_) { data = { detail: raw }; }
    if (r.status === 401) { location.href = "/admin"; throw new Error("انتهت جلسة المدير."); }
    if (!r.ok) throw new Error(data.detail || data.message || ("HTTP " + r.status));
    return data;
  };
  var post = function (u, d) { return api(u, "POST", d || {}); };
  var put = function (u, d) { return api(u, "PUT", d || {}); };
  var del = function (u) { return api(u, "DELETE"); };
  var note = function (message) {
    var t = $("toast");
    if (t) { t.textContent = message; t.classList.add("on"); }
    else window.alert(message);
  };
  var dt = function (v) {
    if (!v) return "—";
    var d = new Date(v);
    return isNaN(d.getTime()) ? String(v) : d.toLocaleString("ar-YE", { hour12: false });
  };
  var val = function (id) { return $(id) ? $(id).value.trim() : ""; };
  var check = function (id) { return !!($(id) && $(id).checked); };
  var formData = function (form) {
    var out = {};
    new FormData(form).forEach(function (v, k) { out[k] = typeof v === "string" ? v.trim() : v; });
    return out;
  };
  var panelDefs = [
    ["editorial", "📰 مراجعة الأخبار وإدارة النشر", "فلترة الأخبار، إضافة وتعديل وحذف، ومراجعة قرارات النشر"],
    ["tickers", "📢 التحكم بالأشرطة والأسواق", "إعداد الأشرطة الثلاثة والتحديثات التلقائية للطاقة والتنبؤ"],
    ["sourceAdmin", "📚 دليل المصادر والحظر", "إضافة المصادر وإدارتها ورفع الحظر وإدارة مصادر المراقبة"],
    ["operations", "🧪 الاستيعاب ومختبر الجودة", "استيراد الأخبار، محاكاة RSS للقراءة فقط، وسجل العمليات"],
    ["alertsAdmin", "🚨 التنبيهات", "إنشاء التنبيهات ومتابعة إغلاقها"],
    ["assessmentsAdmin", "🧭 التقييمات والتحذيرات", "تسجيل التقديرات الموثقة ومراجعتها"],
    ["analysisAdmin", "🧠 مركز التحليل والمذكرات", "تنظيم المذكرات وإعداد موجز من السجلات المتاحة"],
    ["customEvents", "📍 الأحداث المخصصة", "إضافة وإدارة العلامات المخصصة محلياً دون المساس بقاعدة البيانات"]
  ];
  var main = document.querySelector("#app main"), nav = $("nav");
  if (!main || !nav) return;

  var sections = {
    editorial:
      '<div class="box"><h2>قائمة الأخبار والمراجعة التحريرية <span class="meta" id="rEdMeta">—</span></h2>' +
      '<div class="grid3"><div><label>بحث في العنوان والتفاصيل</label><input id="rEdSearch" placeholder="كلمة أو عبارة…"></div>' +
      '<div><label>حالة المراجعة</label><select id="rEdStatus"><option value="">كل الحالات</option><option value="review">بانتظار المراجعة</option><option value="approved">منشور تحريرياً</option><option value="hold">معلّق</option><option value="rejected">مستبعد</option></select></div>' +
      '<div><label>حالة الشريط</label><select id="rEdTicker"><option value="">كل الحالات</option><option value="hidden">مخفي</option><option value="preliminary">رصد أولي</option><option value="published">منشور</option></select></div></div>' +
      '<div class="grid2"><div><label>تصفية حسب المصدر</label><input id="rEdSource" placeholder="اسم الناشر أو النطاق"></div>' +
      '<div><label>النطاق الزمني</label><select id="rEdAge"><option value="">كل التواريخ</option><option value="60">آخر ساعة</option><option value="360">آخر 6 ساعات</option><option value="1440">آخر 24 ساعة</option></select></div></div>' +
      '<div class="row" style="margin:10px 0"><button class="btn sm" id="rEdSearchBtn" type="button">⌕ بحث وتطبيق الفلاتر</button><button class="btn sm" id="rEdReset" type="button">↺ إعادة ضبط الفلاتر</button><button class="btn sm" id="rEdRefresh">⟳ تحديث القائمة</button><button class="btn primary" id="rEdNew">＋ إضافة خبر يدوياً</button><span class="meta" id="rEdCount"></span></div>' +
      '<div class="scroll" id="rEdRows"></div><div id="rEdPager"></div></div>' +
      '<div class="box" id="rEdFormBox" hidden><h2 id="rEdFormTitle">إضافة خبر</h2><form id="rEdForm">' +
      '<input type="hidden" name="id"><div class="grid2"><div><label>عنوان الخبر</label><input name="title" required minlength="3" maxlength="500"></div>' +
      '<div><label>التصنيف</label><select name="category"><option>أخبار</option><option>سياسة</option><option>أمن</option><option>اقتصاد</option><option>إنساني</option><option>زلازل</option><option>عام</option><option>حدث مخصص</option></select></div>' +
      '<div><label>الدولة</label><input name="country"></div><div><label>الموقع النصي</label><input name="location"></div>' +
      '<div><label>خط العرض</label><input name="latitude" type="number" step="any"></div><div><label>خط الطول</label><input name="longitude" type="number" step="any"></div>' +
      '<div><label>اسم المصدر</label><input name="source_name"></div><div><label>رابط المصدر الأصلي</label><input name="source_url" type="url"></div>' +
      '<div><label>رابط الناشر (إن وجد)</label><input name="publisher_url" type="url"></div><div><label>تاريخ النشر</label><input name="published_at" type="datetime-local"></div>' +
      '<div><label>درجة الثقة</label><select name="confidence"><option>غير متحقق</option><option>منخفضة</option><option>متوسطة</option><option>مرتفعة</option></select></div>' +
      '<div><label>الحالة الوصفية</label><select name="status"><option>قيد المراجعة</option><option>مؤكد جزئياً</option><option>مؤكد من مصادر متعددة</option><option>مرفوض</option><option>مؤرشف</option></select></div></div>' +
      '<label>ملخص وتفاصيل الخبر</label><textarea name="summary" rows="4"></textarea>' +
      '<div class="row" style="margin-top:10px"><button class="btn primary" type="submit">حفظ الخبر</button><button class="btn" type="button" id="rEdCancel">إلغاء</button></div></form></div>',
    tickers:
      '<div class="box"><h2>التحكم في أشرطة الأخبار الثلاثة</h2><p class="meta">القيمة الأعلى للسرعة تعني حركة أبطأ. لا تتغير الأخبار نفسها عند تعديل هذه الإعدادات.</p>' +
      '<div class="grid2"><div><label><input type="checkbox" id="rTickBreaking"> تفعيل عاجل · تطورات فورية</label><label>سرعة العاجل (ثانية)</label><input id="rTickBreakingSpeed" type="number" min="60" max="300" step="5"></div>' +
      '<div><label><input type="checkbox" id="rTickField"> تفعيل رصد ميداني · الخريطة</label><label>سرعة الرصد الميداني (ثانية)</label><input id="rTickFieldSpeed" type="number" min="60" max="300" step="5"></div>' +
      '<div><label><input type="checkbox" id="rTickPolitical"> تفعيل متابعة سياسية واقتصادية</label><label>سرعة المتابعة (ثانية)</label><input id="rTickPoliticalSpeed" type="number" min="60" max="300" step="5"></div></div>' +
      '<button class="btn primary" id="rTickSave">حفظ إعدادات الأشرطة</button><span class="meta" id="rTickStatus"></span></div>' +
      '<div class="box"><h2>التحديث التلقائي لشريطي الطاقة والتنبؤ</h2><div class="grid2"><div><label><input type="checkbox" id="rAutoEnergy"> تفعيل تحديث الطاقة تلقائياً</label></div><div><label><input type="checkbox" id="rAutoPrediction"> تفعيل تحديث التنبؤ تلقائياً</label></div>' +
      '<div><label>الفاصل الزمني</label><select id="rAutoInterval"><option value="15">15 دقيقة</option><option value="30">30 دقيقة</option><option value="60">ساعة</option><option value="120">ساعتان</option><option value="240">4 ساعات</option></select></div><div><label>حالة الأداة</label><input id="rAutoStatus" readonly></div></div>' +
      '<div class="row"><button class="btn" id="rAutoSave">حفظ إعدادات التحديث</button><button class="btn" id="rAutoRun">تشغيل التحديث الآن</button></div><div class="scroll" id="rAutoResults"></div></div>' +
      '<div class="box"><h2>إضافة تحديث سوقي موثق</h2><form id="rMarketForm"><div class="grid2"><div><label>الشريط</label><select name="channel"><option value="energy">أسواق الطاقة</option><option value="prediction">أسواق التنبؤ</option></select></div><div><label>العنوان / الأصل / السوق</label><input name="headline" required maxlength="400"></div><div><label>القيمة أو الاحتمال</label><input name="value" maxlength="100"></div><div><label>التغير / ملاحظة</label><input name="change_text" maxlength="100"></div><div><label>اسم المصدر</label><input name="source_name" required></div><div><label>رابط المصدر</label><input name="source_url" type="url" required></div></div><label>وقت الرصد</label><input name="observed_at" type="datetime-local"><button class="btn primary" type="submit" style="margin-top:10px">نشر التحديث</button></form></div>' +
      '<div class="box"><h2>التحكم بأقسام الواجهة العامة</h2><p class="meta">إظهار أو إخفاء الصناديق المصنفة في الصفحة العامة. لا يحذف هذا الإعداد الأخبار أو بياناتها.</p>' +
      '<div class="grid3">' +
      '<label><input type="checkbox" id="rBox_yemen" checked> أخبار اليمن</label><label><input type="checkbox" id="rBox_redsea" checked> البحر الأحمر والملاحة</label>' +
      '<label><input type="checkbox" id="rBox_security" checked> الأمن والميدان</label><label><input type="checkbox" id="rBox_politics" checked> السياسة والدبلوماسية</label>' +
      '<label><input type="checkbox" id="rBox_economy" checked> الاقتصاد والطاقة</label><label><input type="checkbox" id="rBox_humanitarian" checked> الشأن الإنساني</label>' +
      '<label><input type="checkbox" id="rBox_alerts" checked> التنبيهات</label><label><input type="checkbox" id="rBox_assessments" checked> التقييمات</label>' +
      '<label><input type="checkbox" id="rBox_verification" checked> مركز التحقق</label></div>' +
      '<button class="btn primary" id="rBoxSave" type="button">حفظ عرض الأقسام العامة</button><span class="meta" id="rBoxStatus"></span></div>' +
      '<div class="box"><h2>التحديثات السوقية الحالية</h2><div class="scroll" id="rMarketRows"></div></div>',
    sourceAdmin:
      '<div class="box"><h2>دليل المصادر التحريري</h2><form id="rSourceForm"><div class="grid2"><div><label>اسم المصدر</label><input name="name" required></div><div><label>الرابط</label><input name="url" type="url"></div><div><label>النوع</label><select name="source_type"><option>إعلام</option><option>حكومي</option><option>منظمة دولية</option><option>بحثي</option><option>بيانات مفتوحة</option></select></div><div><label>الموثوقية</label><select name="reliability"><option>غير مصنف</option><option>مرتفع</option><option>متوسط</option><option>منخفض</option></select></div></div><label>ملاحظات</label><textarea name="notes"></textarea><button class="btn primary" type="submit">إضافة المصدر</button></form><div class="scroll" id="rSourceRows"></div></div>' +
      '<div class="box"><h2>مصادر الأخبار المحظورة</h2><p class="meta">رفع الحظر لا يحذف سجلات الأخبار أو يعدّلها.</p><div class="scroll" id="rBlockRows"></div></div>' +
      '<div class="box"><h2>مصادر المراقبة (كاميرات / بث / معاينات / بيانات)</h2><form id="rMonitorForm"><div class="grid2"><div><label>اسم المصدر</label><input name="name" required></div><div><label>النوع</label><select name="kind"><option value="news">أخبار</option><option value="camera">كاميرا</option><option value="stream">بث مباشر</option><option value="preview">معاينة</option><option value="data">بيانات</option></select></div><div><label>الرابط</label><input name="url" type="url" required></div><div><label>الوصف</label><input name="description"></div></div><button class="btn primary" type="submit">إضافة مصدر مراقبة</button></form><div class="scroll" id="rMonitorRows"></div></div>',
    operations:
      '<div class="box"><h2>تشغيل خطوط الاستيعاب</h2><div class="row"><button class="btn primary" id="rIngestRss">استيراد RSS</button><button class="btn" id="rIngestGdelt">استيراد GDELT</button><button class="btn" id="rIngestUsgs">استيراد زلازل USGS</button><button class="btn" id="rIngestStatus">تحديث حالة الخطوط</button></div><div id="rIngestResult" class="empty">لم تُشغّل عملية من هذه اللوحة بعد.</div><div class="scroll" id="rPipelineRows"></div></div>' +
      '<div class="box"><h2>مختبر جودة RSS — محاكاة قراءة فقط</h2><p class="meta">المحاكاة لا تحفظ أحداثاً أو مصادر أو بصمات في قاعدة البيانات.</p><div class="grid2"><div><label>خلاصة RSS</label><select id="rRssFeed"><option value="https://news.google.com/rss/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86&hl=ar&gl=YE&ceid=YE:ar">Google News — اليمن بالعربية</option><option value="https://news.google.com/rss/search?q=Yemen+OR+Red+Sea&hl=en-US&gl=US&ceid=US:en">Google News — اليمن والبحر الأحمر بالإنجليزية</option><option value="https://news.google.com/rss/search?q=%D8%A7%D9%84%D8%B4%D8%B1%D9%82+%D8%A7%D9%84%D8%A3%D9%88%D8%B3%D8%B7&hl=ar&gl=EG&ceid=EG:ar">Google News — الشرق الأوسط</option><option value="https://feeds.bbci.co.uk/news/world/rss.xml">BBC World</option><option value="https://www.aljazeera.com/xml/rss/all.xml">Al Jazeera English</option><option value="https://rss.dw.com/xml/rss-en-all">Deutsche Welle</option><option value="https://www.theguardian.com/world/rss">The Guardian</option></select></div><div class="row" style="align-items:end"><button class="btn primary" id="rRssRun" type="button">تشغيل المحاكاة</button></div></div><div id="rRssResult" class="empty">لم يتم تشغيل المحاكاة بعد.</div></div>' +
      '<div class="box"><h2>سجل نشاط الإدارة</h2><button class="btn sm" id="rAuditRefresh">تحديث السجل</button><div class="scroll" id="rAuditRows"></div></div>',
    alertsAdmin:
      '<div class="box"><h2>إنشاء تنبيه</h2><form id="rAlertForm"><label>العنوان</label><input name="title" required><label>التفاصيل</label><textarea name="details"></textarea><label>الأهمية</label><select name="severity"><option>منخفضة</option><option selected>متوسطة</option><option>مرتفعة</option></select><button class="btn primary" type="submit">إنشاء التنبيه</button></form></div><div class="box"><h2>سجل التنبيهات</h2><div class="scroll" id="rAlertRows"></div></div>',
    assessmentsAdmin:
      '<div class="box"><h2>تسجيل تقييم موثق</h2><form id="rAssessmentForm"><div class="grid2"><div><label>المنطقة</label><input name="region" required></div><div><label>عنوان التقييم</label><input name="title" required></div><div><label>مستوى الأهمية</label><select name="level"><option>منخفضة</option><option selected>متوسطة</option><option>مرتفعة</option><option>حرجة</option></select></div><div><label>حالة التقييم</label><select name="status"><option>أولي</option><option>قيد التحقق</option><option>مدعوم بالأدلة</option><option>متنازع عليه</option><option>منتهي</option></select></div><div><label>درجة الثقة</label><select name="confidence"><option>منخفضة</option><option selected>متوسطة</option><option>مرتفعة</option></select></div><div><label>تاريخ التقييم</label><input name="assessed_at" type="datetime-local"></div><div><label>انتهاء الصلاحية</label><input name="expires_at" type="datetime-local"></div></div><label>الأدلة والأساس التحليلي</label><textarea name="evidence" required rows="4"></textarea><label>روابط المصادر — رابط في كل سطر</label><textarea name="source_urls" required rows="3"></textarea><button class="btn primary" type="submit">حفظ التقييم</button></form></div><div class="box"><h2>سجل التقييمات</h2><div class="scroll" id="rAssessmentRows"></div></div>',
    analysisAdmin:
      '<div class="box"><h2>مذكرة التحليل</h2><p class="meta">تُحفظ المذكرة في هذا المتصفح فقط.</p><textarea id="rMemo" rows="12" placeholder="الوقائع المؤكدة، الادعاءات غير المحسومة، الفرضيات البديلة، فجوات المعلومات، الاستنتاج ومستوى الثقة…"></textarea><div class="row"><button class="btn primary" id="rMemoSave">حفظ المذكرة</button><button class="btn" id="rMemoCopy">نسخ المذكرة</button><button class="btn" id="rBriefBuild">إعداد موجز من بيانات المنصة</button></div><div id="rBriefResult" class="box" style="white-space:pre-wrap"></div></div>',
    customEvents:
      '<div class="box"><h2>إضافة حدث مخصص إلى الخريطة</h2><p class="meta">يحفظ الحدث في قاعدة بيانات المنصة، مع التحقق من الإحداثيات قبل إضافته إلى الخريطة.</p><form id="rCustomForm"><div class="grid2"><div><label>الطبقة</label><select name="layerId" id="rCustomLayer"></select></div><div><label>الاسم العربي</label><input name="name" required maxlength="180"></div><div><label>الاسم الإنجليزي</label><input name="nameEn" maxlength="180"></div><div><label>خط العرض</label><input name="lat" type="number" min="-90" max="90" step="any" required></div><div><label>خط الطول</label><input name="lon" type="number" min="-180" max="180" step="any" required></div><div><label>الخطورة</label><select name="sev"><option value="critical">حرج</option><option value="high">مرتفع</option><option value="medium" selected>متوسط</option><option value="low">منخفض</option></select></div><div><label>رابط المصدر</label><input name="source" type="url" maxlength="1000" placeholder="https://"></div></div><label>التفاصيل</label><textarea name="detail" rows="3"></textarea><button class="btn primary" type="submit">إضافة الحدث</button></form></div><div class="box"><h2>الأحداث المخصصة الحالية</h2><div class="scroll" id="rCustomRows"></div></div>'
  };

  panelDefs.forEach(function (p) {
    var b = document.createElement("button");
    b.setAttribute("data-panel", p[0]); b.textContent = p[1];
    nav.appendChild(b);
    var s = document.createElement("section");
    s.className = "panel"; s.id = "panel-" + p[0]; s.innerHTML = sections[p[0]];
    main.appendChild(s);
  });

  var workflowRows = [], tickerRows = [], workflowPage = 1, workflowPageSize = 50, workflowTotal = 0;
  function selectedChannels() {
    var out = [];
    ["breaking", "field", "political_economic"].forEach(function (x) {
      if ($("rCh_" + x) && $("rCh_" + x).checked) out.push(x);
    });
    return out.length ? out : ["breaking"];
  }
  function addWorkflowChannelControls() {
    var host = $("rEdRows");
    if (!host || $("rChannelBox")) return;
    var d = document.createElement("div");
    d.id = "rChannelBox"; d.className = "row"; d.style.margin = "8px 0";
    d.innerHTML = '<span class="meta">قنوات القرار:</span><label><input type="checkbox" id="rCh_breaking" checked> عاجل</label><label><input type="checkbox" id="rCh_field"> ميداني (يتطلب إحداثيات)</label><label><input type="checkbox" id="rCh_political_economic"> سياسي/اقتصادي</label>';
    host.parentNode.insertBefore(d, host);
  }
  function renderWorkflow() {
    addWorkflowChannelControls();
    var pages = Math.max(1, Math.ceil(workflowTotal / workflowPageSize));
    $("rEdMeta").textContent = workflowTotal + " خبر · صفحة " + workflowPage + " / " + pages;
    $("rEdCount").textContent = "المعروض في الصفحة: " + workflowRows.length + " من إجمالي " + workflowTotal;
    $("rEdRows").innerHTML = workflowRows.map(function (x) {
      var status = x.workflow_status || "review", ticker = x.ticker_status || "hidden";
      var channels = Array.isArray(x.ticker_channels) ? x.ticker_channels.join("، ") : "";
      var coords = (x.latitude !== null && x.latitude !== undefined && x.latitude !== "" && x.longitude !== null && x.longitude !== undefined && x.longitude !== "") ? esc(x.latitude) + "، " + esc(x.longitude) : "بلا إحداثيات";
      return '<article class="workflow-card"><div class="workflow-head"><b class="workflow-title">' + esc(x.title) +
        '</b><span class="tag">' + esc(status) + ' · ' + esc(ticker) + '</span></div><p class="workflow-summary">' + esc(x.summary || "") +
        '</p><div class="workflow-meta"><span>المصدر: ' + esc(x.source_name || "غير معروف") + '</span><span>النشر: ' + esc(dt(x.published_at)) +
        '</span><span>الموقع: ' + esc(x.location || x.country || "غير محدد") + '</span><span>الإحداثيات: ' + coords +
        '</span><span>الأشرطة: ' + esc(channels || "—") + '</span></div><div class="workflow-actions">' +
        '<button class="btn sm" data-redit="' + x.id + '">تعديل</button><button class="btn sm" data-rdecision="approve" data-id="' + x.id + '">نشر نهائي</button>' +
        '<button class="btn sm" data-rdecision="preliminary" data-id="' + x.id + '">رصد أولي</button><button class="btn sm" data-rdecision="hold" data-id="' + x.id + '">تعليق</button>' +
        '<button class="btn sm danger" data-rdecision="reject" data-id="' + x.id + '">استبعاد</button><button class="btn sm" data-rdate="' + x.id + '">فحص تاريخ الناشر</button>' +
        '<button class="btn sm" data-rblock="' + x.id + '">حظر المصدر</button><button class="btn sm danger" data-rdelete="' + x.id + '">حذف الخبر</button></div></article>';
    }).join("") || '<div class="empty">لا توجد أخبار تطابق الفلاتر الحالية.</div>';
    $("rEdPager").innerHTML = '<div class="meta">إجمالي النتائج المطابقة: ' + workflowTotal + '</div><div class="pager-actions">' +
      '<button class="btn sm" id="rEdPrev" type="button" ' + (workflowPage <= 1 ? "disabled" : "") + '>→ السابقة</button>' +
      '<span class="meta">صفحة ' + workflowPage + ' من ' + pages + '</span>' +
      '<button class="btn sm" id="rEdNext" type="button" ' + (workflowPage >= pages ? "disabled" : "") + '>التالية ←</button></div>';
    $("rEdPrev").onclick = function () { if (workflowPage > 1) { workflowPage--; loadWorkflow(); } };
    $("rEdNext").onclick = function () { if (workflowPage < pages) { workflowPage++; loadWorkflow(); } };
  }
  async function loadWorkflow() {
    try {
      var params = new URLSearchParams({page:String(workflowPage),page_size:String(workflowPageSize),q:val("rEdSearch"),status:val("rEdStatus"),ticker:val("rEdTicker"),source:val("rEdSource"),age_minutes:val("rEdAge") || "0"});
      $("rEdRows").innerHTML = '<div class="empty">جارٍ تحميل الأخبار المطابقة…</div>';
      var data = await api("/api/admin/workflow?" + params.toString());
      workflowRows = Array.isArray(data.items) ? data.items : [];
      workflowTotal = Number(data.total || 0);
      if (workflowPage > Math.max(1, Math.ceil(workflowTotal / workflowPageSize))) {
        workflowPage = Math.max(1, Math.ceil(workflowTotal / workflowPageSize));
        return loadWorkflow();
      }
      renderWorkflow();
    } catch (e) { $("rEdRows").textContent = e.message; $("rEdPager").textContent = ""; }
  }
  function resetNewsForm() {
    $("rEdForm").reset(); $("rEdForm").elements.id.value = "";
    $("rEdFormTitle").textContent = "إضافة خبر يدوياً";
    $("rEdFormBox").hidden = true;
  }
  function editNews(id) {
    var x = workflowRows.find(function (z) { return String(z.id) === String(id); });
    if (!x) return;
    var f = $("rEdForm"), keys = ["title","summary","category","country","location","latitude","longitude","source_name","source_url","publisher_url","published_at","confidence","status","risk_level"];
    keys.forEach(function (k) { if (f.elements[k]) f.elements[k].value = x[k] || ""; });
    if (x.published_at) {
      var d = new Date(x.published_at);
      if (!isNaN(d.getTime())) f.elements.published_at.value = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0,16);
    }
    f.elements.id.value = x.id;
    $("rEdFormTitle").textContent = "تعديل الخبر #" + x.id;
    $("rEdFormBox").hidden = false;
    $("rEdFormBox").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  $("rEdNew").onclick = function () { resetNewsForm(); $("rEdFormBox").hidden = false; $("rEdFormBox").scrollIntoView({ behavior: "smooth" }); };
  $("rEdCancel").onclick = resetNewsForm;
  $("rEdForm").onsubmit = async function (e) {
    e.preventDefault();
    var d = formData(e.currentTarget), id = d.id; delete d.id;
    if (d.published_at) d.published_at = new Date(d.published_at).toISOString();
    try {
      if (id) await put("/api/events/" + id, d);
      else {
        d.workflow_status = "review"; d.ticker_status = "hidden"; d.ticker_channels = "[]";
        d.ingested_at = new Date().toISOString();
        await post("/api/events", d);
      }
      resetNewsForm(); await loadWorkflow(); note("تم حفظ الخبر بنجاح.");
    } catch (err) { note("تعذر حفظ الخبر: " + err.message); }
  };
  $("rEdRows").addEventListener("click", async function (e) {
    var b = e.target.closest("button"); if (!b) return;
    var id = b.getAttribute("data-id") || b.getAttribute("data-redit") || b.getAttribute("data-rdate") || b.getAttribute("data-rblock") || b.getAttribute("data-rdelete");
    if (b.hasAttribute("data-redit")) { editNews(id); return; }
    if (b.hasAttribute("data-rdecision")) {
      var decision = b.getAttribute("data-rdecision"), channels = selectedChannels();
      if ((decision === "approve" || decision === "preliminary") && channels.indexOf("field") >= 0) {
        var item = workflowRows.find(function (x) { return String(x.id) === String(id); });
        var lat = Number(item && item.latitude), lon = Number(item && item.longitude);
        if (!item || !Number.isFinite(lat) || !Number.isFinite(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
          note("لا يمكن اختيار شريط الرصد الميداني دون إحداثيات صحيحة."); return;
        }
      }
      var msg = prompt("ملاحظات المراجع (اختياري):", "") || "";
      try { await post("/api/admin/events/" + id + "/review", { decision: decision, channels: channels, notes: msg }); await loadWorkflow(); note("تم تسجيل القرار التحريري."); }
      catch (err) { note("تعذر تنفيذ القرار: " + err.message); }
      return;
    }
    if (b.hasAttribute("data-rdate")) {
      try { var dateResult = await post("/api/admin/events/" + id + "/check-publisher-date", {}); note(dateResult.message || "اكتمل فحص تاريخ الناشر."); }
      catch (err) { note("تعذر فحص التاريخ: " + err.message); }
      return;
    }
    if (b.hasAttribute("data-rblock")) {
      var reason = prompt("سبب حظر المصدر:", "حظر تحريري بقرار المدير"); if (reason === null) return;
      if (!confirm("سيُضاف المصدر إلى قائمة الحظر. لن تُحذف الأخبار الحالية بهذا الإجراء.")) return;
      try { await post("/api/admin/source-blocks/from-event/" + id, { reason: reason, remove_existing: false }); await loadWorkflow(); note("تم حظر المصدر دون حذف الأخبار الحالية."); }
      catch (err) { note("تعذر حظر المصدر: " + err.message); }
      return;
    }
    if (b.hasAttribute("data-rdelete")) {
      if (!confirm("حذف الخبر نهائياً من قاعدة البيانات؟")) return;
      try { await del("/api/events/" + id); await loadWorkflow(); note("تم حذف الخبر."); }
      catch (err) { note("تعذر حذف الخبر: " + err.message); }
    }
  });
  ["rEdStatus","rEdTicker","rEdAge"].forEach(function (id) { $(id).addEventListener("change", function () { workflowPage = 1; loadWorkflow(); }); });
  $("rEdSearchBtn").onclick = function () { workflowPage = 1; loadWorkflow(); };
  ["rEdSearch","rEdSource"].forEach(function (id) { $(id).addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); workflowPage = 1; loadWorkflow(); } }); });
  $("rEdReset").onclick = function () { ["rEdSearch","rEdStatus","rEdTicker","rEdSource","rEdAge"].forEach(function (id) { $(id).value = ""; }); workflowPage = 1; loadWorkflow(); };
  $("rEdRefresh").onclick = loadWorkflow;

  async function loadTickers() {
    try {
      var values = await Promise.all([api("/api/admin/ticker/settings"), api("/api/admin/ticker/auto"), api("/api/admin/ticker")]);
      var settings = values[0], auto = values[1]; tickerRows = values[2] || [];
      [["breaking","Breaking"],["field","Field"],["political_economic","Political"]].forEach(function (x) {
        var v = settings[x[0]] || {};
        $("rTick" + x[1]).checked = v.enabled !== false;
        $("rTick" + x[1] + "Speed").value = v.speed_seconds || 150;
      });
      ["yemen","redsea","security","politics","economy","humanitarian","alerts","assessments","verification"].forEach(function(k){
        var v=settings["box_"+k]||{}; $("rBox_"+k).checked=v.enabled!==false;
      });
      var energy = auto.energy || {}, prediction = auto.prediction || {};
      $("rAutoEnergy").checked = !!energy.enabled; $("rAutoPrediction").checked = !!prediction.enabled;
      $("rAutoInterval").value = String(energy.interval_minutes || prediction.interval_minutes || 60);
      $("rAutoStatus").value = [energy.enabled ? "الطاقة مفعّلة" : "الطاقة متوقفة", prediction.enabled ? "التنبؤ مفعّل" : "التنبؤ متوقف"].join(" · ");
      $("rAutoResults").innerHTML = [["الطاقة",energy],["التنبؤ",prediction]].map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + x[0] + '</b><p>آخر نجاح: ' + esc(dt(x[1].last_success_at)) + ' · آخر محاولة: ' + esc(dt(x[1].last_attempt_at)) +
          '</p><small>' + (x[1].enabled ? "التحديث التلقائي مفعّل" : "التحديث التلقائي متوقف") + ' · عناصر آخر تحديث: ' + (x[1].last_items_count || 0) + (x[1].last_error ? ' · ' + esc(x[1].last_error) : "") + '</small></div>';
      }).join("");
      $("rMarketRows").innerHTML = tickerRows.map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.headline) + '</b><p>' + esc(x.channel) + ' · ' + esc(x.value) + ' · ' + esc(x.change_text) +
          '</p><small>' + esc(x.source_name) + ' · ' + esc(dt(x.observed_at)) + '</small> <button class="btn sm danger" data-tickerdel="' + x.id + '">حذف</button></div>';
      }).join("") || '<div class="empty">لا توجد تحديثات سوقية مسجلة.</div>';
    } catch (e) { $("rMarketRows").textContent = e.message; }
  }
  $("rTickSave").onclick = async function () {
    var d = {};
    try {
      [["breaking","Breaking"],["field","Field"],["political_economic","Political"]].forEach(function (x) {
        var speed = Number($("rTick" + x[1] + "Speed").value);
        if (!Number.isInteger(speed) || speed < 60 || speed > 300) throw new Error("سرعة الشريط يجب أن تكون بين 60 و300 ثانية.");
        d[x[0]] = { enabled: $("rTick" + x[1]).checked, speed_seconds: speed };
      });
      ["yemen","redsea","security","politics","economy","humanitarian","alerts","assessments","verification"].forEach(function(k){
        d["box_"+k]={enabled:check("rBox_"+k),speed_seconds:150};
      });
      await put("/api/admin/ticker/settings", d); $("rTickStatus").textContent = "تم حفظ الإعدادات."; note("تم حفظ إعدادات الأشرطة والأقسام العامة.");
    } catch (e) { note("تعذر حفظ الإعدادات: " + e.message); }
  };
  $("rBoxSave").onclick = async function(){
    var d={};
    ["yemen","redsea","security","politics","economy","humanitarian","alerts","assessments","verification"].forEach(function(k){
      d["box_"+k]={enabled:check("rBox_"+k),speed_seconds:150};
    });
    try{await put("/api/admin/ticker/settings",d);$("rBoxStatus").textContent="تم حفظ إعدادات العرض.";note("تم تحديث ظهور أقسام الواجهة العامة.");}
    catch(e){note("تعذر حفظ إعدادات الأقسام: "+e.message);}
  };
  $("rAutoSave").onclick = async function () {
    var interval = Number(val("rAutoInterval"));
    try {
      await put("/api/admin/ticker/auto", { channels: { energy: { enabled: check("rAutoEnergy"), interval_minutes: interval }, prediction: { enabled: check("rAutoPrediction"), interval_minutes: interval } } });
      await loadTickers(); note("تم حفظ إعدادات التحديث التلقائي.");
    } catch (e) { note("تعذر حفظ الإعدادات: " + e.message); }
  };
  $("rAutoRun").onclick = async function () {
    $("rAutoRun").disabled = true;
    try { var d = await post("/api/admin/ticker/auto/run", { channel: "all" }); await loadTickers(); note((d.results || []).map(function (x) { return (x.channel === "energy" ? "الطاقة" : "التنبؤ") + ": " + (x.ok ? "تم تحديث " + x.items : "تعذّر — " + x.error); }).join(" | ")); }
    catch (e) { note("تعذر تشغيل التحديث: " + e.message); }
    finally { $("rAutoRun").disabled = false; }
  };
  $("rMarketForm").onsubmit = async function (e) {
    e.preventDefault(); var d = formData(e.currentTarget);
    if (d.observed_at) d.observed_at = new Date(d.observed_at).toISOString();
    try { await post("/api/admin/ticker", d); e.currentTarget.reset(); await loadTickers(); note("تم نشر التحديث السوقي."); }
    catch (x) { note("تعذر نشر التحديث: " + x.message); }
  };
  $("rMarketRows").addEventListener("click", async function (e) {
    var b = e.target.closest("[data-tickerdel]"); if (!b) return;
    if (!confirm("حذف تحديث السوق؟")) return;
    try { await del("/api/admin/ticker/" + b.getAttribute("data-tickerdel")); await loadTickers(); note("تم حذف التحديث."); }
    catch (x) { note(x.message); }
  });

  async function loadSources() {
    try {
      var data = await Promise.all([api("/api/sources"), api("/api/admin/source-blocks"), api("/api/admin/monitor-sources")]);
      $("rSourceRows").innerHTML = (data[0] || []).map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.name) + '</b><p>' + esc(x.url) + '</p><small>' + esc(x.source_type) + ' · ' + esc(x.reliability) + '</small> <button class="btn sm danger" data-srcdel="' + x.id + '">حذف</button></div>';
      }).join("") || '<div class="empty">لا توجد مصادر مضافة.</div>';
      $("rBlockRows").innerHTML = (data[1] || []).map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.domain || x.source_name) + '</b><p>' + esc(x.reason) + '</p><button class="btn sm" data-unblock="' + x.id + '">رفع الحظر</button></div>';
      }).join("") || '<div class="empty">لا توجد مصادر محظورة.</div>';
      $("rMonitorRows").innerHTML = (data[2] || []).map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.name) + '</b><p>' + esc(x.kind) + ' · ' + esc(x.url) + '</p><small>' + (x.active ? "مفعّل" : "معطّل") + '</small> <button class="btn sm" data-monitor-toggle="' + x.id + '" data-active="' + (!x.active) + '">' + (x.active ? "تعطيل" : "تفعيل") + '</button><button class="btn sm danger" data-monitor-del="' + x.id + '">حذف</button></div>';
      }).join("") || '<div class="empty">لا توجد مصادر مراقبة مضافة.</div>';
    } catch (e) { $("rSourceRows").textContent = e.message; }
  }
  $("rSourceForm").onsubmit = async function (e) {
    e.preventDefault(); try { await post("/api/sources", formData(e.currentTarget)); e.currentTarget.reset(); await loadSources(); note("تمت إضافة المصدر."); }
    catch (x) { note("تعذر إضافة المصدر: " + x.message); }
  };
  $("rMonitorForm").onsubmit = async function (e) {
    e.preventDefault(); try { await post("/api/admin/monitor-sources", formData(e.currentTarget)); e.currentTarget.reset(); await loadSources(); note("تمت إضافة مصدر المراقبة."); }
    catch (x) { note("تعذر إضافة المصدر: " + x.message); }
  };
  $("rSourceRows").addEventListener("click", async function (e) {
    var b = e.target.closest("[data-srcdel]"); if (!b) return;
    if (!confirm("حذف المصدر من دليل الإدارة؟")) return;
    try { await del("/api/sources/" + b.getAttribute("data-srcdel")); await loadSources(); note("تم حذف المصدر."); } catch (x) { note(x.message); }
  });
  $("rBlockRows").addEventListener("click", async function (e) {
    var b = e.target.closest("[data-unblock]"); if (!b) return;
    if (!confirm("رفع الحظر عن هذا المصدر؟")) return;
    try { await del("/api/admin/source-blocks/" + b.getAttribute("data-unblock")); await loadSources(); note("تم رفع الحظر."); } catch (x) { note(x.message); }
  });
  $("rMonitorRows").addEventListener("click", async function (e) {
    var t = e.target.closest("[data-monitor-toggle]"), d = e.target.closest("[data-monitor-del]");
    try {
      if (t) { await api("/api/admin/monitor-sources/" + t.getAttribute("data-monitor-toggle"), "PATCH", { active: t.getAttribute("data-active") === "true" }); await loadSources(); }
      if (d) { if (!confirm("حذف مصدر المراقبة؟")) return; await del("/api/admin/monitor-sources/" + d.getAttribute("data-monitor-del")); await loadSources(); }
    } catch (x) { note(x.message); }
  });

  function opsStat(label, value) {
    return '<div class="ops-stat"><b>' + esc(value == null ? "—" : value) + '</b><span>' + esc(label) + '</span></div>';
  }
  function opsRaw(value) {
    if (value == null || value === "") return "";
    var raw = typeof value === "string" ? value : JSON.stringify(value, null, 2);
    return '<details class="ops-raw"><summary>عرض التفاصيل الفنية</summary><pre>' + esc(raw) + '</pre></details>';
  }
  function renderIngestResult(data, label) {
    var metrics = [
      ["أُضيف", data.added], ["تم فحصه", data.scanned], ["مكرر", data.duplicates_skipped != null ? data.duplicates_skipped : data.duplicates],
      ["خارج النطاق الزمني", data.outside_time_window], ["خارج النطاق الجغرافي", data.region_filtered], ["محظور", data.blocked]
    ].filter(function (x) { return x[1] != null && (typeof x[1] !== "object"); });
    var summary = data.summary || label || "اكتملت العملية";
    $("rIngestResult").innerHTML = '<div class="ops-result"><div class="ops-result-summary"><b>' + esc(summary) + '</b></div>' +
      (metrics.length ? '<div class="ops-count-grid">' + metrics.map(function (x) { return '<div class="ops-count"><b>' + esc(x[1]) + '</b><span>' + esc(x[0]) + '</span></div>'; }).join("") + '</div>' : '') +
      opsRaw(data) + '</div>';
  }
  async function loadOps() {
    try {
      var data = await Promise.all([api("/api/ingest/status"), api("/api/admin/operations"), api("/api/audit")]);
      var storage = data[0].storage || {}, queue = data[1] || {};
      $("rPipelineRows").innerHTML =
        '<div class="ops-stats">' +
          opsStat("إجمالي الأحداث", storage.events_total || 0) +
          opsStat("أحداث ذات إحداثيات", storage.geolocated_events || 0) +
          opsStat("بانتظار المراجعة", queue.queue_pending || 0) +
          opsStat("أولي على الأشرطة", queue.ticker_preliminary || 0) +
          opsStat("منشور", queue.ticker_published || 0) +
          opsStat("مستبعد", queue.rejected || 0) +
        '</div><div class="ops-source-grid">' +
        Object.keys(data[0].sources || {}).map(function (k) {
          var x = data[0].sources[k] || {}, status = String(x.status || "غير معروف");
          var cls = /ok|success|connected/i.test(status) ? "live" : (/fail|error/i.test(status) ? "err" : "ref");
          return '<article class="ops-source-card"><div class="ops-card-head"><span class="ops-card-title">' + esc(k) + '</span><span class="tag ' + cls + '">' + esc(status) + '</span></div>' +
            '<div class="ops-meta">آخر محاولة: ' + esc(dt(x.last_attempt_at)) + '</div>' +
            (x.details ? '<p class="ops-detail">' + esc(x.details) + '</p>' : '') + '</article>';
        }).join("") + '</div>';
      renderAudit(data[2]);
    } catch (e) {
      $("rPipelineRows").innerHTML = '<div class="empty">تعذر تحديث حالة الخطوط: ' + esc(e.message) + '</div>';
    }
  }
  function renderAudit(rows) {
    $("rAuditRows").innerHTML = '<div class="ops-audit-list">' + (rows || []).map(function (x) {
      return '<article class="ops-audit-card"><div class="ops-card-head"><span class="ops-card-title">' + esc(x.action || "عملية إدارية") +
        '</span><span class="ops-meta">' + esc(dt(x.created_at)) + '</span></div><div class="ops-audit-detail">' + esc(x.details || "لا توجد تفاصيل إضافية") +
        '</div></article>';
    }).join("") + '</div>' || '<div class="empty">لا توجد عمليات مسجلة.</div>';
    if (!rows || !rows.length) $("rAuditRows").innerHTML = '<div class="empty">لا توجد عمليات مسجلة.</div>';
  }
  $("rAuditRefresh").onclick = loadOps;
  $("rIngestStatus").onclick = loadOps;
  [["rIngestRss","/api/ingest/rss","استيراد RSS"],["rIngestGdelt","/api/ingest/gdelt","استيراد GDELT"],["rIngestUsgs","/api/ingest/usgs","استيراد USGS"]].forEach(function (x) {
    $(x[0]).onclick = async function () {
      if (!confirm("تشغيل " + x[2] + "؟ قد يضيف أحداثاً جديدة إلى قاعدة البيانات.")) return;
      $(x[0]).disabled = true; $("rIngestResult").textContent = "جارٍ التشغيل…";
      try { var d = await post(x[1], {}); renderIngestResult(d, x[2]); await loadOps(); await loadWorkflow(); }
      catch (e) { $("rIngestResult").innerHTML = '<div class="ops-result">تعذّر التنفيذ: ' + esc(e.message) + '</div>'; }
      finally { $(x[0]).disabled = false; }
    };
  });
  $("rRssRun").onclick = async function () {
    $("rRssResult").textContent = "جارٍ فحص الخلاصة بوضع القراءة فقط…";
    try {
      var d = await api("/api/qa/rss?feed_url=" + encodeURIComponent(val("rRssFeed")), "POST", {});
      var counts = d.counts || {};
      $("rRssResult").innerHTML = '<div class="ops-result"><b>محاكاة قراءة فقط — لم يتم الحفظ</b><p class="ops-meta">' + esc(d.source || "") + ' · ' + (d.parsed_count || 0) + ' مادة</p>' +
        '<div class="ops-count-grid">' + Object.keys(counts).map(function (k) { return '<div class="ops-count"><b>' + esc(counts[k]) + '</b><span>' + esc(k) + '</span></div>'; }).join("") + '</div></div>' +
        '<div class="ops-items-list">' + (d.items || []).slice(0, 25).map(function (x) { return '<article class="ops-item-card"><div class="ops-card-head"><span class="tag">' + esc(x.decision) + '</span></div><div class="ops-detail">' + esc(x.title) + '</div></article>'; }).join("") + '</div>';
    } catch (e) { $("rRssResult").textContent = "تعذّر تشغيل المحاكاة: " + e.message; }
  };

  async function loadAlerts() {
    try {
      var rows = await api("/api/alerts");
      $("rAlertRows").innerHTML = rows.map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.title) + '</b><p>' + esc(x.details) + '</p><small>' + esc(x.severity) + ' · ' + esc(dt(x.created_at)) + '</small>' +
          (x.acknowledged ? '<span class="tag ok">مغلق</span>' : '<button class="btn sm" data-alertack="' + x.id + '">إغلاق التنبيه</button>') + '</div>';
      }).join("") || '<div class="empty">لا توجد تنبيهات.</div>';
    } catch (e) { $("rAlertRows").textContent = e.message; }
  }
  $("rAlertForm").onsubmit = async function (e) {
    e.preventDefault(); try { await post("/api/alerts", formData(e.currentTarget)); e.currentTarget.reset(); await loadAlerts(); note("تم إنشاء التنبيه."); }
    catch (x) { note(x.message); }
  };
  $("rAlertRows").addEventListener("click", async function (e) {
    var b = e.target.closest("[data-alertack]"); if (!b) return;
    try { await post("/api/alerts/" + b.getAttribute("data-alertack") + "/ack", {}); await loadAlerts(); note("تم إغلاق التنبيه."); } catch (x) { note(x.message); }
  });

  async function loadAssessments() {
    try {
      var rows = await api("/api/assessments");
      $("rAssessmentRows").innerHTML = rows.map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.title) + '</b><p>' + esc(x.region) + ' · ' + esc(x.level) + ' · ' + esc(x.status) + ' · ثقة ' + esc(x.confidence) + '</p><p>' +
          esc(x.evidence) + '</p><small>' + esc(dt(x.assessed_at)) + ' · ' + ((x.source_urls || []).length) + ' مصدر' + (x.expired ? ' · منتهي الصلاحية' : '') + '</small></div>';
      }).join("") || '<div class="empty">لا توجد تقييمات.</div>';
    } catch (e) { $("rAssessmentRows").textContent = e.message; }
  }
  $("rAssessmentForm").onsubmit = async function (e) {
    e.preventDefault(); var d = formData(e.currentTarget);
    d.source_urls = d.source_urls.split(/\r?\n/).filter(Boolean);
    ["assessed_at","expires_at"].forEach(function (k) { if (d[k]) d[k] = new Date(d[k]).toISOString(); });
    try { await post("/api/assessments", d); e.currentTarget.reset(); await loadAssessments(); note("تم حفظ التقييم الموثق."); }
    catch (x) { note(x.message); }
  };

  $("rMemo").value = localStorage.getItem("yosin_admin_analysis_memo_v1") || "";
  $("rMemoSave").onclick = function () { localStorage.setItem("yosin_admin_analysis_memo_v1", $("rMemo").value); note("تم حفظ المذكرة في هذا المتصفح."); };
  $("rMemoCopy").onclick = function () { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText($("rMemo").value).then(function () { note("تم نسخ المذكرة."); }); };
  $("rBriefBuild").onclick = async function () {
    $("rBriefResult").textContent = "جارٍ إعداد موجز من السجلات المتاحة…";
    try {
      var rows = await api("/api/admin/workflow");
      $("rBriefResult").textContent = "موجز من قاعدة الأخبار الحالية (لا يتضمن استنتاجاً آلياً):\n" +
        rows.slice(0, 20).map(function (x, i) { return (i + 1) + ". " + x.title + "\n   المصدر: " + (x.source_name || "غير معروف") + " · الحالة: " + (x.workflow_status || "غير محددة") + "\n"; }).join("");
    } catch (e) { $("rBriefResult").textContent = e.message; }
  };

  async function loadCustom() {
    try {
      var rows = await api("/api/admin/custom-events");
      var layers = window.YOGI && window.YOGI.LAYERS || [];
      $("rCustomLayer").innerHTML = layers.filter(function (x) { return x.kind !== "base"; }).map(function (x) {
        return '<option value="' + esc(x.id) + '">' + esc(x.icon) + ' ' + esc(x.ar) + '</option>';
      }).join("");
      $("rCustomRows").innerHTML = rows.map(function (x) {
        return '<div style="padding:8px;border-bottom:1px solid #1a283c"><b>' + esc(x.title) + '</b><p>' +
          esc(x.location || x.country || "موقع مخصص") + ' · ' + esc(x.latitude) + ', ' + esc(x.longitude) + ' · ' + esc(x.workflow_status) +
          '</p><button class="btn sm danger" data-customdel="' + x.id + '">حذف الحدث</button></div>';
      }).join("") || '<div class="empty">لا توجد أحداث مخصصة محفوظة.</div>';
    } catch (e) { $("rCustomRows").textContent = e.message; }
  }
  $("rCustomForm").onsubmit = async function (e) {
    e.preventDefault();
    var d = formData(e.currentTarget), lat = Number(d.lat), lon = Number(d.lon);
    if (!Number.isFinite(lat) || lat < -90 || lat > 90 || !Number.isFinite(lon) || lon < -180 || lon > 180) {
      note("الإحداثيات غير صحيحة."); return;
    }
    try {
      await post("/api/admin/custom-events", {
        title:d.name, summary:[d.detail, d.nameEn ? "الاسم الإنجليزي: " + d.nameEn : ""].filter(Boolean).join("\n"), location:d.name, latitude:lat, longitude:lon,
        layer_id:d.layerId || "hotspots", source_url:d.source || "", confidence:"غير متحقق", risk_level:d.sev || "low"
      });
      e.currentTarget.reset(); await loadCustom();
      note("تم حفظ الحدث المخصص في قاعدة الأخبار وسيظهر على الخريطة بعد التحديث.");
    } catch (x) { note("تعذر حفظ الحدث: " + x.message); }
  };
  $("rCustomRows").addEventListener("click", async function (e) {
    var b=e.target.closest("[data-customdel]"); if(!b) return;
    if(!confirm("حذف الحدث المخصص نهائياً من قاعدة البيانات؟")) return;
    try { await del("/api/admin/custom-events/" + b.getAttribute("data-customdel")); await loadCustom(); note("تم حذف الحدث المخصص."); }
    catch(x){note("تعذر حذف الحدث: "+x.message);}
  });

  var loaded = {};
  function loadPanel(id) {
    if (loaded[id]) return;
    loaded[id] = true;
    if (id === "editorial") loadWorkflow();
    if (id === "tickers") loadTickers();
    if (id === "sourceAdmin") loadSources();
    if (id === "operations") loadOps();
    if (id === "alertsAdmin") loadAlerts();
    if (id === "assessmentsAdmin") loadAssessments();
    if (id === "customEvents") loadCustom();
  }
  nav.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-panel]"); if (!b) return;
    var id = b.getAttribute("data-panel");
    if (loaded[id]) {
      if (id === "editorial") loadWorkflow();
      if (id === "tickers") loadTickers();
      if (id === "sourceAdmin") loadSources();
      if (id === "operations") loadOps();
    } else loadPanel(id);
  });
  // Keep the restored controls additive; the existing V5 navigation handler owns panel visibility.
  if (window.YOGI && window.YOGI.LAYERS) loadCustom();
})();