# ترحيل مخطط PostgreSQL المستعاد

هذه العملية مخصصة **حصراً** لنسخة الاستعادة المحلية المسماة
`yosin_ar_restore_check_20261231`. لا تشغّلها على Render أو على قاعدة بيانات الإنتاج.

## ما الذي يفعله الترحيل

- يرفض أي قاعدة ليست PostgreSQL محلية على loopback أو ليست بالاسم المعتمد أعلاه.
- يرفض العمل إذا كانت جداول الوجهة موجودة مسبقاً؛ لا يحاول دمج بيانات غير مفهومة.
- يحتفظ بالقيم النصية القديمة لـ `events.latitude` و`events.longitude` و`events.reviewed_by`
  في أعمدة `*_legacy` قبل التحويل.
- يحوّل الإحداثيات الرقمية الواقعة ضمن النطاق الجغرافي إلى `DOUBLE PRECISION`،
  ويترك القيم غير الصالحة `NULL` مع الاحتفاظ بالنص الأصلي.
- يترك `events.reviewed_by` الجديد `NULL` لأن القيمة القديمة كانت نصاً حراً وليست
  معرف مستخدم موثوقاً؛ يحتفظ بها في `reviewed_by_legacy`.
- ينشئ الجداول الستة التي تتطلبها نماذج التطبيق، وفهرس الحالة وقيد المستخدم المراجع.
- ينفذ التغييرات في معاملة واحدة؛ أي خطأ يؤدي إلى التراجع الكامل.

لا ينشئ الترحيل حساب إدارة ولا يغيّر محتوى الجداول القديمة الأخرى.

## 1. خذ نسخة احتياطية

من PowerShell، عدّل اسم المستخدم إذا كان مختلفاً عن `postgres`:

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -Fc -h 127.0.0.1 -p 5432 -U postgres -d yosin_ar_restore_check_20261231 -f .\yosin_ar_restore_check_20261231_before_migration.dump
```

تأكد أن الملف الناتج موجود وحجمه أكبر من صفر، ولا تتابع قبل نجاح النسخ الاحتياطي.

## 2. جهّز اتصال النسخة المحلية

من مجلد `standalone`، استخدم بيانات دخول PostgreSQL المحلية على جهازك. لا ترسل كلمة المرور إلى المحادثة ولا تحفظها في Git:

```powershell
$env:DATABASE_URL = "postgresql+psycopg2://postgres:YOUR_LOCAL_PASSWORD@127.0.0.1:5432/yosin_ar_restore_check_20261231"
```

إذا كان اسم مستخدم PostgreSQL المحلي مختلفاً، استبدل `postgres` به. إذا احتوت كلمة المرور على رموز خاصة في عنوان URL، فقم بترميزها وفق قواعد URL.

## 3. نفّذ الفحص الجاف أولاً

```powershell
python .\scripts\migrate_restored_postgres.py --target-database yosin_ar_restore_check_20261231
```

يجب أن يعرض الجداول القديمة والجداول الستة التي سينشئها، وينتهي برسالة `DRY RUN ONLY`.
هذا الأمر لا يغيّر قاعدة البيانات.

## 4. طبّق على نسخة الاستعادة فقط

بعد التأكد من النسخة الاحتياطية ونجاح الفحص الجاف:

```powershell
python .\scripts\migrate_restored_postgres.py --target-database yosin_ar_restore_check_20261231 --apply --backup-confirmed
```

## 5. تحقق من التطبيق

```powershell
python -m pytest -q tests
python -m compileall -q app scripts tests
```

ثم افحص الجاهزية محلياً بعد تشغيل التطبيق. يجب أن يعيد `/readyz` قيمة HTTP 200
مع `database=connected` و`schema=ready`.

**لا تنقل DATABASE_URL إلى Render ولا تشغّل هذا الترحيل على قاعدة Render.**
بعد نجاح هذه الخطوات على نسخة الاستعادة، نراجع النتيجة ونعدّ خطة ترحيل منفصلة ومراجعة
للقاعدة المستهدفة قبل أي تغيير بعيد.
