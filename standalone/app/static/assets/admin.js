"use strict";

const loginPanel = document.getElementById("login-panel");
const adminConsole = document.getElementById("admin-console");
const loginMessage = document.getElementById("login-message");
let currentAdminRole = null;
const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function adminApi(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options, headers: { "Content-Type": "application/json", "Accept": "application/json", ...(options.headers || {}) } });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `HTTP ${response.status}`);
  return body;
}
function showAdmin(user, counts) {
  currentAdminRole = user.role;
  loginPanel.hidden = true;
  adminConsole.hidden = false;
  document.getElementById("admin-identity").textContent = `دخول موثق: ${user.username} · الدور: ${user.role}`;
  const host = document.getElementById("admin-summary");
  const cards = [["الأحداث", counts.events], ["الأخبار", counts.news], ["قيد المراجعة", counts.news_in_review]];
  host.innerHTML = cards.map(([label, value]) => `<article class="stat-card"><span>${label}</span><strong>${value}</strong><small>من قاعدة البيانات المستقلة</small></article>`).join("");
}

function ensureAdminControls() {
  if (!document.getElementById("manual-news-form")) {
    document.getElementById("gdelt-import-form").insertAdjacentHTML("afterend", `<form id="rss-import-form" class="admin-form"><strong>استيراد RSS المهيأة</strong><p>تُستخدم عناوين HTTPS المحددة في إعداد RSS_FEED_URLS فقط.</p><button class="secondary-button" type="submit">جلب إلى طابور المراجعة</button><p class="form-message" id="rss-message" role="status"></p></form><form id="manual-news-form" class="admin-form"><strong>إضافة مادة إلى المراجعة</strong><label>العنوان<input name="title" required maxlength="700"></label><label>اسم المصدر<input name="source_name" required maxlength="240"></label><label>رابط المصدر HTTPS<input name="source_url" type="url" required></label><label>ملخص<textarea name="summary" maxlength="12000"></textarea></label><label>التصنيف<input name="category" value="unclassified" required maxlength="80"></label><button class="secondary-button" type="submit">حفظ للمراجعة</button><p class="form-message" id="manual-news-message" role="status"></p></form>`);
    document.querySelector('#manual-news-form input[name="category"]')?.setAttribute("list", "news-category-options");
    document.getElementById("rss-import-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = document.getElementById("rss-message");
      message.textContent = "جارٍ طلب الخلاصات المهيأة…";
      try {
        const result = await adminApi("/api/v1/admin/news/import/rss", { method: "POST", body: "{}" });
        message.textContent = `أضيف ${result.added_to_review} إلى المراجعة، واستُبعد ${result.skipped}.`;
        await loadAdminData();
      } catch (error) { message.textContent = `تعذر استيراد RSS: ${error.message}`; }
    });
    document.getElementById("manual-news-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget).entries());
      const message = document.getElementById("manual-news-message");
      try {
        await adminApi("/api/v1/admin/news", { method: "POST", body: JSON.stringify(values) });
        event.currentTarget.reset();
        message.textContent = "حُفظت المادة في طابور المراجعة؛ لم تُنشر للعامة.";
        await loadAdminData();
      } catch (error) { message.textContent = `تعذر حفظ المادة: ${error.message}`; }
    });
  }
  if (!document.getElementById("news-status-filter")) {
    document.getElementById("review-news-list").insertAdjacentHTML("beforebegin", `<label class="admin-filter">حالة الأخبار<select id="news-status-filter"><option value="review">قيد المراجعة</option><option value="published">منشور</option><option value="rejected">مرفوض</option></select></label>`);
    document.getElementById("news-status-filter").addEventListener("change", loadAdminData);
  }
  if (!document.getElementById("event-status-filter")) {
    document.getElementById("draft-events-list").insertAdjacentHTML("beforebegin", `<label class="admin-filter">حالة الأحداث<select id="event-status-filter"><option value="draft">مسودة</option><option value="published">منشور</option><option value="rejected">مرفوض</option></select></label>`);
    document.getElementById("event-status-filter").addEventListener("change", loadAdminData);
  }
}
async function refreshSession() {
  try {
    const result = await adminApi("/api/v1/auth/me");
    if (!result.authenticated) return;
    const overview = await adminApi("/api/v1/admin/overview");
    showAdmin(overview.user, overview.counts);
    await loadAdminData();
  } catch (error) {
    if (!String(error.message).includes("401")) loginMessage.textContent = "تعذّر تحميل جلسة الإدارة.";
  }
}

