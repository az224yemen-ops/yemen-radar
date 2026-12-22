# دليل التنصيب والتشغيل — رادار اليمن | YOSIN Ar

دليل عملي لتشغيل منصة «رادار اليمن | YOSIN Ar» محلياً، ونشرها على خادم، وربط تسجيل الدخول، وإعداد مفتاح OpenSky.

---

## 1. الملفات المطلوبة

| الملف | الوصف | الرابط |
|---|---|---|
| `index.html` | الواجهة العامة (خريطة، طبقات، أخبار، تقارير AI، مركز التحقق، 21 لغة) | https://static.teamily.ai/sites/389ffb9f-b333-4426-bab7-601c8699770c/documents/index_v3/index.html |
| `admin.html` | لوحة الإدارة (7 أقسام، إعدادات OpenSky، مركز التحقق) | https://static.teamily.ai/sites/389ffb9f-b333-4426-bab7-601c8699770c/documents/admin_v5/admin.html |
| `yosin-desktop/` | حزمة سطح المكتب (Tauri) — `README.md` و`src-tauri/tauri.conf.json` | https://static.teamily.ai/sites/389ffb9f-b333-4426-bab7-601c8699770c/documents/yosin-desktop/README.md |

الملفان `index.html` و`admin.html` **مستقلان تماماً** (HTML + CSS + JavaScript مدمجة، بلا خطوة بناء ولا اعتماديات npm). يكفي حفظهما في مجلد واحد.

### هيكل النشر المقترح على الخادم

```
/var/www/yemen-radar/
├── index.html          ← الواجهة العامة  (المسار /)
├── admin.html          ← لوحة الإدارة    (المسار /admin)
└── (اختياري) api/      ← وسيط OpenSky إن أردت تجاوز CORS
```

> ملاحظة: على Render يمكنك تقديم `index.html` كصفحة رئيسية و`admin.html` على المسار `/admin` عبر إعدادات إعادة الكتابة (rewrite) في خدمة الموقع الثابت، أو عبر خادم Node/Express صغير (القسم 3).

---

## 2. التشغيل المحلي (معاينة سريعة)

### الطريقة الأسهل — خادم ملفات ثابت

لا تفتح الملف بنقر مزدوج (`file://`) لأن بعض المتصفحات تحجب الطلبات الخارجية (CORS) من أصل `file://`. شغّل خادماً محلياً بسيطاً:

```bash
cd /path/to/yemen-radar
python3 -m http.server 8080
```

ثم افتح:

- الواجهة: http://localhost:8080/index.html
- لوحة الإدارة: http://localhost:8080/admin.html

أو باستخدام Node:

```bash
npx serve -l 8080 .
```

### ما يحدث في المعاينة المحلية

- **الواجهة** تجلب البيانات الحية مباشرة من المصادر العامة (USGS، NASA EONET، Open-Meteo، GDELT، OpenStreetMap Overpass، إلخ). الطبقات التي لا تملك واجهة مجانية تظهر بوسم «مرجعي».
- **لوحة الإدارة** تحاول `POST /api/login`. عند عدم وجود خادم (أو 404/405/انقطاع الشبكة) تُفتح تلقائياً **وضع المعاينة المحلية** مع شارة ثابتة أسفل الشاشة: «وضع المعاينة المحلية — لم يتم التحقق من الخادم».
- كل تعديلات الإدارة وسجل التحقق تُحفظ في `localStorage` بالمتصفح تحت المفاتيح:
  - `yogi_admin_v1` — إعدادات اللوحة (بما فيها مفتاح OpenSky)
  - `yogi_verify_v1` — سجل التحقق
  - `yogi_auth_v1` — جلسة الدخول (في `sessionStorage`)
- لنقل البيانات بين الأجهزة استخدم **تصدير/استيراد JSON** من داخل اللوحة.

---

## 3. النشر على الخادم (بما فيه نقطة `/api/login`)

### 3.1 متطلبات نقطة `/api/login`

اللوحة ترسل:

```http
POST /api/login
Content-Type: application/json
credentials: same-origin

{"username": "...", "password": "..."}
```

وتتوقع:

- **200** مع جسم JSON يحتوي رمز الجلسة في أحد الحقول: `token` أو `accessToken` أو `session`.
- **401 / 403** عند بيانات خاطئة → تظهر رسالة «بيانات الدخول غير صحيحة» وتبقى شاشة الدخول.
- أي خطأ خادم آخر → تظهر رسالته.

