# توثيق API — رادار اليمن | YOSIN Ar

المواصفة الكاملة متاحة حيّة على `/docs` (Swagger UI) و`/openapi.json`.

## المصادقة
- `POST /api/login` — جسم JSON: `{"username","password"}` → يضبط كوكي جلسة `yosin_session`.
- `POST /api/logout` — إنهاء الجلسة.
- `GET /api/me` — حالة الجلسة الحالية.

كل مسارات `/api/admin/*` تتطلب جلسة بدور مناسب (انظر `docs/ADMIN.md`).

## الصحة والطبقات
| المسار | الوصف |
|---|---|
| `GET /api/health` | حالة التطبيق والعدّادات |
| `GET /api/layers` | الطبقات الـ48 مع حالة التفعيل |
| `GET /api/layers/{id}/data` | بيانات طبقة من مصدرها الحقيقي (كاش 120ث) |

## البيانات العامة
| المسار | الوصف |
|---|---|
| `GET /api/dashboard` | ملخص اللوحة: عدّادات، أحداث، أخبار، مصادر، تنبيهات، شريط |
| `GET /api/events` | أحداث — فلاتر: `category, region, severity, status, q, limit, offset` |
| `GET /api/news` | أخبار — فلاتر: `status, category, region, q, limit, offset` |
| `GET /api/sources` | دليل المصادر وحالتها |
| `GET /api/sources/health` | صحة المصادر المختصرة |
| `GET /api/chokepoints` | الممرات البحرية الستة |
| `GET /api/crises` | الأزمات مع عدّادات الأحداث والأخبار |
| `GET /api/alerts` | التنبيهات |
| `GET /api/geojson` | الأحداث كـ GeoJSON |

## البيانات الحيّة
| المسار | المصدر | ملاحظة |
|---|---|---|
| `GET /api/live/aircraft?lat&lon&radius` | ADSB.lol → OpenSky | يعيد `status` و`notice` بصدق عند غياب البيانات |
| `GET /api/live/military` | ADSB.lol (علم dbFlags) | لا استنتاج للهوية |
| `GET /api/live/ais?region&ship_type&min_speed` | Digitraffic + Open Waters | سفن حقيقية فقط |
| `GET /api/live/satellites` | Where the ISS at? + CelesTrak | ISS + TLE + طبقات GIBS |
| `GET /api/live/earthquakes` | USGS | |
| `GET /api/live/weather?lat&lon` | Open-Meteo | |
| `GET /api/live/cyber?limit` | CISA KEV | |
| `GET /api/live/cameras` | Windy Webcams | يتطلب مفتاحاً |
| `GET /api/live/broadcasts` | روابط قنوات رسمية | الحالة غير مُدّعاة |
| `GET /api/live/fx` | open.er-api.com | أسعار صرف حقيقية |
| `GET /api/live/energy` | مرجعي | لا أسعار ثابتة كحيّة |
| `GET /api/live/markets` | جزئي | أسعار الصرف فقط |

## الإدارة
`/api/admin/news` (GET/POST/PATCH/DELETE) · `/api/admin/events` · `/api/admin/sources` ·
`/api/admin/sources/{key}/ingest` · `/api/admin/ingest-all` · `/api/admin/source-blocks` ·
`/api/admin/layers` · `/api/admin/ticker` · `/api/admin/coord-reviews` · `/api/admin/users` ·
`/api/admin/audit` · `/api/admin/ingest-runs` · `/api/admin/system`

## رموز الأخطاء
- `401` يلزم تسجيل الدخول · `403` صلاحيات غير كافية · `409` تكرار (رابط/عنوان موجود)
- `422` إدخال غير صالح (مثل إحداثيات خارج النطاق) · `429` تجاوز حد الطلبات
