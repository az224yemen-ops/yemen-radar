# رادار اليمن | YOSIN Ar (standalone)

منصة مستقلة داخل `standalone/`، لا تستورد تطبيق الجذر ولا تستخدم قاعدة بياناته. واجهة عربية RTL وخرائط Leaflet متعددة بعناوين same-origin للـAPI. طبقات البيانات الـ48 محفوظة كتعريفات فقط إلى أن ينجح موصل فعلي.

## تشغيل محلي جديد

```powershell
cd standalone
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PYTHON_DOTENV_DISABLED = '1'
$env:ENVIRONMENT = 'development'
$env:DATABASE_URL = 'sqlite:///./instance/yosin_local.sqlite3'
$env:SECRET_KEY = 'set-a-random-local-secret-of-at-least-32-characters'
python scripts/init_local_schema.py
python scripts/create_admin.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 10000
```

ملف SQLite يجب ألا يكون موجودًا مسبقًا عند التهيئة. أداة التهيئة ترفض قاعدة غير SQLite أو مسارًا خارج `standalone/instance`. لا يهيئ استيراد التطبيق المخطط. عند التشغيل الإنتاجي يلزم `SECRET_KEY` فريد لا يقل عن 32 حرفًا، و`SESSION_HTTPS_ONLY=true`، و`DATABASE_URL` لقاعدة مستقلة. يوجد الآن سكربت ترحيل محروس لنسخة الاستعادة المحلية فقط؛ راجع [دليل ترحيل PostgreSQL](docs/postgres-restore-migration.md). لا يشغّل التطبيق أي DDL تلقائياً عند الإقلاع، ولا يستهدف السكربت قواعد Render أو الإنتاج.

## التحقق

```powershell
python -m pytest -q tests
python -m compileall -q app scripts tests
node --check app/static/assets/app.js
node --check app/static/assets/admin.js
```

## مصدر البيانات وسير المراجعة

GET `/api/v1/providers/{id}/snapshot` يرسل طلبًا مباشرًا إلى موصل عام مسموح به فقط عند طلب المستخدم. لا توجد مهام خلفية. GDELT يُجلب يدويًا من الإدارة ويُضاف إلى `review`، لا إلى النشر العام. المراجعة والنشر يسجلان في `audit_entries`. لا تُعرض الأخبار أو الأحداث للعامة إلا بحالة `published`.

الموصلات ذات الكود: USGS، NASA EONET، ADSB.lol، Open-Meteo، CISA KEV، GDELT، ISS. OpenSky وAIS غير مهيأين، وRSS وCopernicus لا يملكان موصلًا في هذه النسخة. لم يُنفّذ اتصال حي بمصدر في جلسة البناء، لذلك تظل حالته غير مثبتة. خرائط البلاطات الخارجية تحتاج اتصال المتصفح وقد لا تعمل في بيئة منقطعة.

## معاينة Render المستقلة

`render.yaml` يصف خدمة Web منفصلة على فرع `build/yosin-ar-platform`، بجذر `standalone`، وخطة Free، وفحص `/readyz`. عند بدء الخدمة في `ENVIRONMENT=preview`، ينشئ سكربت الدخول المخطط داخل `/tmp/yosin-ar-preview.sqlite3` فقط، ثم ينشئ أول حساب إدارة من `PREVIEW_ADMIN_USERNAME` و`PREVIEW_ADMIN_PASSWORD`. يولّد Render كلمتي `SECRET_KEY` و`PREVIEW_ADMIN_PASSWORD` كقيم سرية؛ لا تضعهما في Git أو سجلات التشغيل. اسم المستخدم هو `yosin-preview-admin`، وتُقرأ كلمة المرور من إعدادات متغيرات الخدمة في Render وتُحفظ في مدير كلمات مرور.

هذه معاينة مؤقتة لا تخزين إنتاجي: خدمة Free قد تتوقف بعد الخمول، وملفات SQLite داخلها تُفقد عند إعادة التشغيل أو النشر أو التوقف. لا تضع بيانات حقيقية أو حساسة فيها. لا يوجد ربط بقاعدة إنتاج ولا مورد Postgres ضمن هذا الـBlueprint. يستخدم التشغيل `app.main:app`، ويكون Auto Deploy مقيّدًا بفرع البناء المحدد.

راجع [docs/architecture.md](docs/architecture.md) و[docs/provider-contracts.md](docs/provider-contracts.md) قبل اعتماد بيانات أو مصادر حية.