عند النجاح يُحفظ الرمز في `sessionStorage` تحت `yogi_auth_v1` وتبقى الجلسة عند إعادة تحميل الصفحة. عند تسجيل الخروج يُستدعى `/api/logout` إن وُجد ثم تُمسح الجلسة.

### 3.2 مثال خادم Node/Express كامل (تقديم الملفات + الدخول)

```js
// server.js
const express = require("express");
const path = require("path");
const crypto = require("crypto");

const app = express();
app.use(express.json());

const ADMIN_USER = process.env.ADMIN_USER || "admin";
const ADMIN_PASS = process.env.ADMIN_PASS || "change-me";
const sessions = new Set();

app.post("/api/login", (req, res) => {
  const { username, password } = req.body || {};
  if (username === ADMIN_USER && password === ADMIN_PASS) {
    const token = crypto.randomBytes(24).toString("hex");
    sessions.add(token);
    return res.json({ token });
  }
  return res.status(401).json({ error: "بيانات الدخول غير صحيحة" });
});

app.post("/api/logout", (req, res) => {
  const auth = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
  sessions.delete(auth);
  res.json({ ok: true });
});

// حماية اختيارية لأي واجهة API إدارية
function requireAuth(req, res, next) {
  const auth = (req.headers.authorization || "").replace(/^Bearer\s+/i, "");
  if (!sessions.has(auth)) return res.status(401).json({ error: "غير مصرح" });
  next();
}

app.get("/", (_req, res) => res.sendFile(path.join(__dirname, "index.html")));
app.get("/admin", (_req, res) => res.sendFile(path.join(__dirname, "admin.html")));
app.use(express.static(__dirname));

const port = process.env.PORT || 3000;
app.listen(port, () => console.log("YOSIN Ar on http://localhost:" + port));
```

التشغيل:

```bash
npm init -y && npm install express
ADMIN_USER=admin ADMIN_PASS='كلمة-مرور-قوية' node server.js
```

ثم:

- الواجهة: http://localhost:3000/
- الإدارة: http://localhost:3000/admin

### 3.3 النشر على Render

1. ارفع المشروع إلى مستودع Git (أو استخدم Render Static Site للملفين فقط).
2. **خدمة ويب (Web Service):** أمر التشغيل `node server.js`، واضبط متغيري البيئة `ADMIN_USER` و`ADMIN_PASS`.
3. **موقع ثابت (Static Site):** انشر `index.html` و`admin.html`، وأضف Rewrite: `/admin` → `/admin.html`. ملاحظة: الموقع الثابت لا يوفّر `/api/login`؛ ستحتاج خدمة ويب منفصلة أو نفس خادم Node أعلاه.
4. تأكد أن الخادم يقدّم الملفات عبر **HTTPS** (Render يوفّره تلقائياً).

### 3.4 Nginx (بديل)

```nginx
server {
  listen 443 ssl;
  server_name radar.example.com;
  root /var/www/yemen-radar;

  location = /admin { try_files /admin.html =404; }
  location / { try_files $uri $uri/ /index.html; }

  location /api/ {
    proxy_pass http://127.0.0.1:3000;
    proxy_set_header Host $host;
  }
}
```

---

## 4. إعداد مفتاح OpenSky (client_id و client_secret)

طبقات الطيران الثلاث (نشاط عسكري، الحركة الجوية، حالات الطوارئ) تستخدم `https://opensky-network.org/api/states/all` مع نطاق اليمن/الإقليم.

### خطوات الحصول على المفتاح

1. أنشئ حساباً على https://opensky-network.org (مجاني).
2. من صفحة الحساب: **Account → API Client** أنشئ عميلاً جديداً (Client Credentials).
3. انسخ `client_id` و`client_secret`.

### إدخاله في لوحة الإدارة

1. افتح `/admin` وسجّل الدخول.
2. اذهب إلى قسم **الإعدادات (Settings)** → بطاقة **OpenSky Network**.
3. أدخل `client_id` و`client_secret`.
4. اضغط **اختبار الاتصال** — يتحقق فعلياً من المصادقة عبر:
   `POST https://opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token`
   (grant_type=client_credentials).