async function loadAdminData() {
  ensureAdminControls();
  const newsStatus = document.getElementById("news-status-filter").value;
  const eventStatus = document.getElementById("event-status-filter").value;
  const [news, events, audit, users, layers, sources] = await Promise.all([
    adminApi(`/api/v1/admin/news?status_filter=${encodeURIComponent(newsStatus)}`),
    adminApi(`/api/v1/admin/events?status_filter=${encodeURIComponent(eventStatus)}`),
    adminApi("/api/v1/admin/audit"),
    adminApi("/api/v1/admin/users"),
    adminApi("/api/v1/admin/layers"),
    adminApi("/api/v1/admin/sources")
  ]);
  const newsHost = document.getElementById("review-news-list");
    newsHost.innerHTML = news.news.length ? news.news.map((row) => `<article class="review-card"><b>${esc(row.title)} · ${esc(row.status)}</b><small>${esc(row.source_name)} · ${esc(row.received_at)}</small><a href="${esc(row.source_url)}" target="_blank" rel="noopener noreferrer">فتح المصدر ↗</a>${row.status === "review" ? `<label>عنوان التحرير<input data-field="title" value="${esc(row.title)}"></label><label>ملخص تحقق/تحرير<textarea data-field="summary">${esc(row.summary)}</textarea></label><label>التصنيف<input data-field="category" list="news-category-options" value="${esc(row.category)}"></label><small>اختر urgent_primary أو urgent_secondary لنشر المادة في الشريط المقابل بعد اعتمادها.</small><div class="review-actions"><button class="secondary-button save-news" data-id="${row.id}">حفظ المسودة</button><button class="primary-button publish-news" data-id="${row.id}">اعتماد ونشر</button><button class="secondary-button reject-news" data-id="${row.id}">رفض</button></div>` : ""}${row.status !== "published" || currentAdminRole === "admin" ? `<button class="secondary-button delete-news" data-id="${row.id}">حذف</button>` : ""}</article>`).join("") : '<p class="empty-state">لا توجد مواد بهذه الحالة.</p>';
  newsHost.querySelectorAll(".save-news").forEach((button) => button.addEventListener("click", async () => {
    const card = button.closest(".review-card");
    const value = (field) => card.querySelector(`[data-field="${field}"]`).value;
    try { await adminApi(`/api/v1/admin/news/${button.dataset.id}`, { method: "PATCH", body: JSON.stringify({ title: value("title"), summary: value("summary"), category: value("category") }) }); await loadAdminData(); }
    catch (error) { alert(`تعذر حفظ المسودة: ${error.message}`); }
  }));
  newsHost.querySelectorAll(".publish-news").forEach((button) => button.addEventListener("click", async () => {
    try { await adminApi(`/api/v1/admin/news/${button.dataset.id}`, { method: "PATCH", body: JSON.stringify({ title: button.closest(".review-card").querySelector('[data-field="title"]').value, summary: button.closest(".review-card").querySelector('[data-field="summary"]').value, category: button.closest(".review-card").querySelector('[data-field="category"]').value }) }); await adminApi(`/api/v1/admin/news/${button.dataset.id}/publish`, { method: "POST", body: "{}" }); await loadAdminData(); }
    catch (error) { alert(`تعذر الاعتماد: ${error.message}`); }
  }));
  newsHost.querySelectorAll(".reject-news").forEach((button) => button.addEventListener("click", async () => { try { await adminApi(`/api/v1/admin/news/${button.dataset.id}/reject`, { method: "POST", body: "{}" }); await loadAdminData(); } catch (error) { alert(`تعذر رفض المادة: ${error.message}`); } }));
  newsHost.querySelectorAll(".delete-news").forEach((button) => button.addEventListener("click", async () => { if (!confirm("حذف المادة نهائيًا؟ سيبقى سجل التدقيق.")) return; try { await adminApi(`/api/v1/admin/news/${button.dataset.id}`, { method: "DELETE" }); await loadAdminData(); } catch (error) { alert(`تعذر حذف المادة: ${error.message}`); } }));
  const eventHost = document.getElementById("draft-events-list");
  eventHost.innerHTML = events.events.length ? events.events.map((row) => `<article class="review-card"><b>${esc(row.title)} · ${esc(row.status)}</b><small>${esc(row.created_at)}</small><a href="${esc(row.source_url)}" target="_blank" rel="noopener noreferrer">المصدر ↗</a>${row.status === "draft" ? `<label>العنوان<input data-event-field="title" value="${esc(row.title)}"></label><label>الملخص<textarea data-event-field="summary">${esc(row.summary)}</textarea></label><div class="coord-fields"><label>Latitude<input data-event-field="latitude" type="number" min="-90" max="90" step="any" value="${row.latitude ?? ""}"></label><label>Longitude<input data-event-field="longitude" type="number" min="-180" max="180" step="any" value="${row.longitude ?? ""}"></label></div><label>رابط HTTPS<input data-event-field="source_url" type="url" value="${esc(row.source_url)}"></label><div class="review-actions"><button class="secondary-button save-event" data-id="${row.id}">حفظ التعديل</button><button class="primary-button publish-event" data-id="${row.id}">اعتماد ونشر</button><button class="secondary-button reject-event" data-id="${row.id}">رفض</button></div>` : ""}${row.status !== "published" || currentAdminRole === "admin" ? `<button class="secondary-button delete-event" data-id="${row.id}">حذف</button>` : ""}</article>`).join("") : '<p class="empty-state">لا توجد أحداث بهذه الحالة.</p>';
  eventHost.querySelectorAll(".save-event").forEach((button) => button.addEventListener("click", async () => {
    const card = button.closest(".review-card"); const value = (name) => card.querySelector(`[data-event-field="${name}"]`).value;
    const latitude = value("latitude"); const longitude = value("longitude");
    try { await adminApi(`/api/v1/admin/events/${button.dataset.id}`, { method: "PATCH", body: JSON.stringify({ title: value("title"), summary: value("summary"), source_url: value("source_url"), latitude: latitude ? Number(latitude) : null, longitude: longitude ? Number(longitude) : null }) }); await loadAdminData(); }
    catch (error) { alert(`تعذر حفظ الحدث: ${error.message}`); }
  }));
  eventHost.querySelectorAll(".publish-event").forEach((button) => button.addEventListener("click", async () => { try { await adminApi(`/api/v1/admin/events/${button.dataset.id}/publish`, { method: "POST", body: "{}" }); await loadAdminData(); } catch (error) { alert(`تعذر نشر الحدث: ${error.message}`); } }));
  eventHost.querySelectorAll(".reject-event").forEach((button) => button.addEventListener("click", async () => { try { await adminApi(`/api/v1/admin/events/${button.dataset.id}/reject`, { method: "POST", body: "{}" }); await loadAdminData(); } catch (error) { alert(`تعذر رفض الحدث: ${error.message}`); } }));
  eventHost.querySelectorAll(".delete-event").forEach((button) => button.addEventListener("click", async () => { if (!confirm("حذف الحدث نهائيًا؟ سيبقى سجل التدقيق.")) return; try { await adminApi(`/api/v1/admin/events/${button.dataset.id}`, { method: "DELETE" }); await loadAdminData(); } catch (error) { alert(`تعذر حذف الحدث: ${error.message}`); } }));
  document.getElementById("audit-list").innerHTML = audit.entries.length ? audit.entries.map((row) => `<div class="audit-row"><b>${esc(row.action)}</b><small>${esc(row.target_type)} #${esc(row.target_id)} · ${esc(row.created_at)}</small></div>`).join("") : '<p class="empty-state">لا توجد سجلات تدقيق بعد.</p>';
  const layerHost = document.getElementById("admin-layer-summary");
  const supportedLayers = layers.layers.filter((row) => row.adapter_available);
  layerHost.innerHTML = `<p>${supportedLayers.length} من ${layers.count} طبقة لها ربط مصدر مباشر. البقية تبقى غير موصولة.</p>` + layers.layers.map((row) => `<label class="layer-row"><input type="checkbox" data-admin-layer="${esc(row.key)}" ${row.enabled ? "checked" : ""} ${row.controllable ? "" : "disabled"}><span><b>${esc(row.key.replaceAll("_", " "))}</b><small>${esc(row.provider_id || row.provider || "مصدر غير مهيأ")}</small></span><span>${row.connection_state === "disabled_by_admin" ? "المصدر معطل إداريًا" : row.adapter_available ? (row.enabled ? "مفعلة" : "متاحة عند الطلب") : "غير موصولة"}</span></label>`).join("");
  layerHost.querySelectorAll("input[data-admin-layer]").forEach((input) => input.addEventListener("change", async () => { try { await adminApi(`/api/v1/admin/layers/${encodeURIComponent(input.dataset.adminLayer)}`, { method: "PATCH", body: JSON.stringify({ enabled: input.checked }) }); await loadAdminData(); } catch (error) { input.checked = !input.checked; alert(`تعذر تحديث الطبقة: ${error.message}`); } }));
  const sourceState = { online: "متصل عند آخر طلب", connected_empty: "متصل؛ لا نتائج", timeout: "انتهت المهلة", limited: "حدّ الطلبات", error: "استجابة غير ناجحة", invalid_response: "استجابة غير صالحة", unavailable: "تعذر الاتصال", not_configured: "غير مهيأ", not_connected: "لم يُطلب بعد", disabled_by_admin: "معطل إداريًا" };
  document.getElementById("admin-source-summary").innerHTML = sources.sources.map((row) => {
    const state = sourceState[row.state] || row.state;
    const lastChecked = row.last_checked_at ? ` · آخر فحص ${esc(row.last_checked_at)}` : "";
    const lastSuccess = row.last_success_at ? ` · آخر نجاح ${esc(row.last_success_at)}` : "";
    const lastFailure = row.last_failure_at ? ` · آخر فشل ${esc(row.last_failure_at)}` : "";
    const count = row.record_count == null ? "" : ` · سجلات آخر طلب ${esc(row.record_count)}`;
    return `<div class="audit-row"><b>${esc(row.name)} · ${esc(state)}</b><small>${row.adapter_available ? "الموصل متاح لطلب مباشر" : "غير مهيأ"}${lastChecked}${lastSuccess}${lastFailure}${count}<br>${esc(row.message || "")}</small>${row.controllable ? `<label><input type="checkbox" data-admin-source="${esc(row.id)}" ${row.enabled ? "checked" : ""}> تمكين الطلب المباشر</label>` : ""}</div>`;
  }).join("");
  document.querySelectorAll("input[data-admin-source]").forEach((input) => input.addEventListener("change", async () => { try { await adminApi(`/api/v1/admin/sources/${encodeURIComponent(input.dataset.adminSource)}`, { method: "PATCH", body: JSON.stringify({ enabled: input.checked }) }); await loadAdminData(); } catch (error) { input.checked = !input.checked; alert(`تعذر تحديث المصدر: ${error.message}`); } }));
  const userHost = document.getElementById("user-list");
  userHost.innerHTML = users.users.map((row) => `<article class="review-card user-card"><b>${esc(row.username)} · ${esc(row.role)}</b><small>${row.is_active ? "نشط" : "معطل"}</small><label>الدور<select data-user-role="${row.id}"><option value="reviewer" ${row.role === "reviewer" ? "selected" : ""}>مراجع</option><option value="analyst" ${row.role === "analyst" ? "selected" : ""}>محلل</option><option value="viewer" ${row.role === "viewer" ? "selected" : ""}>قارئ</option><option value="admin" ${row.role === "admin" ? "selected" : ""}>مسؤول</option></select></label><label><input type="checkbox" data-user-active="${row.id}" ${row.is_active ? "checked" : ""}> حساب نشط</label><button class="secondary-button save-user" data-id="${row.id}">حفظ الصلاحية</button></article>`).join("");
  userHost.querySelectorAll(".save-user").forEach((button) => button.addEventListener("click", async () => {
    const id = button.dataset.id;
    try { await adminApi(`/api/v1/admin/users/${id}`, { method: "PATCH", body: JSON.stringify({ role: userHost.querySelector(`[data-user-role="${id}"]`).value, is_active: userHost.querySelector(`[data-user-active="${id}"]`).checked }) }); await loadAdminData(); }
    catch (error) { alert(`تعذر تحديث الحساب: ${error.message}`); }
  }));
}

