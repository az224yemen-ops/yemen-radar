# رادار اليمن | YOSIN Ar

**ارصد الحدث، تحقق من المصدر، افهم المشهد**

منصة استخبارات جيوسياسية متكاملة: لوحة قيادة، أربع خرائط مستقلة + خريطة موحدة بـ48 طبقة،
أدوات رصد مستقلة، غرفة أخبار، أزمات وممرات بحرية، مركز مصادر، ولوحة إدارة آمنة.

## التشغيل السريع

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

ثم افتح `http://localhost:8000/dashboard`.

## متغيرات البيئة

| المتغير | الوصف | افتراضي |
|---|---|---|
| `DATABASE_URL` | رابط قاعدة البيانات (PostgreSQL أو SQLite) | `sqlite:///data/yosin.db` |
| `SECRET_KEY` | مفتاح الجلسات | قيمة تطويرية — **غيّرها في الإنتاج** |
| `ADMIN_USER` | اسم حساب الإدارة الأولي | `admin` |
| `ADMIN_PASSWORD` | كلمة مرور الإدارة الأولية | مطلوب؛ لا توجد كلمة مرور افتراضية |
| `WINDY_WEBCAMS_API_KEY` | مفتاح كاميرات Windy (اختياري) | — |
| `AISSTREAM_API_KEY` | مفتاح بث AISStream (اختياري ومؤقت) | — |
| `EIA_API_KEY` | مفتاح EIA لأسعار النفط اليومية | — |
| `COPERNICUS_CLIENT_ID` / `_SECRET` | حساب Copernicus (اختياري) | — |
| `RATE_LIMIT_PER_MINUTE` | حد الطلبات لكل IP | `240` |

> حساب الإدارة يُنشأ **مرة واحدة فقط** عند أول تشغيل إن لم يوجد أي مستخدم.
> لا يوجد دخول تجريبي عام — المصادقة إلزامية على `/admin` وكل `/api/admin/*`.

## المسارات

**الصفحات:** `/dashboard` · `/maps` · `/tools` · `/tools/{aircraft,military,ais,satellites,earthquakes,weather,cameras,cyber,energy,markets,conflicts,chokepoints}` · `/crises` · `/crises/{id}` · `/chokepoints` · `/chokepoints/{id}` · `/news` · `/intelligence` · `/sources` · `/admin`

**API عام:** `/api/health` · `/api/layers` · `/api/layers/{id}/data` · `/api/dashboard` · `/api/events` · `/api/news` · `/api/sources` · `/api/sources/health` · `/api/chokepoints` · `/api/crises` · `/api/alerts` · `/api/geojson` · `/api/live/{aircraft,military,ais,satellites,earthquakes,weather,cyber,cameras,broadcasts,fx,energy,markets}`

**API إدارة (يتطلب جلسة):** `/api/login` · `/api/logout` · `/api/me` · `/api/admin/{news,events,sources,layers,ticker,users,audit,ingest-runs,system,coord-reviews,source-blocks}` · `/api/admin/ingest-all`

## المصادر الحقيقية

USGS · NASA EONET · NASA GIBS · CISA KEV · Open-Meteo · ADSB.lol · OpenSky · Digitraffic AIS ·
Open Waters AIS · Where the ISS at? · CelesTrak TLE · GDELT · RSS · OpenStreetMap Overpass ·
World Bank · Safecast · TeleGeography · UNHCR · IODA · NVD · disease.sh · OFAC SDN · Aviation Weather

**مصادر تتطلب مفتاحاً (تُعرض حالتها بصدق ولا تُختلق بياناتها):** Windy Webcams · AISStream (ينتهي 31-12-2026) · EIA · Copernicus/Sentinel-2

## الاختبارات

```bash
pytest -q
```

## النشر

- **Render:** استخدم `render.yaml` (أمر البدء: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
- **Docker:** `docker build -t yemen-radar . && docker run -p 8000:8000 yemen-radar`
- **Windows:** انظر `docs/WINDOWS.md`
- **الإدارة والصيانة:** انظر `docs/ADMIN.md`
- **توثيق API:** `/docs` (Swagger) و`/openapi.json`

## ملاحظات صريحة

- أسعار النفط اليومية من EIA تتطلب `EIA_API_KEY`، ولا تُعرض كأنها تداول لحظي.
- طبقات بلا مصدر حيّ مفتوح تُعلن كـ«مرجعية» ولا تُملأ ببيانات وهمية.
- لا تُعرض نقاط الممرات البحرية كسفن حقيقية.
- التصنيف العسكري للطائرات يعتمد على علم المصدر فقط دون استنتاج.
