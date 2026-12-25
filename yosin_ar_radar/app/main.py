"""Standalone preview scaffold. Does not import or modify the production application."""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from app.maps.layer_guard import enforce_layers_on_startup
from app.maps.router import router as maps_router

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env.example")

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.layer_manifest = enforce_layers_on_startup()
    yield

app = FastAPI(title="رادار اليمن | YOSIN Ar — Preview", version="0.1.0", lifespan=lifespan)
app.include_router(maps_router)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

@app.get("/health")
def health():
    report = app.state.layer_manifest
    return {"status": "ok", "mode": "preview_scaffold", "layers": report.locked_count,
            "live_providers": [], "production_database": False}

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return (BASE_DIR / "templates" / "dashboard.html").read_text(encoding="utf-8")

@app.exception_handler(Exception)
async def safe_error_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": "Internal preview error"})
