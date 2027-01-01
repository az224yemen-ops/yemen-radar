from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app.api.v1 import router as api_v1
from app.config import settings
from app.database import engine, probe_database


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
# Compress text responses (HTML, JSON, CSS, JavaScript and SVG) when the
# client supports gzip. Binary map tiles are fetched directly from providers.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
app.include_router(api_v1)
app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


def _response_cache_control(path: str) -> str:
    if path.startswith("/assets/"):
        return "public, max-age=300, must-revalidate"
    if path.startswith("/api/") or path in {"/healthz", "/readyz"}:
        return "private, no-store"
    return "no-cache, max-age=0, must-revalidate"


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = _response_cache_control(request.url.path)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True, "service": "YOSIN Ar"}


@app.get("/readyz", include_in_schema=False)
def readyz():
    database = probe_database(engine)
    if database["database"] != "connected" or database["schema"] != "ready":
        raise HTTPException(status_code=503, detail={"message": "Database or application schema is not ready", **database})
    return {"ready": True, "service": "YOSIN Ar", **database}


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC / "index.html")


@app.get("/map", include_in_schema=False)
@app.get("/map/", include_in_schema=False)
def map_page():
    return FileResponse(STATIC / "map.html")


@app.get("/sources", include_in_schema=False)
@app.get("/sources/", include_in_schema=False)
def sources_page():
    return FileResponse(STATIC / "sources.html")


@app.get("/countries/{country_code}", include_in_schema=False)
def country_page(country_code: str):
    if country_code.lower() not in {"ye", "yemen"}:
        raise HTTPException(status_code=404, detail="Country observatory is not available")
    return FileResponse(STATIC / "country.html")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
def admin_page():
    return FileResponse(STATIC / "admin.html")