document.getElementById("gdelt-import-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = document.getElementById("gdelt-message");
  message.textContent = "يُطلب المصدر الآن؛ ستضاف النتائج إلى المراجعة فقط…";
  try {
    const query = new FormData(event.currentTarget).get("query");
    const result = await adminApi("/api/v1/admin/news/import/gdelt", { method: "POST", body: JSON.stringify({ query }) });
    message.textContent = `تمت المراجعة الأولية للمصدر: ${result.added_to_review} عنصرًا إلى طابور المراجعة، و${result.skipped} مستبعدًا.`;
    await loadAdminData();
  } catch (error) { message.textContent = `فشل الاستيراد اليدوي: ${error.message}`; }
});

document.getElementById("event-draft-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  const latitude = data.get("latitude"); const longitude = data.get("longitude");
  const message = document.getElementById("event-message");
  try {
    await adminApi("/api/v1/admin/events", { method: "POST", body: JSON.stringify({ title: data.get("title"), summary: data.get("summary"), source_url: data.get("source_url"), latitude: latitude ? Number(latitude) : null, longitude: longitude ? Number(longitude) : null }) });
    event.currentTarget.reset(); message.textContent = "حُفظ الحدث كمسودة ولم يظهر للعامة."; await loadAdminData();
  } catch (error) { message.textContent = `تعذر حفظ المسودة: ${error.message}`; }
});