5. اضغط **حفظ**. يُخزَّن المفتاح في إعدادات اللوحة (`localStorage` → `yogi_admin_v1`)، وتقرأه الواجهة تلقائياً من المفتاح `yosin_opensky`.
6. زر **مسح المفتاح** يحذفه ويعيد الوضع إلى الوصول المجهول.

### سلوك المصادقة

- **مع مفتاح:** يُطلب رمز OAuth2 ويُخزَّن مؤقتاً حتى انتهاء صلاحيته، ثم تُستدعى `states/all` بالترويسة `Authorization: Bearer <token>`. شارة الطبقة: «حي ✓ · OAuth2».
- **بدون مفتاح:** وصول مجهول محدود (حد طلبات أقل). الشارة: «حي ✓ · مجهول».
- **عند فشل OpenSky** (CORS أو تجاوز حد الطلبات): تعود الطبقة تلقائياً إلى `adsb.lol` الحقيقي وتُوسم «حي ✓ · adsb.lol» مع ذكر السبب في بطاقة الحدث.

---

## 5. ملاحظات المعاينة المحلية وحدود CORS

- **OpenSky لا يسمح بطلبات المتصفح من نطاقات أخرى** (ترويسة CORS محصورة في `opensky-network.org`). لذلك الاستدعاء المباشر من صفحة على نطاقك يُحجب من المتصفح حتى مع مفتاح صحيح — وهذا سبب وجود الاحتياط التلقائي إلى `adsb.lol`.
- **الحل الكامل:** مرّر طلب OpenSky عبر وسيط على خادمك، مثلاً `/api/opensky`:

```js
// أضف إلى server.js
app.get("/api/opensky", requireAuth, async (req, res) => {
  const r = await fetch("https://opensky-network.org/api/states/all?" + new URLSearchParams(req.query), {
    headers: { Authorization: "Bearer " + process.env.OPENSKY_TOKEN }
  });
  res.status(r.status).json(await r.json());
});
```

ثم عدّل عنوان OpenSky في `index.html` ليصبح `/api/opensky` بدل العنوان المباشر.

- **مصادر أخرى تحجب CORS من المتصفح:** `adsb.lol` و`aviationweather.gov` قد تفشل من `file://` أو من نطاق مختلف؛ تعمل عند تقديمها من نطاق الموقع نفسه أو عبر وسيط.
- **GDELT** له مهلة 12 ثانية، وكل طبقة حية لها مراقب 20 ثانية حتى لا تبقى عالقة على «جارٍ التحميل».
- **الأسعار المالية** تُجلب عبر `r.jina.ai` كبديل عن Yahoo المباشر (الذي يحجب CORS).
- **PWA:** يعمل عند تقديم الملف عبر HTTPS (أو localhost)؛ زر التثبيت يظهر في المتصفح. من `file://` لا يعمل service worker.
- **الذكاء الاصطناعي المحلي (Ollama / LM Studio):** يعمل من المتصفح على `http://localhost:11434` (Ollama) — قد يحتاج تشغيل Ollama مع `OLLAMA_ORIGINS=*` للسماح بالطلبات من نطاق الموقع. لا تُرسل أي بيانات إلى الخارج.

---

## 6. تطبيق سطح المكتب (Tauri) — اختياري

راجع `yosin-desktop/README.md` لخطوات البناء لأنظمة macOS وWindows وLinux. باختصار:

```bash
cd yosin-desktop
npm install
npm run tauri build
```

يتطلب Rust وNode.js وأدوات النظام الخاصة بكل منصة (انظر README للحزمة).

---

## 7. قائمة تحقق سريعة بعد النشر

- [ ] `/` يفتح الواجهة و`/admin` يفتح لوحة الإدارة.
- [ ] تسجيل الدخول بـ 200 يفتح اللوحة، وبـ 401 يظهر خطأ.
- [ ] إعدادات OpenSky: اختبار الاتصال ينجح، والشارة تعرض «OAuth2» أو «مجهول».
- [ ] الطبقات الحية تُحمّل ولا تبقى عالقة.
- [ ] الجوال بعرض 390px بلا تمرير أفقي.
- [ ] HTTPS مفعّل (مطلوب لـ PWA وservice worker).

---

**تنبيه:** المحتوى لأغراض معلوماتية وتحليلية فقط، ولا يُعد نصيحة استثمارية أو أمنية.
