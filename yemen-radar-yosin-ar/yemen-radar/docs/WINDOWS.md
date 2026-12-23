# دليل التشغيل على Windows

## 1) المتطلبات
- Python 3.11 أو أحدث (من python.org — علّم «Add Python to PATH»)
- Git (اختياري)

## 2) التثبيت
افتح PowerShell في مجلد المشروع:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> إن ظهر خطأ سياسة التنفيذ: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`

## 3) الإعداد
```powershell
$env:ADMIN_PASSWORD = "كلمة-مرور-قوية"
$env:SECRET_KEY = "مفتاح-عشوائي-طويل"
# اختياري: قاعدة PostgreSQL
# $env:DATABASE_URL = "postgresql+psycopg://user:pass@localhost:5432/yosin"
```

## 4) التشغيل
```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
افتح: http://localhost:8000/dashboard

## 5) الدخول للإدارة
http://localhost:8000/admin — باسم `admin` وكلمة المرور التي ضبطتها.
إن لم تضبط `ADMIN_PASSWORD` فالكلمة الافتراضية `YosinAr!2026` — **غيّرها فوراً**.

## 6) الاختبارات
```powershell
pytest -q
```

## 7) ملاحظات
- قاعدة البيانات الافتراضية SQLite في `data/yosin.db` — لا تحتاج تثبيت شيء.
- لاستخدام PostgreSQL: `pip install psycopg[binary]` ثم اضبط `DATABASE_URL`.
- إن كان المنفذ 8000 مشغولاً استخدم `--port 8010`.
