/* لوحة الإدارة — رادار اليمن | YOSIN Ar */
(function () {
  "use strict";
  const YR = window.YR;
  let me = null;

  const $ = (id) => document.getElementById(id);

  async function boot() {
    try {
      const d = await YR.api("/api/me");
      if (d.authenticated) { me = d.user; showAdmin(); }
      else showLogin();
    } catch (e) { showLogin(); }
  }

  function showLogin() {
    $("loginView").classList.remove("hidden");
    $("adminView").classList.add("hidden");
  }

  function showAdmin() {
    $("loginView").classList.add("hidden");
    $("adminView").classList.remove("hidden");
    $("whoami").textContent = `${me.username} (${me.role})`;
    loadTab("news");
  }

  $("btnLogin").addEventListener("click", async () => {
    const username = $("loginUser").value.trim();
    const password = $("loginPass").value;
    if (!username || !password) { YR.toast("أدخل اسم المستخدم وكلمة المرور", "err"); return; }
    try {
      const d = await YR.api("/api/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      me = d.user; showAdmin(); YR.toast("مرحباً " + me.username, "ok");
    } catch (e) { YR.toast(e.message, "err"); }
  });

  $("btnLogout").addEventListener("click", async () => {
    await YR.api("/api/logout", { method: "POST" });
    me = null; showLogin();
  });

  document.querySelectorAll("#adminTabs .tab").forEach(t => {
    t.addEventListener("click", () => {
      document.querySelectorAll("#adminTabs .tab").forEach(x => x.classList.remove("active"));
      t.classList.add("active");
      document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
      $("panel-" + t.dataset.tab).classList.add("active");
      loadTab(t.dataset.tab);
    });
  });

  function loadTab(tab) {
    const map = {
      news: loadNews, events: loadEvents, sources: loadSources, layers: loadLayers,
      ticker: loadTicker, alerts: loadAlerts, coords: loadCoords, users: loadUsers,
      audit: loadAudit, system: loadSystem,
    };
    if (map[tab]) map[tab]();
  }

  // ---------- الأخبار ----------
  async function loadNews() {
    const q = $("admNewsSearch").value.trim();
    const st = $("admNewsStatus").value;
    const params = new URLSearchParams({ limit: 200 });
    if (q) params.set("q", q);
    if (st) params.set("status", st);
    try {
      const d = await YR.api("/api/admin/news?" + params);
      $("admNewsTable").innerHTML = `<thead><tr><th>العنوان</th><th>المصدر</th><th>الحالة</th><th>التحقق</th><th>الاستقبال</th><th>إجراءات</th></tr></thead>
        <tbody>${d.news.map(n => `<tr>
          <td><a href="${YR.esc(n.url)}" target="_blank" rel="noopener">${YR.esc(n.title)}</a></td>
          <td class="mono">${YR.esc(n.source)}</td>
          <td>${YR.newsStatusTag(n.status)}</td>
          <td>${YR.verifyTag(n.verification)}</td>
          <td class="mono">${YR.fmtTime(n.received_at)}</td>
          <td>
            <button class="btn sm" data-act="approve" data-id="${n.id}">اعتماد</button>
            <button class="btn sm" data-act="reject" data-id="${n.id}">رفض</button>
            <button class="btn sm danger" data-act="del" data-id="${n.id}">حذف</button>
          </td></tr>`).join("")}</tbody>`;
      $("admNewsTable").querySelectorAll("[data-act]").forEach(b => {
        b.addEventListener("click", async () => {
          const id = b.dataset.id, act = b.dataset.act;
          try {
            if (act === "del") {
              if (!confirm("حذف الخبر؟")) return;
              await YR.api(`/api/admin/news/${id}`, { method: "DELETE" });
            } else {
              await YR.api(`/api/admin/news/${id}`, {
                method: "PATCH", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: act === "approve" ? "approved" : "rejected" }),
              });
            }
            YR.toast("تم التنفيذ", "ok"); loadNews();
          } catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("admNewsSearch").addEventListener("input", loadNews);
  $("admNewsStatus").addEventListener("change", loadNews);
  $("btnAddNews").addEventListener("click", () => {
    YR.modal.open("خبر جديد", `
      <div class="field"><label>العنوان</label><input id="nTitle"></div>
      <div class="field"><label>الرابط</label><input id="nUrl" placeholder="https://"></div>
      <div class="field"><label>المصدر</label><input id="nSource"></div>
      <div class="field"><label>التصنيف</label><input id="nCat" value="أخبار"></div>
      <div class="field"><label>الملخص</label><textarea id="nSum"></textarea></div>`,
      `<button class="btn primary" id="nSave">حفظ</button>`);
    $("nSave").addEventListener("click", async () => {
      try {
        await YR.api("/api/admin/news", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: $("nTitle").value, url: $("nUrl").value, source: $("nSource").value,
            category: $("nCat").value, summary: $("nSum").value,
          }),
        });
        YR.modal.close(); YR.toast("تم الحفظ", "ok"); loadNews();
      } catch (e) { YR.toast(e.message, "err"); }
    });
  });

  // ---------- الأحداث ----------
  async function loadEvents() {
    const q = $("admEvSearch").value.trim();
    const params = new URLSearchParams({ limit: 200 });
    if (q) params.set("q", q);
    try {
      const d = await YR.api("/api/admin/events?" + params);
      $("admEvTable").innerHTML = `<thead><tr><th>العنوان</th><th>التصنيف</th><th>المنطقة</th><th>الإحداثيات</th><th>الخطورة</th><th>إجراءات</th></tr></thead>
        <tbody>${d.events.map(e => `<tr>
          <td>${YR.esc(e.title)}</td><td>${YR.esc(e.category)}</td><td>${YR.esc(e.region)}</td>
          <td class="mono">${e.lat.toFixed(3)}, ${e.lon.toFixed(3)}</td>
          <td>${YR.severityTag(e.severity)}</td>
          <td><button class="btn sm danger" data-del="${e.id}">حذف</button></td></tr>`).join("")}</tbody>`;
      $("admEvTable").querySelectorAll("[data-del]").forEach(b => {
        b.addEventListener("click", async () => {
          if (!confirm("حذف الحدث؟")) return;
          try { await YR.api(`/api/admin/events/${b.dataset.del}`, { method: "DELETE" }); YR.toast("تم الحذف", "ok"); loadEvents(); }
          catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("admEvSearch").addEventListener("input", loadEvents);
  $("btnAddEvent").addEventListener("click", () => {
    YR.modal.open("حدث مخصص", `
      <div class="field"><label>العنوان</label><input id="eTitle"></div>
      <div class="row"><div class="field"><label>خط العرض</label><input id="eLat" type="number" step="0.0001" value="15.35"></div>
      <div class="field"><label>خط الطول</label><input id="eLon" type="number" step="0.0001" value="44.2"></div></div>
      <div class="field"><label>التصنيف</label><input id="eCat" value="عام"></div>
      <div class="field"><label>الملخص</label><textarea id="eSum"></textarea></div>`,
      `<button class="btn primary" id="eSave">حفظ</button>`);
    $("eSave").addEventListener("click", async () => {
      try {
        await YR.api("/api/admin/events", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: $("eTitle").value, lat: +$("eLat").value, lon: +$("eLon").value,
            category: $("eCat").value, summary: $("eSum").value,
          }),
        });
        YR.modal.close(); YR.toast("تم الحفظ", "ok"); loadEvents();
      } catch (e) { YR.toast(e.message, "err"); }
    });
  });

  // ---------- المصادر ----------
  async function loadSources() {
    try {
      const d = await YR.api("/api/admin/sources");
      $("admSrcTable").innerHTML = `<thead><tr><th>المصدر</th><th>الحالة</th><th>آخر نجاح</th><th>سجلات</th><th>أخطاء</th><th>إجراءات</th></tr></thead>
        <tbody>${d.sources.map(s => `<tr>
          <td>${YR.esc(s.name)}<br><span class="small dim">${YR.esc(s.data_type)}</span></td>
          <td>${YR.statusTag(s.last_status)}</td>
          <td class="mono">${YR.fmtTime(s.last_success_at)}</td>
          <td class="mono">${s.last_count}</td>
          <td class="mono">${s.total_errors}</td>
          <td><button class="btn sm" data-ing="${s.key}">استيراد</button></td></tr>`).join("")}</tbody>`;
      $("admSrcTable").querySelectorAll("[data-ing]").forEach(b => {
        b.addEventListener("click", async () => {
          b.disabled = true; b.textContent = "…";
          try {
            const r = await YR.api(`/api/admin/sources/${b.dataset.ing}/ingest`, { method: "POST" });
            YR.toast(`${b.dataset.ing}: ${r.status} (${r.fetched || 0})`, r.error ? "err" : "ok");
          } catch (e) { YR.toast(e.message, "err"); }
          loadSources();
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("btnIngestAll").addEventListener("click", async () => {
    $("btnIngestAll").disabled = true;
    try {
      const r = await YR.api("/api/admin/ingest-all", { method: "POST" });
      YR.toast(`تم استيراد ${r.results.length} مصدر`, "ok");
      loadTab("news");
    } catch (e) { YR.toast(e.message, "err"); }
    $("btnIngestAll").disabled = false;
  });

  // ---------- الطبقات ----------
  async function loadLayers() {
    try {
      const d = await YR.api("/api/admin/layers");
      $("admLayersTable").innerHTML = `<thead><tr><th>الطبقة</th><th>المعرّف</th><th>النوع</th><th>المصدر</th><th>مفعّلة</th></tr></thead>
        <tbody>${d.layers.map(l => `<tr>
          <td>${l.icon || ""} ${YR.esc(l.ar)}</td><td class="mono">${YR.esc(l.id)}</td>
          <td>${YR.esc(l.kind)}</td><td class="small muted">${YR.esc(l.source)}</td>
          <td><input type="checkbox" data-layer="${YR.esc(l.id)}" ${l.enabled ? "checked" : ""} style="width:16px;height:16px;accent-color:#00e5ff"></td>
        </tr>`).join("")}</tbody>`;
      $("admLayersTable").querySelectorAll("[data-layer]").forEach(cb => {
        cb.addEventListener("change", async () => {
          try {
            await YR.api(`/api/admin/layers/${encodeURIComponent(cb.dataset.layer)}`, {
              method: "PATCH", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ enabled: cb.checked }),
            });
            YR.toast("تم التحديث", "ok");
          } catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }

  // ---------- الأشرطة ----------
  async function loadTicker() {
    try {
      const d = await YR.api("/api/admin/ticker");
      $("admTickerTable").innerHTML = `<thead><tr><th>النص</th><th>القناة</th><th>الحالة</th><th>إجراء</th></tr></thead>
        <tbody>${d.items.map(t => `<tr><td>${YR.esc(t.text)}</td><td>${YR.esc(t.channel)}</td>
          <td>${t.active ? '<span class="tag green">نشط</span>' : '<span class="tag gray">متوقف</span>'}</td>
          <td><button class="btn sm danger" data-del="${t.id}">حذف</button></td></tr>`).join("")}</tbody>`;
      $("admTickerTable").querySelectorAll("[data-del]").forEach(b => {
        b.addEventListener("click", async () => {
          try { await YR.api(`/api/admin/ticker/${b.dataset.del}`, { method: "DELETE" }); loadTicker(); }
          catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("btnAddTicker").addEventListener("click", async () => {
    const text = $("tickerText").value.trim();
    if (!text) return;
    try {
      await YR.api("/api/admin/ticker", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, channel: $("tickerChannel").value }),
      });
      $("tickerText").value = ""; YR.toast("تمت الإضافة", "ok"); loadTicker();
    } catch (e) { YR.toast(e.message, "err"); }
  });

  // ---------- التنبيهات ----------
  async function loadAlerts() {
    try {
      const d = await YR.api("/api/alerts");
      $("admAlertsTable").innerHTML = `<thead><tr><th>العنوان</th><th>المنطقة</th><th>الخطورة</th><th>الحالة</th><th>إجراء</th></tr></thead>
        <tbody>${d.alerts.map(a => `<tr><td>${YR.esc(a.title)}</td><td>${YR.esc(a.region)}</td>
          <td>${YR.severityTag(a.severity)}</td>
          <td>${a.acknowledged ? '<span class="tag green">مؤكد</span>' : '<span class="tag orange">نشط</span>'}</td>
          <td>${a.acknowledged ? "" : `<button class="btn sm" data-ack="${a.id}">تأكيد</button>`}</td></tr>`).join("")}</tbody>`;
      $("admAlertsTable").querySelectorAll("[data-ack]").forEach(b => {
        b.addEventListener("click", async () => {
          try { await YR.api(`/api/alerts/${b.dataset.ack}/ack`, { method: "POST" }); loadAlerts(); }
          catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("btnAddAlert").addEventListener("click", async () => {
    const title = $("alertTitle").value.trim();
    if (!title) return;
    try {
      await YR.api("/api/alerts", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, region: $("alertRegion").value, severity: $("alertSev").value }),
      });
      $("alertTitle").value = ""; YR.toast("تمت الإضافة", "ok"); loadAlerts();
    } catch (e) { YR.toast(e.message, "err"); }
  });

  // ---------- الإحداثيات ----------
  async function loadCoords() {
    try {
      const d = await YR.api("/api/admin/coord-reviews");
      $("admCoordsTable").innerHTML = `<thead><tr><th>النوع</th><th>المعرّف</th><th>الإحداثيات</th><th>الحالة</th><th>المراجع</th></tr></thead>
        <tbody>${d.reviews.length ? d.reviews.map(r => `<tr><td>${YR.esc(r.entity_type)}</td><td class="mono">${r.entity_id}</td>
          <td class="mono">${r.lat}, ${r.lon}</td><td>${YR.esc(r.status)}</td><td>${YR.esc(r.reviewed_by)}</td></tr>`).join("")
          : '<tr><td colspan="5" class="empty">لا توجد مراجعات</td></tr>'}</tbody>`;
    } catch (e) { YR.toast(e.message, "err"); }
  }

  // ---------- المستخدمون ----------
  async function loadUsers() {
    try {
      const d = await YR.api("/api/admin/users");
      $("admUsersTable").innerHTML = `<thead><tr><th>المستخدم</th><th>الدور</th><th>نشط</th><th>آخر دخول</th><th>إجراء</th></tr></thead>
        <tbody>${d.users.map(u => `<tr><td>${YR.esc(u.username)}</td><td>${YR.esc(u.role)}</td>
          <td>${u.active ? "نعم" : "لا"}</td><td class="mono">${YR.fmtTime(u.last_login)}</td>
          <td><button class="btn sm danger" data-del="${u.id}">حذف</button></td></tr>`).join("")}</tbody>`;
      $("admUsersTable").querySelectorAll("[data-del]").forEach(b => {
        b.addEventListener("click", async () => {
          if (!confirm("حذف المستخدم؟")) return;
          try { await YR.api(`/api/admin/users/${b.dataset.del}`, { method: "DELETE" }); loadUsers(); }
          catch (e) { YR.toast(e.message, "err"); }
        });
      });
    } catch (e) { YR.toast(e.message, "err"); }
  }
  $("btnAddUser").addEventListener("click", async () => {
    try {
      await YR.api("/api/admin/users", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: $("newUserName").value.trim(), password: $("newUserPass").value,
          role: $("newUserRole").value,
        }),
      });
      $("newUserName").value = ""; $("newUserPass").value = "";
      YR.toast("تم إنشاء المستخدم", "ok"); loadUsers();
    } catch (e) { YR.toast(e.message, "err"); }
  });

  // ---------- التدقيق ----------
  async function loadAudit() {
    try {
      const d = await YR.api("/api/admin/audit?limit=200");
      $("admAuditTable").innerHTML = `<thead><tr><th>الوقت</th><th>الفاعل</th><th>الإجراء</th><th>الكيان</th><th>التفاصيل</th></tr></thead>
        <tbody>${d.audit.map(a => `<tr><td class="mono">${YR.fmtTime(a.created_at)}</td><td>${YR.esc(a.actor)}</td>
          <td>${YR.esc(a.action)}</td><td>${YR.esc(a.entity)} ${YR.esc(a.entity_id)}</td>
          <td class="small muted">${YR.esc((a.detail || "").slice(0, 120))}</td></tr>`).join("")}</tbody>`;
    } catch (e) { YR.toast(e.message, "err"); }
  }

  // ---------- النظام ----------
  async function loadSystem() {
    try {
      const d = await YR.api("/api/admin/system");
      $("sysInfo").innerHTML = `
        <div class="kpis">
          <div class="kpi"><b>${d.counts.events}</b><span>أحداث</span></div>
          <div class="kpi"><b>${d.counts.news}</b><span>أخبار</span></div>
          <div class="kpi"><b>${d.counts.sources}</b><span>مصادر</span></div>
          <div class="kpi"><b>${d.counts.users}</b><span>مستخدمون</span></div>
          <div class="kpi"><b>${d.counts.alerts}</b><span>تنبيهات</span></div>
        </div>
        <p class="small muted" style="margin-top:10px">الإصدار ${YR.esc(d.version)} · قاعدة البيانات: ${YR.esc(d.database)} · ${YR.fmtTime(d.time)}</p>`;
      const r = await YR.api("/api/admin/ingest-runs?limit=50");
      $("admRunsTable").innerHTML = `<thead><tr><th>المصدر</th><th>الحالة</th><th>الوقت</th><th>جلب</th><th>إدراج</th><th>تكرار</th><th>خطأ</th></tr></thead>
        <tbody>${r.runs.map(x => `<tr><td class="mono">${YR.esc(x.source_key)}</td><td>${YR.esc(x.status)}</td>
          <td class="mono">${YR.fmtTime(x.started_at)}</td><td class="mono">${x.fetched}</td>
          <td class="mono">${x.inserted}</td><td class="mono">${x.duplicates}</td>
          <td class="small muted">${YR.esc((x.error || "").slice(0, 80))}</td></tr>`).join("")}</tbody>`;
    } catch (e) { YR.toast(e.message, "err"); }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