document.getElementById("user-create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  const message = document.getElementById("user-message");
  try {
    const result = await adminApi("/api/v1/admin/users", { method: "POST", body: JSON.stringify({ username: data.get("username"), password: data.get("password"), role: data.get("role") }) });
    message.textContent = `أُنشئ الحساب ${result.user.username}. لن تُعرض كلمة المرور مجددًا.`;
    event.currentTarget.reset();
    await loadAdminData();
  } catch (error) { message.textContent = `تعذر إنشاء الحساب: ${error.message}`; }
});
document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  loginMessage.textContent = "جارٍ التحقق…";
  const form = new FormData(event.currentTarget);
  try {
    const result = await adminApi("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ username: form.get("username"), password: form.get("password") }) });
    const overview = await adminApi("/api/v1/admin/overview");
    showAdmin(result.user, overview.counts);
    event.currentTarget.reset();
    await loadAdminData();
  } catch (error) { loginMessage.textContent = error.message || "تعذّر تسجيل الدخول."; }
});
document.getElementById("logout-button").addEventListener("click", async () => {
  await adminApi("/api/v1/auth/logout", { method: "POST", body: "{}" }).catch(() => {});
  adminConsole.hidden = true;
  loginPanel.hidden = false;
  loginMessage.textContent = "تم تسجيل الخروج.";
});
refreshSession();
