"""رادار اليمن | YOSIN Ar — تطبيق FastAPI الرئيسي"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import auth, ingest, sources as src
from .config import (
    APP_NAME, APP_TAGLINE, APP_VERSION, BOOTSTRAP_ADMIN_PASSWORD,
    BOOTSTRAP_ADMIN_USER, LOGIN_RATE_LIMIT_PER_MINUTE, RATE_LIMIT_PER_MINUTE,
    SESSION_COOKIE, SESSION_TTL_HOURS,
)
from .db import (
    Alert, AuditLog, CoordinateReview, Event, IngestRun, LayerState, NewsItem,
    SessionToken, Source, SourceBlock, TickerItem, User, get_db, hash_password,
    hash_title, hash_url, init_db, utcnow,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("yosin")

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))

app = FastAPI(title="Yemen Radar API — YOSIN Ar", version=APP_VERSION,
              description="واجهات رادار اليمن | YOSIN Ar — منصة استخبارات جيوسياسية")

app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

# ---------------------------------------------------------------------------
# تحديد معدل الطلبات (ذاكرة داخلية)
# ---------------------------------------------------------------------------
_hits: Dict[str, deque] = defaultdict(deque)


def rate_limit(request: Request, limit: int, window: int = 60) -> None:
    ip = request.client.host if request.client else "unknown"
    key = f"{ip}:{request.url.path}"
    now = time.time()
    q = _hits[key]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=429, detail="تجاوز حد الطلبات — أعد المحاولة لاحقاً")
    q.append(now)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


# ---------------------------------------------------------------------------
# نماذج الإدخال
# ---------------------------------------------------------------------------
class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class NewsIn(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    summary: str = ""
    url: str = Field(min_length=5, max_length=1000)
    source: str = ""
    category: str = "أخبار"
    region: str = "عالمي"
    published_at: Optional[str] = None
    status: str = "raw"
    verification: str = "unverified"
    notes: str = ""

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("الرابط يجب أن يبدأ بـ http:// أو https://")
        return v


class NewsUpdate(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    category: Optional[str] = None
    region: Optional[str] = None
    status: Optional[str] = None
    verification: Optional[str] = None
    notes: Optional[str] = None


class EventIn(BaseModel):
    title: str = Field(min_length=3, max_length=500)
    summary: str = ""
    category: str = "عام"
    severity: str = "info"
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    country: str = ""
    source: str = "مخصص"
    source_url: str = ""
    url: str = ""
    published_at: Optional[str] = None
    status: str = "approved"
    verification: str = "unverified"


class EventUpdate(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    category: Optional[str] = None
    severity: Optional[str] = None
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)
    status: Optional[str] = None
    verification: Optional[str] = None
    notes: Optional[str] = None


class SourceUpdate(BaseModel):
    enabled: Optional[bool] = None
    blocked: Optional[bool] = None
    block_reason: Optional[str] = None
    refresh_seconds: Optional[int] = Field(default=None, ge=30, le=86400)


class TickerIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    channel: str = "breaking"
    url: str = ""
    active: bool = True


class AlertIn(BaseModel):
    title: str = Field(min_length=3, max_length=250)
    body: str = ""
    region: str = ""
    topic: str = ""
    severity: str = "info"


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=256)
    role: str = "viewer"


class UserUpdate(BaseModel):
    role: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=256)


class CoordReviewIn(BaseModel):
    entity_type: str = "event"
    entity_id: int
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    status: str = "pending"
    note: str = ""


# ---------------------------------------------------------------------------
# أدوات مساعدة
# ---------------------------------------------------------------------------
def _iso(d: Optional[dt.datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _audit(db: Session, actor: str, action: str, entity: str = "", entity_id: str = "", detail: str = "", ip: str = ""):
    db.add(AuditLog(actor=actor, action=action, entity=entity, entity_id=str(entity_id), detail=detail[:1000], ip=ip))


def _load_layers() -> List[Dict[str, Any]]:
    p = BASE / "static" / "layers_seed.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _layer_states(db: Session) -> Dict[str, bool]:
    return {r.layer_id: r.enabled for r in db.scalars(select(LayerState)).all()}


def _event_dict(e: Event) -> Dict[str, Any]:
    return {
        "id": e.id, "title": e.title, "summary": e.summary, "category": e.category,
        "severity": e.severity, "lat": e.lat, "lon": e.lon, "country": e.country,
        "region": e.region, "source": e.source, "source_url": e.source_url, "url": e.url,
        "published_at": _iso(e.published_at), "received_at": _iso(e.received_at),
        "status": e.status, "verification": e.verification, "is_custom": e.is_custom,
        "notes": e.notes,
    }


def _news_dict(n: NewsItem) -> Dict[str, Any]:
    return {
        "id": n.id, "title": n.title, "summary": n.summary, "url": n.url,
        "source": n.source, "source_url": n.source_url,
        "published_at": _iso(n.published_at), "received_at": _iso(n.received_at),
        "category": n.category, "region": n.region, "status": n.status,
        "verification": n.verification, "reviewed_by": n.reviewed_by,
        "reviewed_at": _iso(n.reviewed_at), "notes": n.notes,
        "lat": n.lat, "lon": n.lon, "geo_evidence": n.geo_evidence,
        "event_id": n.event_id,
    }


def _source_dict(s: Source) -> Dict[str, Any]:
    return {
        "key": s.key, "name": s.name, "url": s.url, "data_type": s.data_type,
        "category": s.category, "enabled": s.enabled, "requires_key": s.requires_key,
        "key_env": s.key_env, "rate_limit_note": s.rate_limit_note,
        "refresh_seconds": s.refresh_seconds,
        "last_success_at": _iso(s.last_success_at), "last_attempt_at": _iso(s.last_attempt_at),
        "last_status": s.last_status, "last_error": s.last_error,
        "last_count": s.last_count, "last_geo_count": s.last_geo_count,
        "total_records": s.total_records, "total_errors": s.total_errors,
        "blocked": s.blocked, "block_reason": s.block_reason,
        "key_available": src.key_available(s.key),
    }


# ---------------------------------------------------------------------------
# بدء التشغيل
# ---------------------------------------------------------------------------
@app.on_event("startup")
def on_startup() -> None:
    init_db()
    from .db import SessionLocal
    db = SessionLocal()
    try:
        ingest.ensure_source_rows(db)
        # إنشاء حساب إدارة أولي فقط إن لم يوجد أي مستخدم
        if not db.scalar(select(func.count(User.id))):
            if not BOOTSTRAP_ADMIN_PASSWORD:
                raise RuntimeError("ADMIN_PASSWORD مطلوب لإنشاء حساب الإدارة الأولي؛ لا يوجد حساب افتراضي آمن")
            pwd = BOOTSTRAP_ADMIN_PASSWORD
            db.add(User(username=BOOTSTRAP_ADMIN_USER, password_hash=hash_password(pwd), role="admin"))
            db.commit()
            log.warning("تم إنشاء حساب الإدارة الأولي: %s (غيّر كلمة المرور فوراً)", BOOTSTRAP_ADMIN_USER)
        # تهيئة حالات الطبقات
        if not db.scalar(select(func.count(LayerState.id))):
            for i, l in enumerate(_load_layers()):
                db.add(LayerState(layer_id=l["id"], enabled=True, sort_order=i))
            db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# الصفحات
# ---------------------------------------------------------------------------
PAGE_META = {
    "dashboard": ("لوحة القيادة", "نظرة شاملة على المشهد الجيوسياسي"),
    "tools": ("الأدوات", "أدوات الرصد والتحليل المستقلة"),
    "crises": ("الأزمات", "تطورات الأزمات الجيوسياسية"),
    "chokepoints": ("الممرات البحرية", "باب المندب والبحر الأحمر وقناة السويس وهرمز"),
    "sources": ("مركز المصادر", "حالة المصادر وحدود الاستخدام"),
    "news": ("غرفة الأخبار", "الأخبار الأولية والمعتمدة"),
    "intelligence": ("الاستخبارات", "التحليل والتنبؤ والتنبيهات"),
    "admin": ("لوحة الإدارة", "إدارة المحتوى والمصادر والمستخدمين"),
}

TOOLS = [
    {"slug": "aircraft", "name": "تتبع الطيران", "icon": "✈", "desc": "الطائرات المدنية والعسكرية الحقيقية"},
    {"slug": "military", "name": "الطيران العسكري", "icon": "🛩", "desc": "تصنيف منفصل للطائرات العسكرية"},
    {"slug": "ais", "name": "الملاحة البحرية AIS", "icon": "🚢", "desc": "السفن الحقيقية في البحر الأحمر وعدن"},
    {"slug": "satellites", "name": "الأقمار الصناعية", "icon": "🛰", "desc": "ISS وTLE وصور NASA GIBS"},
    {"slug": "earthquakes", "name": "الزلازل", "icon": "🌋", "desc": "USGS — زلازل حقيقية"},
    {"slug": "weather", "name": "الطقس", "icon": "🌤", "desc": "Open-Meteo — طقس حقيقي"},
    {"slug": "cameras", "name": "الكاميرات والبث", "icon": "📷", "desc": "كاميرات عامة وبث إخباري"},
    {"slug": "cyber", "name": "الأمن السيبراني", "icon": "🛡", "desc": "CISA KEV — ثغرات مستغلة"},
    {"slug": "energy", "name": "الطاقة", "icon": "⛽", "desc": "النفط والغاز والطاقة"},
    {"slug": "markets", "name": "الأسواق", "icon": "📈", "desc": "المؤشرات والأسعار"},
    {"slug": "conflicts", "name": "الصراعات", "icon": "⚔", "desc": "مناطق النزاع والأحداث"},
    {"slug": "chokepoints", "name": "الممرات البحرية", "icon": "⚓", "desc": "المضائق الاستراتيجية"},
]


def _render(request: Request, name: str, **ctx):
    ctx.setdefault("app_name", APP_NAME)
    ctx.setdefault("tagline", APP_TAGLINE)
    ctx.setdefault("version", APP_VERSION)
    ctx.setdefault("tools", TOOLS)
    return templates.TemplateResponse(request, name, ctx)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return _render(request, "dashboard.html", page="dashboard", meta=PAGE_META["dashboard"])


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    return _render(request, "dashboard.html", page="dashboard", meta=PAGE_META["dashboard"])


@app.get("/tools", response_class=HTMLResponse)
def tools_page(request: Request):
    return _render(request, "tools.html", page="tools", meta=PAGE_META["tools"])


@app.get("/tools/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    if slug not in {t["slug"] for t in TOOLS}:
        raise HTTPException(status_code=404, detail="أداة غير موجودة")
    tool = next(t for t in TOOLS if t["slug"] == slug)
    return _render(request, "tool.html", page="tools", meta=(tool["name"], tool["desc"]), tool=tool)


@app.get("/maps", response_class=HTMLResponse)
def maps_page(request: Request):
    return _render(request, "maps.html", page="maps", meta=("الخرائط", "أربع خرائط مستقلة + خريطة موحدة"))


@app.get("/crises", response_class=HTMLResponse)
def crises_page(request: Request):
    return _render(request, "crises.html", page="crises", meta=PAGE_META["crises"])


@app.get("/crises/{crisis_id}", response_class=HTMLResponse)
def crisis_detail(request: Request, crisis_id: str):
    c = next((x for x in CRISES if x["id"] == crisis_id), None)
    if not c:
        raise HTTPException(status_code=404, detail="أزمة غير موجودة")
    return _render(request, "crisis_detail.html", page="crises", meta=(c["name"], c["desc"]), crisis=c)


@app.get("/chokepoints", response_class=HTMLResponse)
def chokepoints_page(request: Request):
    return _render(request, "chokepoints.html", page="chokepoints", meta=PAGE_META["chokepoints"])


@app.get("/chokepoints/{cp_id}", response_class=HTMLResponse)
def chokepoint_detail(request: Request, cp_id: str):
    c = next((x for x in CHOKEPOINTS if x["id"] == cp_id), None)
    if not c:
        raise HTTPException(status_code=404, detail="ممر بحري غير موجود")
    return _render(request, "chokepoint_detail.html", page="chokepoints", meta=(c["name"], c["desc"]), cp=c)


@app.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request):
    return _render(request, "sources.html", page="sources", meta=PAGE_META["sources"])


@app.get("/news", response_class=HTMLResponse)
def news_page(request: Request):
    return _render(request, "news.html", page="news", meta=PAGE_META["news"])


@app.get("/intelligence", response_class=HTMLResponse)
def intelligence_page(request: Request):
    return _render(request, "intelligence.html", page="intelligence", meta=PAGE_META["intelligence"])


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    return _render(request, "admin.html", page="admin", meta=PAGE_META["admin"])


# ---------------------------------------------------------------------------
# المصادقة
# ---------------------------------------------------------------------------
@app.post("/api/login")
def api_login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    rate_limit(request, LOGIN_RATE_LIMIT_PER_MINUTE)
    user = auth.authenticate(db, payload.username, payload.password)
    if not user:
        _audit(db, payload.username, "login_failed", "user", payload.username, ip=request.client.host if request.client else "")
        db.commit()
        raise HTTPException(status_code=401, detail="بيانات الدخول غير صحيحة")
    token = auth.create_session(db, user, ip=request.client.host if request.client else "",
                                ua=request.headers.get("user-agent", ""))
    _audit(db, user.username, "login", "user", str(user.id), ip=request.client.host if request.client else "")
    db.commit()
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax",
                        max_age=SESSION_TTL_HOURS * 3600, path="/")
    return {"ok": True, "user": {"id": user.id, "username": user.username, "role": user.role}}


@app.post("/api/logout")
def api_logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        row = db.scalar(select(SessionToken).where(SessionToken.token_hash == auth._hash_token(token)))
        if row:
            db.delete(row)
            db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def api_me(user: Optional[User] = Depends(auth.current_user_optional)):
    if not user:
        return {"authenticated": False}
    return {"authenticated": True, "user": {"id": user.id, "username": user.username, "role": user.role}}


# ---------------------------------------------------------------------------
# الصحة والبيانات العامة
# ---------------------------------------------------------------------------
@app.get("/api/health")
def api_health(db: Session = Depends(get_db)):
    return {
        "status": "ok", "app": APP_NAME, "version": APP_VERSION,
        "time": _iso(utcnow()),
        "events": db.scalar(select(func.count(Event.id))) or 0,
        "news": db.scalar(select(func.count(NewsItem.id))) or 0,
        "sources": db.scalar(select(func.count(Source.id))) or 0,
    }


@app.get("/api/layers")
def api_layers(db: Session = Depends(get_db)):
    layers = _load_layers()
    states = _layer_states(db)
    for l in layers:
        l["enabled"] = states.get(l["id"], True)
    return {"count": len(layers), "layers": layers}


@app.get("/api/layers/{layer_id}/data")
async def api_layer_data(layer_id: str):
    from . import layers_data
    return await _cached(f"layer:{layer_id}", 120, lambda: layers_data.fetch_layer(layer_id))


@app.get("/api/dashboard")
def api_dashboard(db: Session = Depends(get_db)):
    now = utcnow()
    events = db.scalars(select(Event).where(Event.status != "rejected").order_by(Event.received_at.desc()).limit(200)).all()
    news = db.scalars(select(NewsItem).where(NewsItem.status != "rejected").order_by(NewsItem.received_at.desc()).limit(60)).all()
    sources = db.scalars(select(Source)).all()
    alerts = db.scalars(select(Alert).where(Alert.acknowledged == False).order_by(Alert.created_at.desc()).limit(20)).all()  # noqa: E712
    ticker = db.scalars(select(TickerItem).where(TickerItem.active == True).order_by(TickerItem.created_at.desc()).limit(20)).all()  # noqa: E712
    return {
        "generated_at": _iso(now),
        "counts": {
            "events": db.scalar(select(func.count(Event.id))) or 0,
            "news": db.scalar(select(func.count(NewsItem.id))) or 0,
            "news_approved": db.scalar(select(func.count(NewsItem.id)).where(NewsItem.status == "approved")) or 0,
            "sources": len(sources),
            "sources_online": sum(1 for s in sources if s.last_status == "online"),
            "alerts": len(alerts),
        },
        "events": [_event_dict(e) for e in events],
        "news": [_news_dict(n) for n in news],
        "sources": [_source_dict(s) for s in sources],
        "alerts": [{"id": a.id, "title": a.title, "body": a.body, "region": a.region,
                    "topic": a.topic, "severity": a.severity, "created_at": _iso(a.created_at)} for a in alerts],
        "ticker": [{"id": t.id, "text": t.text, "channel": t.channel, "url": t.url} for t in ticker],
    }


@app.get("/api/events")
def api_events(
    db: Session = Depends(get_db),
    category: Optional[str] = None,
    region: Optional[str] = None,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
):
    stmt = select(Event)
    if category:
        stmt = stmt.where(Event.category == category)
    if region:
        stmt = stmt.where(Event.region == region)
    if severity:
        stmt = stmt.where(Event.severity == severity)
    if status:
        stmt = stmt.where(Event.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Event.title.ilike(like), Event.summary.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Event.received_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "count": len(rows), "events": [_event_dict(e) for e in rows]}


@app.get("/api/news")
def api_news(
    db: Session = Depends(get_db),
    status: Optional[str] = None,
    category: Optional[str] = None,
    region: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    stmt = select(NewsItem)
    if status:
        stmt = stmt.where(NewsItem.status == status)
    if category:
        stmt = stmt.where(NewsItem.category == category)
    if region:
        stmt = stmt.where(NewsItem.region == region)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(NewsItem.title.ilike(like), NewsItem.summary.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(NewsItem.received_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "count": len(rows), "news": [_news_dict(n) for n in rows]}


@app.get("/api/sources")
def api_sources(db: Session = Depends(get_db)):
    rows = db.scalars(select(Source).order_by(Source.category, Source.name)).all()
    return {"count": len(rows), "sources": [_source_dict(s) for s in rows]}


@app.get("/api/sources/health")
def api_sources_health(db: Session = Depends(get_db)):
    rows = db.scalars(select(Source)).all()
    return {"sources": [{
        "source": s.name, "key": s.key, "status": s.last_status,
        "last_success_at": _iso(s.last_success_at), "last_error": s.last_error,
        "count": s.last_count, "geo": s.last_geo_count,
    } for s in rows]}


# ---------------------------------------------------------------------------
# البيانات الحيّة (تُجلب من المصادر الحقيقية عند الطلب مع كاش قصير)
# ---------------------------------------------------------------------------
_live_cache: Dict[str, tuple[float, Any]] = {}


async def _cached(key: str, ttl: int, fn):
    now = time.time()
    hit = _live_cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        val = await fn()
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)[:300], "status": "error", "source": key}
    _live_cache[key] = (now, val)
    return val


@app.get("/api/live/aircraft")
async def api_live_aircraft(lat: float = 15.35, lon: float = 44.2, radius: int = Query(150, ge=10, le=500)):
    async def _go():
        try:
            ac = await src.fetch_adsb(lat, lon, radius)
            return {"source": "ADSB.lol", "status": "online", "count": len(ac), "aircraft": ac,
                    "updated_at": _iso(utcnow())}
        except Exception as exc:  # noqa: BLE001
            try:
                ac = await src.fetch_opensky()
                return {"source": "OpenSky", "status": "fallback", "count": len(ac), "aircraft": ac,
                        "notice": f"ADSB.lol غير متاح ({str(exc)[:120]}) — تم التحويل إلى OpenSky",
                        "updated_at": _iso(utcnow())}
            except Exception as exc2:  # noqa: BLE001
                return {"source": "ADSB.lol/OpenSky", "status": "error", "count": 0, "aircraft": [],
                        "error": f"{str(exc)[:120]} | {str(exc2)[:120]}", "updated_at": _iso(utcnow())}
    return await _cached(f"aircraft:{lat}:{lon}:{radius}", 45, _go)


@app.get("/api/live/military")
async def api_live_military(lat: float = 15.35, lon: float = 44.2, radius: int = Query(200, ge=10, le=500)):
    data = await api_live_aircraft(lat, lon, radius)
    if data.get("status") == "error":
        return data
    mil = [a for a in data.get("aircraft", []) if a.get("military")]
    return {**data, "count": len(mil), "aircraft": mil,
            "notice": "التصنيف العسكري يعتمد على علم dbFlags من المصدر فقط — لا استنتاج دون دليل"}


@app.get("/api/live/ais")
async def api_live_ais(region: Optional[str] = None, ship_type: Optional[str] = None,
                       min_speed: Optional[float] = None):
    async def _go():
        results = []
        errors = []
        for key, fn in (
            ("aisstream", src.fetch_aisstream_ais),
            ("digitraffic", src.fetch_digitraffic_ais),
            ("openwaters", src.fetch_openwaters_ais),
        ):
            try:
                results.extend(await fn())
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{key}: {str(exc)[:120]}")
        # إزالة التكرار حسب MMSI مع إعطاء أولوية لآخر بث AISStream.
        unique = {}
        for vessel in results:
            vessel["region"] = src.region_of(vessel["lat"], vessel["lon"])
            identity = str(vessel.get("mmsi") or f'{vessel["lat"]:.5f},{vessel["lon"]:.5f}')
            unique[identity] = vessel
        results = list(unique.values())
        return {"status": "online" if results else "connected_no_data", "count": len(results),
                "vessels": results, "errors": errors, "updated_at": _iso(utcnow()),
                "notice": "لا تُعرض نقاط الممرات كسفن — فقط رسائل AIS حقيقية"}
    data = await _cached("ais", 90, _go)
    if isinstance(data, dict) and "vessels" in data:
        vs = data["vessels"]
        if region:
            vs = [v for v in vs if v.get("region") == region]
        if ship_type:
            vs = [v for v in vs if str(v.get("ship_type")) == ship_type]
        if min_speed is not None:
            vs = [v for v in vs if (v.get("speed") or 0) >= min_speed]
        return {**data, "count": len(vs), "vessels": vs}
    return data


@app.get("/api/live/satellites")
async def api_live_satellites():
    async def _go():
        out: Dict[str, Any] = {"iss": None, "tle": [], "errors": []}
        try:
            iss = await src.fetch_iss()
            out["iss"] = iss[0] if iss else None
        except Exception as exc:  # noqa: BLE001
            out["errors"].append(f"iss: {str(exc)[:120]}")
        try:
            out["tle"] = await src.fetch_celestrak_tle()
        except Exception as exc:  # noqa: BLE001
            out["errors"].append(f"celestrak: {str(exc)[:120]}")
        out["gibs_layers"] = [
            {"id": "BlueMarble_ShadedRelief_Bathymetry", "name": "NASA Blue Marble"},
            {"id": "VIIRS_SNPP_CorrectedReflectance_TrueColor", "name": "VIIRS True Color"},
            {"id": "MODIS_Terra_CorrectedReflectance_TrueColor", "name": "MODIS Terra True Color"},
        ]
        out["updated_at"] = _iso(utcnow())
        return out
    return await _cached("satellites", 60, _go)


@app.get("/api/live/earthquakes")
async def api_live_earthquakes():
    async def _go():
        try:
            recs = await src.fetch_usgs()
            return {"status": "online", "count": len(recs), "events": recs, "updated_at": _iso(utcnow())}
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "count": 0, "events": [], "error": str(exc)[:200]}
    return await _cached("earthquakes", 120, _go)


@app.get("/api/live/weather")
async def api_live_weather(lat: float = 15.35, lon: float = 44.2):
    async def _go():
        try:
            recs = await src.fetch_open_meteo(lat, lon)
            return {"status": "online", "count": len(recs), "items": recs, "updated_at": _iso(utcnow())}
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "count": 0, "items": [], "error": str(exc)[:200]}
    return await _cached(f"weather:{lat}:{lon}", 300, _go)


@app.get("/api/live/cyber")
async def api_live_cyber(limit: int = Query(100, ge=1, le=500)):
    async def _go():
        try:
            recs = await src.fetch_cisa_kev()
            return {"status": "online", "count": len(recs), "items": recs[:limit], "updated_at": _iso(utcnow())}
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "count": 0, "items": [], "error": str(exc)[:200]}
    return await _cached("cyber", 1800, _go)


@app.get("/api/live/cameras")
async def api_live_cameras():
    if not src.key_available("windy_webcams"):
        return {"available": False, "requires_key": True, "key_env": "WINDY_WEBCAMS_API_KEY",
                "cameras": [], "source": "Windy Webcams",
                "message": "يتطلب هذا المصدر مفتاح WINDY_WEBCAMS_API_KEY — لم تُعرض نقاط تقديرية"}
    return {"available": True, "cameras": [], "source": "Windy Webcams",
            "message": "المفتاح متوفر — التكامل جاهز للاستدعاء"}


@app.get("/api/live/broadcasts")
async def api_live_broadcasts():
    return {
        "channels": [
            {"name": "الجزيرة", "url": "https://www.youtube.com/@aljazeera/live", "status": "unverified"},
            {"name": "العربية", "url": "https://www.youtube.com/@AlArabiya/live", "status": "unverified"},
            {"name": "BBC عربي", "url": "https://www.youtube.com/@BBCArabic/live", "status": "unverified"},
            {"name": "Sky News", "url": "https://www.youtube.com/@SkyNews/live", "status": "unverified"},
            {"name": "Euronews", "url": "https://www.youtube.com/@euronews/live", "status": "unverified"},
        ],
        "notice": "روابط القنوات الرسمية — حالة البث تُتحقق عند الفتح ولا تُدّعى مباشرة دون تحقق",
    }


@app.get("/api/live/fx")
async def api_live_fx():
    async def _go():
        try:
            async with src._client() as c:
                r = await c.get("https://open.er-api.com/v6/latest/USD")
                r.raise_for_status()
                d = r.json()
            rates = d.get("rates", {})
            return {"status": "online", "base": "USD", "updated_at": d.get("time_last_update_utc"),
                    "rates": [{"quote": k, "rate": rates[k]} for k in ("SAR", "YER", "EGP", "AED", "EUR", "GBP", "JPY") if k in rates],
                    "source": "open.er-api.com"}
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "rates": [], "error": str(exc)[:200]}
    return await _cached("fx", 600, _go)


@app.get("/api/live/energy")
async def api_live_energy():
    async def _go():
        if not src.EIA_API_KEY:
            return {
                "status": "requires_key",
                "notice": "أضف EIA_API_KEY في متغيرات Render لتفعيل الأسعار اليومية الحقيقية.",
                "provider": "U.S. Energy Information Administration (EIA)",
                "benchmarks": [
                    {"name": "خام برنت", "unit": "USD/برميل", "value": None, "status": "requires_key"},
                    {"name": "غرب تكساس WTI", "unit": "USD/برميل", "value": None, "status": "requires_key"},
                ],
            }
        try:
            rows = await src.fetch_eia_energy()
            return {
                "status": "online" if rows else "no_data",
                "provider": "U.S. Energy Information Administration (EIA)",
                "notice": "بيانات يومية منشورة من EIA وليست أسعار تداول لحظية.",
                "benchmarks": rows,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "error",
                "provider": "U.S. Energy Information Administration (EIA)",
                "benchmarks": [],
                "error": str(exc)[:200],
            }
    return await _cached("energy", 3600, _go)


@app.get("/api/live/markets")
async def api_live_markets():
    fx = await api_live_fx()
    return {
        "status": "partial",
        "fx": fx,
        "notice": "المؤشرات والأسهم تتطلب مزوداً مرخصاً — المتاح حالياً أسعار الصرف الحقيقية",
        "indices": [],
    }


# ---------------------------------------------------------------------------
# الأزمات والممرات
# ---------------------------------------------------------------------------
CHOKEPOINTS = [
    {"id": "bab_mandeb", "name": "باب المندب", "lat": 12.58, "lon": 43.33,
     "desc": "الممر بين البحر الأحمر وخليج عدن — نقطة الاختناق الأهم لليمن",
     "daily_flow_mbd": 8.8, "width_km": 30},
    {"id": "red_sea", "name": "البحر الأحمر", "lat": 20.0, "lon": 38.5,
     "desc": "الممر بين أفريقيا وشبه الجزيرة العربية", "daily_flow_mbd": 8.8, "width_km": 300},
    {"id": "suez", "name": "قناة السويس", "lat": 30.5, "lon": 32.35,
     "desc": "الممر بين البحر الأحمر والبحر المتوسط", "daily_flow_mbd": 9.2, "width_km": 0.2},
    {"id": "hormuz", "name": "مضيق هرمز", "lat": 26.6, "lon": 56.5,
     "desc": "مخرج الخليج العربي — أهم ممر للنفط عالمياً", "daily_flow_mbd": 20.9, "width_km": 39},
    {"id": "gulf_aden", "name": "خليج عدن", "lat": 12.5, "lon": 47.5,
     "desc": "الممر الجنوبي لليمن", "daily_flow_mbd": 8.8, "width_km": 400},
    {"id": "arabian_sea", "name": "بحر العرب", "lat": 15.0, "lon": 60.0,
     "desc": "الممر الشرقي نحو المحيط الهندي", "daily_flow_mbd": 8.8, "width_km": 2400},
]

CRISES = [
    {"id": "yemen_conflict", "name": "النزاع اليمني", "region": "اليمن",
     "desc": "تطورات الصراع في اليمن وتأثيره على الملاحة الإقليمية", "status": "مستمر"},
    {"id": "red_sea_shipping", "name": "أمن الملاحة في البحر الأحمر", "region": "البحر الأحمر",
     "desc": "تهديدات الملاحة والهجمات على السفن", "status": "مستمر"},
    {"id": "gaza", "name": "الأزمة في غزة", "region": "الشرق الأوسط",
     "desc": "التطورات الإنسانية والعسكرية", "status": "مستمر"},
    {"id": "iran_nuclear", "name": "الملف النووي الإيراني", "region": "الشرق الأوسط",
     "desc": "المفاوضات والتفتيش والعقوبات", "status": "متابعة"},
    {"id": "sudan", "name": "النزاع السوداني", "region": "الشرق الأوسط",
     "desc": "الحرب الأهلية وأثرها على البحر الأحمر", "status": "مستمر"},
]


@app.get("/api/chokepoints")
def api_chokepoints():
    return {"count": len(CHOKEPOINTS), "chokepoints": CHOKEPOINTS}


@app.get("/api/crises")
def api_crises(db: Session = Depends(get_db)):
    out = []
    for c in CRISES:
        ev_count = db.scalar(select(func.count(Event.id)).where(Event.region == c["region"])) or 0
        news_count = db.scalar(select(func.count(NewsItem.id)).where(NewsItem.region == c["region"])) or 0
        out.append({**c, "events": ev_count, "news": news_count})
    return {"count": len(out), "crises": out}


# ---------------------------------------------------------------------------
# التنبيهات
# ---------------------------------------------------------------------------
@app.get("/api/alerts")
def api_alerts(db: Session = Depends(get_db)):
    rows = db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(100)).all()
    return {"count": len(rows), "alerts": [{
        "id": a.id, "title": a.title, "body": a.body, "region": a.region, "topic": a.topic,
        "severity": a.severity, "acknowledged": a.acknowledged,
        "acknowledged_by": a.acknowledged_by, "created_at": _iso(a.created_at),
    } for a in rows]}


@app.post("/api/alerts")
def api_alert_create(payload: AlertIn, request: Request, user: User = Depends(auth.require_role("analyst")),
                     db: Session = Depends(get_db)):
    a = Alert(**payload.model_dump())
    db.add(a)
    _audit(db, user.username, "alert_create", "alert", "", payload.title, request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": a.id}


@app.post("/api/alerts/{alert_id}/ack")
def api_alert_ack(alert_id: int, request: Request, user: User = Depends(auth.require_role("analyst")),
                  db: Session = Depends(get_db)):
    a = db.get(Alert, alert_id)
    if not a:
        raise HTTPException(status_code=404, detail="تنبيه غير موجود")
    a.acknowledged = True
    a.acknowledged_by = user.username
    _audit(db, user.username, "alert_ack", "alert", str(alert_id), "", request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — الأخبار
# ---------------------------------------------------------------------------
@app.get("/api/admin/news")
def admin_news(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst")),
               status: Optional[str] = None, q: Optional[str] = None,
               limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    stmt = select(NewsItem)
    if status:
        stmt = stmt.where(NewsItem.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(NewsItem.title.ilike(like), NewsItem.summary.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(NewsItem.received_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "news": [_news_dict(n) for n in rows]}


@app.post("/api/admin/news")
def admin_news_create(payload: NewsIn, request: Request, user: User = Depends(auth.require_role("editor")),
                      db: Session = Depends(get_db)):
    uh = hash_url(payload.url)
    if db.scalar(select(NewsItem.id).where(NewsItem.url_hash == uh)):
        raise HTTPException(status_code=409, detail="الخبر موجود مسبقاً (نفس الرابط)")
    n = NewsItem(
        title=payload.title, summary=payload.summary, url=payload.url, url_hash=uh,
        title_hash=hash_title(payload.title), source=payload.source, category=payload.category,
        region=payload.region, status=payload.status, verification=payload.verification,
        notes=payload.notes, published_at=src._parse_dt(payload.published_at),
    )
    db.add(n)
    _audit(db, user.username, "news_create", "news", "", payload.title, request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": n.id}


@app.patch("/api/admin/news/{news_id}")
def admin_news_update(news_id: int, payload: NewsUpdate, request: Request,
                      user: User = Depends(auth.require_role("editor")), db: Session = Depends(get_db)):
    n = db.get(NewsItem, news_id)
    if not n:
        raise HTTPException(status_code=404, detail="خبر غير موجود")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(n, k, v)
    if payload.status in ("reviewed", "approved", "rejected"):
        n.reviewed_by = user.username
        n.reviewed_at = utcnow()
    _audit(db, user.username, "news_update", "news", str(news_id), str(payload.model_dump(exclude_unset=True))[:500],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "news": _news_dict(n)}


@app.delete("/api/admin/news/{news_id}")
def admin_news_delete(news_id: int, request: Request, user: User = Depends(auth.require_role("admin")),
                      db: Session = Depends(get_db)):
    n = db.get(NewsItem, news_id)
    if not n:
        raise HTTPException(status_code=404, detail="خبر غير موجود")
    db.delete(n)
    _audit(db, user.username, "news_delete", "news", str(news_id), "", request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — الأحداث
# ---------------------------------------------------------------------------
@app.get("/api/admin/events")
def admin_events(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst")),
                 status: Optional[str] = None, q: Optional[str] = None,
                 limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)):
    stmt = select(Event)
    if status:
        stmt = stmt.where(Event.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Event.title.ilike(like), Event.summary.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Event.received_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "events": [_event_dict(e) for e in rows]}


@app.post("/api/admin/events")
def admin_event_create(payload: EventIn, request: Request, user: User = Depends(auth.require_role("editor")),
                       db: Session = Depends(get_db)):
    uh = hash_url(payload.url) if payload.url else None
    if uh and db.scalar(select(Event.id).where(Event.url_hash == uh)):
        raise HTTPException(status_code=409, detail="حدث موجود مسبقاً (نفس الرابط)")
    e = Event(
        title=payload.title, summary=payload.summary, category=payload.category,
        severity=payload.severity, lat=payload.lat, lon=payload.lon, country=payload.country,
        region=src.region_of(payload.lat, payload.lon), source=payload.source,
        source_url=payload.source_url, url=payload.url, url_hash=uh,
        published_at=src._parse_dt(payload.published_at), status=payload.status,
        verification=payload.verification, is_custom=True, created_by=user.username,
    )
    db.add(e)
    _audit(db, user.username, "event_create", "event", "", payload.title, request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": e.id}


@app.patch("/api/admin/events/{event_id}")
def admin_event_update(event_id: int, payload: EventUpdate, request: Request,
                       user: User = Depends(auth.require_role("editor")), db: Session = Depends(get_db)):
    e = db.get(Event, event_id)
    if not e:
        raise HTTPException(status_code=404, detail="حدث غير موجود")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(e, k, v)
    if "lat" in data or "lon" in data:
        e.region = src.region_of(e.lat, e.lon)
    _audit(db, user.username, "event_update", "event", str(event_id), str(data)[:500],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "event": _event_dict(e)}


@app.delete("/api/admin/events/{event_id}")
def admin_event_delete(event_id: int, request: Request, user: User = Depends(auth.require_role("admin")),
                       db: Session = Depends(get_db)):
    e = db.get(Event, event_id)
    if not e:
        raise HTTPException(status_code=404, detail="حدث غير موجود")
    db.delete(e)
    _audit(db, user.username, "event_delete", "event", str(event_id), "", request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — المصادر
# ---------------------------------------------------------------------------
@app.get("/api/admin/sources")
def admin_sources(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    rows = db.scalars(select(Source).order_by(Source.category, Source.name)).all()
    return {"count": len(rows), "sources": [_source_dict(s) for s in rows]}


@app.patch("/api/admin/sources/{key}")
def admin_source_update(key: str, payload: SourceUpdate, request: Request,
                        user: User = Depends(auth.require_role("admin")), db: Session = Depends(get_db)):
    s = db.scalar(select(Source).where(Source.key == key))
    if not s:
        raise HTTPException(status_code=404, detail="مصدر غير موجود")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    _audit(db, user.username, "source_update", "source", key, str(payload.model_dump(exclude_unset=True))[:500],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "source": _source_dict(s)}


@app.post("/api/admin/sources/{key}/ingest")
async def admin_source_ingest(key: str, request: Request, user: User = Depends(auth.require_role("editor")),
                              db: Session = Depends(get_db)):
    res = await ingest.ingest_source(db, key, force=True)
    _audit(db, user.username, "source_ingest", "source", key, str(res)[:500],
           request.client.host if request.client else "")
    db.commit()
    return res


@app.post("/api/admin/ingest-all")
async def admin_ingest_all(request: Request, user: User = Depends(auth.require_role("editor")),
                           db: Session = Depends(get_db)):
    res = await ingest.ingest_all(db)
    _audit(db, user.username, "ingest_all", "source", "", f"{len(res)} sources",
           request.client.host if request.client else "")
    db.commit()
    return {"results": res}


@app.get("/api/admin/source-blocks")
def admin_source_blocks(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    rows = db.scalars(select(SourceBlock).order_by(SourceBlock.created_at.desc())).all()
    return {"blocks": [{"id": b.id, "source_name": b.source_name, "reason": b.reason,
                        "created_by": b.created_by, "created_at": _iso(b.created_at)} for b in rows]}


@app.post("/api/admin/source-blocks")
def admin_source_block_create(payload: dict, request: Request, user: User = Depends(auth.require_role("admin")),
                              db: Session = Depends(get_db)):
    name = str(payload.get("source_name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="اسم المصدر مطلوب")
    b = SourceBlock(source_name=name[:128], reason=str(payload.get("reason", ""))[:256], created_by=user.username)
    db.add(b)
    _audit(db, user.username, "source_block", "source", name, b.reason,
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": b.id}


@app.delete("/api/admin/source-blocks/{block_id}")
def admin_source_block_delete(block_id: int, request: Request, user: User = Depends(auth.require_role("admin")),
                              db: Session = Depends(get_db)):
    b = db.get(SourceBlock, block_id)
    if not b:
        raise HTTPException(status_code=404, detail="حظر غير موجود")
    db.delete(b)
    _audit(db, user.username, "source_unblock", "source", str(block_id), "",
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — الطبقات
# ---------------------------------------------------------------------------
@app.get("/api/admin/layers")
def admin_layers(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    layers = _load_layers()
    states = {r.layer_id: r for r in db.scalars(select(LayerState)).all()}
    for l in layers:
        st = states.get(l["id"])
        l["enabled"] = st.enabled if st else True
        l["sort_order"] = st.sort_order if st else 0
    return {"count": len(layers), "layers": layers}


@app.patch("/api/admin/layers/{layer_id}")
def admin_layer_update(layer_id: str, payload: dict, request: Request,
                       user: User = Depends(auth.require_role("admin")), db: Session = Depends(get_db)):
    st = db.scalar(select(LayerState).where(LayerState.layer_id == layer_id))
    if not st:
        st = LayerState(layer_id=layer_id, enabled=True)
        db.add(st)
    if "enabled" in payload:
        st.enabled = bool(payload["enabled"])
    if "sort_order" in payload:
        st.sort_order = int(payload["sort_order"])
    st.updated_at = utcnow()
    _audit(db, user.username, "layer_update", "layer", layer_id, str(payload)[:300],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — الأشرطة الإخبارية
# ---------------------------------------------------------------------------
@app.get("/api/admin/ticker")
def admin_ticker(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    rows = db.scalars(select(TickerItem).order_by(TickerItem.created_at.desc())).all()
    return {"items": [{"id": t.id, "text": t.text, "channel": t.channel, "url": t.url,
                       "active": t.active, "created_by": t.created_by,
                       "created_at": _iso(t.created_at)} for t in rows]}


@app.post("/api/admin/ticker")
def admin_ticker_create(payload: TickerIn, request: Request, user: User = Depends(auth.require_role("editor")),
                        db: Session = Depends(get_db)):
    t = TickerItem(text=payload.text, channel=payload.channel, url=payload.url,
                   active=payload.active, created_by=user.username)
    db.add(t)
    _audit(db, user.username, "ticker_create", "ticker", "", payload.text[:200],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": t.id}


@app.delete("/api/admin/ticker/{item_id}")
def admin_ticker_delete(item_id: int, request: Request, user: User = Depends(auth.require_role("editor")),
                        db: Session = Depends(get_db)):
    t = db.get(TickerItem, item_id)
    if not t:
        raise HTTPException(status_code=404, detail="عنصر غير موجود")
    db.delete(t)
    _audit(db, user.username, "ticker_delete", "ticker", str(item_id), "",
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — مراجعة الإحداثيات
# ---------------------------------------------------------------------------
@app.get("/api/admin/coord-reviews")
def admin_coord_reviews(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    rows = db.scalars(select(CoordinateReview).order_by(CoordinateReview.created_at.desc()).limit(200)).all()
    return {"reviews": [{"id": r.id, "entity_type": r.entity_type, "entity_id": r.entity_id,
                         "lat": r.lat, "lon": r.lon, "status": r.status, "note": r.note,
                         "reviewed_by": r.reviewed_by, "created_at": _iso(r.created_at)} for r in rows]}


@app.post("/api/admin/coord-reviews")
def admin_coord_review_create(payload: CoordReviewIn, request: Request,
                              user: User = Depends(auth.require_role("analyst")), db: Session = Depends(get_db)):
    r = CoordinateReview(**payload.model_dump(), reviewed_by=user.username)
    db.add(r)
    _audit(db, user.username, "coord_review", payload.entity_type, str(payload.entity_id),
           f"{payload.lat},{payload.lon} {payload.status}", request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": r.id}


# ---------------------------------------------------------------------------
# الإدارة — المستخدمون
# ---------------------------------------------------------------------------
@app.get("/api/admin/users")
def admin_users(db: Session = Depends(get_db), user: User = Depends(auth.require_role("admin"))):
    rows = db.scalars(select(User).order_by(User.id)).all()
    return {"users": [{"id": u.id, "username": u.username, "role": u.role, "active": u.active,
                       "created_at": _iso(u.created_at), "last_login": _iso(u.last_login)} for u in rows]}


@app.post("/api/admin/users")
def admin_user_create(payload: UserIn, request: Request, user: User = Depends(auth.require_role("admin")),
                      db: Session = Depends(get_db)):
    if payload.role not in auth.ROLE_RANK:
        raise HTTPException(status_code=400, detail="دور غير صالح")
    if db.scalar(select(User.id).where(User.username == payload.username)):
        raise HTTPException(status_code=409, detail="اسم المستخدم موجود")
    u = User(username=payload.username, password_hash=hash_password(payload.password), role=payload.role)
    db.add(u)
    _audit(db, user.username, "user_create", "user", payload.username, payload.role,
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True, "id": u.id}


@app.patch("/api/admin/users/{user_id}")
def admin_user_update(user_id: int, payload: UserUpdate, request: Request,
                      user: User = Depends(auth.require_role("admin")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=404, detail="مستخدم غير موجود")
    data = payload.model_dump(exclude_unset=True)
    if "role" in data and data["role"] not in auth.ROLE_RANK:
        raise HTTPException(status_code=400, detail="دور غير صالح")
    if "password" in data:
        u.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        setattr(u, k, v)
    _audit(db, user.username, "user_update", "user", str(user_id), str(data)[:300],
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


@app.delete("/api/admin/users/{user_id}")
def admin_user_delete(user_id: int, request: Request, user: User = Depends(auth.require_role("admin")),
                      db: Session = Depends(get_db)):
    if user_id == user.id:
        raise HTTPException(status_code=400, detail="لا يمكن حذف حسابك الحالي")
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=404, detail="مستخدم غير موجود")
    db.delete(u)
    _audit(db, user.username, "user_delete", "user", str(user_id), "",
           request.client.host if request.client else "")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# الإدارة — سجل التدقيق والتشخيص
# ---------------------------------------------------------------------------
@app.get("/api/admin/audit")
def admin_audit(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst")),
                limit: int = Query(200, ge=1, le=1000)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return {"count": len(rows), "audit": [{"id": a.id, "actor": a.actor, "action": a.action,
                                           "entity": a.entity, "entity_id": a.entity_id,
                                           "detail": a.detail, "ip": a.ip,
                                           "created_at": _iso(a.created_at)} for a in rows]}


@app.get("/api/admin/ingest-runs")
def admin_ingest_runs(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst")),
                      limit: int = Query(100, ge=1, le=500)):
    rows = db.scalars(select(IngestRun).order_by(IngestRun.started_at.desc()).limit(limit)).all()
    return {"runs": [{"id": r.id, "source_key": r.source_key, "status": r.status,
                      "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
                      "fetched": r.fetched, "inserted": r.inserted, "duplicates": r.duplicates,
                      "geo": r.geo, "error": r.error} for r in rows]}


@app.get("/api/admin/system")
def admin_system(db: Session = Depends(get_db), user: User = Depends(auth.require_role("analyst"))):
    return {
        "version": APP_VERSION, "time": _iso(utcnow()),
        "database": "sqlite" if str(db.bind.url).startswith("sqlite") else "postgresql",
        "counts": {
            "events": db.scalar(select(func.count(Event.id))) or 0,
            "news": db.scalar(select(func.count(NewsItem.id))) or 0,
            "sources": db.scalar(select(func.count(Source.id))) or 0,
            "users": db.scalar(select(func.count(User.id))) or 0,
            "alerts": db.scalar(select(func.count(Alert.id))) or 0,
            "audit": db.scalar(select(func.count(AuditLog.id))) or 0,
        },
        "sources_by_status": dict(db.execute(
            select(Source.last_status, func.count(Source.id)).group_by(Source.last_status)
        ).all()),
    }


# ---------------------------------------------------------------------------
# توافق مع المسارات القديمة
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/api/geojson")
def api_geojson(db: Session = Depends(get_db)):
    rows = db.scalars(select(Event).where(Event.status != "rejected").limit(1000)).all()
    return {"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [e.lon, e.lat]},
        "properties": {"id": e.id, "title": e.title, "category": e.category,
                       "severity": e.severity, "source": e.source, "region": e.region},
    } for e in rows]}
