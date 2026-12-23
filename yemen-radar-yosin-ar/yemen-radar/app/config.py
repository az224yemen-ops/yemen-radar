"""إعدادات المنصة — رادار اليمن | YOSIN Ar"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# قاعدة البيانات: SQLite للتطوير/المعاينة المستقلة، PostgreSQL للإنتاج
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'yosin.db'}")

# المصادقة
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-yosin-ar")
SESSION_COOKIE = "yosin_session"
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "12"))

# حساب الإدارة الأولي (يُنشأ مرة واحدة فقط إن لم يوجد أي مستخدم)
BOOTSTRAP_ADMIN_USER = os.getenv("ADMIN_USER", "admin")
BOOTSTRAP_ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

# مفاتيح اختيارية لمصادر تتطلب اشتراكاً
WINDY_WEBCAMS_API_KEY = os.getenv("WINDY_WEBCAMS_API_KEY", "")
AISSTREAM_API_KEY = os.getenv("AISSTREAM_API_KEY", "")
EIA_API_KEY = os.getenv("EIA_API_KEY", "")
COPERNICUS_CLIENT_ID = os.getenv("COPERNICUS_CLIENT_ID", "")
COPERNICUS_CLIENT_SECRET = os.getenv("COPERNICUS_CLIENT_SECRET", "")

# حدود الطلبات
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "240"))
LOGIN_RATE_LIMIT_PER_MINUTE = int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "10"))

# مهلة جلب المصادر (ثوانٍ)
FETCH_TIMEOUT = float(os.getenv("FETCH_TIMEOUT", "12"))
CACHE_TTL = int(os.getenv("CACHE_TTL", "60"))

# المنطقة الجغرافية ذات الأولوية
PRIORITY_BBOX = {"south": 10.0, "west": 40.0, "north": 20.0, "east": 52.0}

APP_NAME = "رادار اليمن | YOSIN Ar"
APP_TAGLINE = "ارصد الحدث، تحقق من المصدر، افهم المشهد"
APP_VERSION = "3.0.0"
