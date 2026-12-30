from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.sessions import SessionMiddleware

from app.api.v1 import router as api_v1
from app.config import settings
from app.database import engine


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"

app = FastAPI(
    title="رادار اليمن | YOSIN Ar",
    version="0.1.0",
    description="منصة مستقلة للرصد والتحقق الجيوسياسي. لا تُعرض بيانات حية قبل تفعيل واختبار المصدر.",
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="yosin_session",
    same_site="lax",
    https_only=settings.session_https_only,
    max_age=60 * 60 * 8,
)
app.include_router(api_v1)
app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True, "service": "YOSIN Ar"}


def _database_ready(target_engine) -> bool:
    try:
        with target_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


@app.get("/readyz", include_in_schema=False)
def readyz():
    if not _database_ready(engine):
        raise HTTPException(status_code=503, detail="Database is not ready")
    return {"ready": True, "service": "YOSIN Ar"}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
def admin_page():
    return FileResponse(STATIC / "admin.html")
