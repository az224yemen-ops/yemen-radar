import os, io, csv, secrets, asyncio, json, math, platform
from pathlib import Path
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, Depends, HTTPException, Request, Form, Header, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, ForeignKey, select, func, inspect, text, or_
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from itsdangerous import URLSafeSerializer
from dotenv import load_dotenv
import httpx
import websockets
import time
import re
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import feedparser
from app.data_fetchers import fetch_energy_indicators
from html import unescape, escape
from html.parser import HTMLParser
load_dotenv()

class HTMLTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)
    def get_text(self):
        return " ".join(self.parts)

def clean_html(value):
    parser = HTMLTextParser()
    parser.feed(unescape(value or ""))
    return " ".join(parser.get_text().split())

def is_arabic_headline(value):
    text_value = str(value or "")
    letters = [ch for ch in text_value if ch.isalpha()]
    arabic = sum(1 for ch in letters if "\u0600" <= ch <= "\u06ff")
    return arabic >= 4 and arabic / max(1, len(letters)) >= 0.25


ADMIN_USER = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASSWORD", "").strip()
# A random fallback prevents predictable signing keys; configure SECRET_KEY for stable sessions across restarts.
SECRET = os.getenv("SECRET_KEY") or secrets.token_urlsafe(48)
DB = os.getenv("DATABASE_URL", "sqlite:///./data/yemen_radar.db")
if DB.startswith("postgres://"):
    DB = DB.replace("postgres://", "postgresql://", 1)
engine = create_engine(DB, connect_args={"check_same_thread": False} if DB.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

# The QA lab must use a separate PostgreSQL login with SELECT-only grants.
# It deliberately fails closed when QA_DATABASE_URL is absent or invalid.
QA_DATABASE_URL = (os.getenv("QA_DATABASE_URL") or "").strip()
if QA_DATABASE_URL.startswith("postgres://"):
    QA_DATABASE_URL = QA_DATABASE_URL.replace("postgres://", "postgresql://", 1)
QA_ENGINE = (
    create_engine(QA_DATABASE_URL, pool_pre_ping=True)
    if QA_DATABASE_URL.startswith("postgresql://") else None
)
QASessionLocal = (
    sessionmaker(bind=QA_ENGINE, autoflush=False, autocommit=False)
    if QA_ENGINE is not None else None
)
Base = declarative_base()
signer = URLSafeSerializer(SECRET, salt="yr-session")
# Separate, fail-closed developer authentication. Never reuse the admin session.
DEVELOPER_USER = (os.getenv("DEVELOPER_USERNAME") or "").strip()
DEVELOPER_PASS = (os.getenv("DEVELOPER_PASSWORD") or "").strip()
DEVELOPER_SECRET = (os.getenv("DEVELOPER_SECRET") or "").strip()
developer_signer = (
    URLSafeSerializer(DEVELOPER_SECRET, salt="yr-developer-session")
    if DEVELOPER_SECRET else None
)
APP_STARTED_AT = datetime.now(timezone.utc)

class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    title = Column(String(500), nullable=False); summary = Column(Text, default="")
    category = Column(String(80), default="عام"); country = Column(String(120), default="")
    location = Column(String(250), default=""); latitude = Column(String(40), default=""); longitude = Column(String(40), default="")
    source_url = Column(Text, default=""); source_name = Column(String(250), default="")
    publisher_url = Column(Text, default=""); ingestion_source = Column(String(250), default="")
    published_at = Column(String(80), default=""); event_at = Column(String(80), default=""); ingested_at = Column(String(80), default="")
    source_updated_at = Column(String(80), default=""); published_date_basis = Column(String(30), default="published")
    publisher_article_url = Column(Text, default="")
    publisher_verified_published_at = Column(String(80), default="")
    publisher_verified_updated_at = Column(String(80), default="")
    publisher_date_checked_at = Column(String(80), default="")
    publisher_date_status = Column(String(40), default="not_checked")
    confidence = Column(String(40), default="غير محدد")
    status = Column(String(60), default="قيد المراجعة")
    workflow_status = Column(String(40), default="review")
    ticker_status = Column(String(40), default="hidden")
    ticker_channels = Column(Text, default='["breaking"]')
    ticker_published_at = Column(String(80), default="")
    review_notes = Column(Text, default="")
    reviewed_by = Column(String(120), default="")
    reviewed_at = Column(String(80), default="")
    risk_level = Column(String(20), default="low")
    created_at = Column(DateTime, default=datetime.utcnow)

class Source(Base):
    __tablename__ = "sources"
    id = Column(Integer, primary_key=True); name = Column(String(250), nullable=False); url = Column(Text, default="")
    source_type = Column(String(80), default="إعلام"); reliability = Column(String(40), default="غير مصنف")
    notes = Column(Text, default=""); created_at = Column(DateTime, default=datetime.utcnow)

class EventSource(Base):
    __tablename__ = "event_sources"
    id = Column(Integer, primary_key=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    source_name = Column(String(250), default="")
    source_url = Column(Text, default="")
    publisher_url = Column(Text, default="")
    ingestion_source = Column(String(250), default="")
    published_at = Column(String(80), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

class SourceBlock(Base):
    __tablename__ = "source_blocks"
    id = Column(Integer, primary_key=True)
    domain = Column(String(255), default="", index=True)
    source_name = Column(String(250), default="", index=True)
    reason = Column(Text, default="")
    created_by = Column(String(120), default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)

class Verification(Base):
    __tablename__ = "verifications"
    id = Column(Integer, primary_key=True)
    claim = Column(Text, nullable=False)
    verdict = Column(String(80), default="غير محسوم")
    evidence = Column(Text, default="")
    analyst = Column(String(120), default="admin")
    slug = Column(String(180), unique=True, index=True, default="")
    publication_status = Column(String(30), default="draft")
    confirmed_facts = Column(Text, default="")
    unverified_claims = Column(Text, default="")
    missing_evidence = Column(Text, default="")
    methodology = Column(Text, default="YR-FV v1.0")
    sources_json = Column(Text, default="[]")
    report = Column(Text, default="")
    reviewed_by = Column(String(120), default="")
    published_at = Column(String(80), default="")
    research_status = Column(String(30), default="not_started")
    research_log_json = Column(Text, default="[]")
    automated_generated = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class FactCheckRevision(Base):
    __tablename__ = "fact_check_revisions"
    id = Column(Integer, primary_key=True)
    verification_id = Column(Integer, nullable=False, index=True)
    actor = Column(String(120), default="")
    action = Column(String(80), default="update")
    snapshot_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


def save_fact_check_revision(s, row, actor, action):
    snapshot = {
        "claim": row.claim, "verdict": row.verdict, "confirmed_facts": row.confirmed_facts,
        "unverified_claims": row.unverified_claims, "missing_evidence": row.missing_evidence,
        "methodology": row.methodology, "sources_json": row.sources_json, "report": row.report,
        "publication_status": row.publication_status, "published_at": row.published_at,
    }
    s.add(FactCheckRevision(verification_id=row.id, actor=str(actor or ""), action=action,
                            snapshot_json=json.dumps(snapshot, ensure_ascii=False)))


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True); title = Column(String(300), nullable=False); details = Column(Text, default="")
    severity = Column(String(40), default="متوسطة"); acknowledged = Column(Boolean, default=False); created_at = Column(DateTime, default=datetime.utcnow)

class Assessment(Base):
    __tablename__ = "assessments"
    id = Column(Integer, primary_key=True)
    region = Column(String(160), nullable=False)
    title = Column(String(300), nullable=False)
    level = Column(String(40), default="متوسطة")
    status = Column(String(60), default="أولي")
    confidence = Column(String(40), default="منخفضة")
    evidence = Column(Text, nullable=False)
    source_urls = Column(Text, default="[]")
    assessed_at = Column(String(80), nullable=False)
    expires_at = Column(String(80), default="")
    analyst = Column(String(120), default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)

class MonitorSource(Base):
    __tablename__ = "monitor_sources"
    id = Column(Integer, primary_key=True)
    name = Column(String(250), nullable=False)
    kind = Column(String(40), nullable=False, default="news")
    url = Column(Text, nullable=False)
    description = Column(Text, default="")
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Audit(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True); action = Column(String(120)); details = Column(Text, default=""); created_at = Column(DateTime, default=datetime.utcnow)

class TickerItem(Base):
    __tablename__ = "ticker_items"
    id = Column(Integer, primary_key=True)
    channel = Column(String(30), nullable=False, index=True)
    headline = Column(String(400), nullable=False)
    value = Column(String(100), default="")
    change_text = Column(String(100), default="")
    source_name = Column(String(200), default="")
    source_url = Column(Text, default="")
    observed_at = Column(String(80), nullable=False)
    status = Column(String(20), default="active")
    created_by = Column(String(120), default="admin")
    created_at = Column(DateTime, default=datetime.utcnow)

class TickerSetting(Base):
    __tablename__ = "ticker_settings"
    channel = Column(String(30), primary_key=True)
    enabled = Column(Boolean, default=True, nullable=False)
    speed_seconds = Column(Integer, default=150, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow)

class TickerAutomationSetting(Base):
    __tablename__ = "ticker_automation_settings"
    channel = Column(String(30), primary_key=True)
    enabled = Column(Boolean, default=False, nullable=False)
    interval_minutes = Column(Integer, default=60, nullable=False)
    last_attempt_at = Column(String(80), default="")
    last_success_at = Column(String(80), default="")
    last_error = Column(Text, default="")
    last_items_count = Column(Integer, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow)

def initialize_schema(target_engine):
    """Explicitly create tables and apply the legacy additive schema updates.

    This function is intentionally not called during module import or app startup.
    Callers must pass the exact isolated/test engine explicitly; never invoke it
    from an application request, lifespan hook, or production startup path.
    """
    if target_engine.url.drivername.startswith("sqlite"):
        database_path = target_engine.url.database
        if database_path and database_path != ":memory:":
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(target_engine)
    # Additive updates preserve existing events, but are explicit because they
    # can change schema and legacy verification rows.
    with target_engine.begin() as conn:
        cols = {col['name'] for col in inspect(target_engine).get_columns('events')}
        additive_columns = {
            "event_at": "VARCHAR(80) DEFAULT ''",
            "source_updated_at": "VARCHAR(80) DEFAULT ''",
            "published_date_basis": "VARCHAR(30) DEFAULT 'published'",
            "publisher_article_url": "TEXT DEFAULT ''",
            "publisher_verified_published_at": "VARCHAR(80) DEFAULT ''",
            "publisher_verified_updated_at": "VARCHAR(80) DEFAULT ''",
            "publisher_date_checked_at": "VARCHAR(80) DEFAULT ''",
            "publisher_date_status": "VARCHAR(40) DEFAULT 'not_checked'",
            "ingested_at": "VARCHAR(80) DEFAULT ''",
            "workflow_status": "VARCHAR(40) NOT NULL DEFAULT 'review'",
            "ticker_status": "VARCHAR(40) NOT NULL DEFAULT 'hidden'",
            "ticker_channels": "TEXT DEFAULT '[\"breaking\"]'",
            "publisher_url": "TEXT DEFAULT ''",
            "ingestion_source": "VARCHAR(250) DEFAULT ''",
            "ticker_published_at": "VARCHAR(80) DEFAULT ''",
            "review_notes": "TEXT DEFAULT ''",
            "reviewed_by": "VARCHAR(120) DEFAULT ''",
            "reviewed_at": "VARCHAR(80) DEFAULT ''",
            "risk_level": "VARCHAR(20) DEFAULT 'low'",
        }
        for name, definition in additive_columns.items():
            if name not in cols:
                conn.execute(text(f"ALTER TABLE events ADD COLUMN {name} {definition}"))
        conn.execute(text("""
        CREATE TABLE IF NOT EXISTS event_sources (
            id INTEGER PRIMARY KEY,
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            source_name VARCHAR(250) DEFAULT '',
            source_url TEXT DEFAULT '',
            publisher_url TEXT DEFAULT '',
            ingestion_source VARCHAR(250) DEFAULT '',
            published_at VARCHAR(80) DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_event_sources_event_id ON event_sources (event_id)"))
        verification_cols = {col['name'] for col in inspect(target_engine).get_columns('verifications')}
        verification_additions = {
            "slug": "VARCHAR(180) DEFAULT ''",
            "publication_status": "VARCHAR(30) NOT NULL DEFAULT 'draft'",
            "confirmed_facts": "TEXT DEFAULT ''",
            "unverified_claims": "TEXT DEFAULT ''",
            "missing_evidence": "TEXT DEFAULT ''",
            "methodology": "VARCHAR(80) DEFAULT 'YR-FV v1.0'",
            "sources_json": "TEXT DEFAULT '[]'",
            "report": "TEXT DEFAULT ''",
            "reviewed_by": "VARCHAR(120) DEFAULT ''",
            "published_at": "VARCHAR(80) DEFAULT ''",
            "research_status": "VARCHAR(30) NOT NULL DEFAULT 'not_started'",
            "research_log_json": "TEXT DEFAULT '[]'",
            "automated_generated": "BOOLEAN NOT NULL DEFAULT FALSE",
        }
        for name, definition in verification_additions.items():
            if name not in verification_cols:
                conn.execute(text(f"ALTER TABLE verifications ADD COLUMN {name} {definition}"))
        # Give legacy verification rows stable public-safe identifiers before indexing.
        conn.execute(text("UPDATE verifications SET slug = 'yr-legacy-' || id WHERE slug IS NULL OR slug = ''"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_verifications_slug ON verifications (slug)"))


def get_db():
    s = SessionLocal()
    try: yield s
    finally: s.close()

def get_qa_db():
    if QASessionLocal is None:
        raise HTTPException(503, "مختبر RSS معطّل: يلزم إعداد QA_DATABASE_URL لاتصال PostgreSQL مستقل بصلاحية قراءة فقط")
    s = QASessionLocal()
    try:
        # Enforce read-only at the transaction level as defense in depth.
        s.execute(text("SET TRANSACTION READ ONLY"))
        privileges = s.execute(text("""
            SELECT
              r.rolsuper AS is_superuser,
              r.rolbypassrls AS bypasses_rls,
              has_table_privilege(current_user, 'events', 'SELECT') AS events_select,
              has_table_privilege(current_user, 'event_sources', 'SELECT') AS event_sources_select,
              has_table_privilege(current_user, 'source_blocks', 'SELECT') AS source_blocks_select,
              (has_table_privilege(current_user, 'events', 'INSERT')
               OR has_table_privilege(current_user, 'events', 'UPDATE')
               OR has_table_privilege(current_user, 'events', 'DELETE')
               OR has_table_privilege(current_user, 'event_sources', 'INSERT')
               OR has_table_privilege(current_user, 'event_sources', 'UPDATE')
               OR has_table_privilege(current_user, 'event_sources', 'DELETE')
               OR has_table_privilege(current_user, 'source_blocks', 'INSERT')
               OR has_table_privilege(current_user, 'source_blocks', 'UPDATE')
               OR has_table_privilege(current_user, 'source_blocks', 'DELETE')) AS has_write_access
            FROM pg_roles r WHERE r.rolname = current_user
        """)).mappings().one()
        required = ("events_select", "event_sources_select", "source_blocks_select")
        if (not all(privileges[key] for key in required)
                or privileges["has_write_access"]
                or privileges["is_superuser"]
                or privileges["bypasses_rls"]):
            raise HTTPException(503, "اتصال مختبر RSS غير مقبول: يلزم مستخدم غير إداري بصلاحية SELECT فقط على الجداول المطلوبة")
        yield s
    finally:
        s.close()

def admin(req: Request):
    token = req.cookies.get("yr_session")
    if not token: raise HTTPException(401, "يلزم تسجيل الدخول")
    try:
        d = signer.loads(token)
        if d.get("exp", 0) < datetime.now(timezone.utc).timestamp(): raise ValueError()
        return d["user"]
    except Exception: raise HTTPException(401, "انتهت الجلسة")

def log(s, action, details=""):
    s.add(Audit(action=action, details=details)); s.commit()

def obj(x, keys): return {k: getattr(x, k) for k in keys}

EVENT_KEYS = ["id","title","summary","category","country","location","latitude","longitude","source_url","source_name","publisher_url","ingestion_source","published_at","source_updated_at","published_date_basis","event_at","ingested_at","confidence","status","workflow_status","ticker_status","ticker_channels","ticker_published_at","review_notes","reviewed_by","reviewed_at","risk_level"]
PUBLIC_EVENT_KEYS = tuple(
    key for key in EVENT_KEYS
    if key not in {"ingestion_source", "review_notes", "reviewed_by", "reviewed_at"}
)
EVENT_EDITABLE_FIELDS = (
    "title", "summary", "category", "country", "location", "latitude", "longitude",
    "source_url", "source_name", "publisher_url", "published_at", "source_updated_at",
    "published_date_basis", "event_at", "confidence", "status", "risk_level",
)
EVENT_PROTECTED_FIELDS = frozenset(EVENT_KEYS) - {"id", *EVENT_EDITABLE_FIELDS}


def _validated_event_editorial_payload(data):
    if not isinstance(data, dict):
        raise HTTPException(422, "يجب إرسال كائن خبر صالح")
    unexpected = sorted(set(data) - set(EVENT_EDITABLE_FIELDS))
    if unexpected:
        raise HTTPException(
            422,
            "حقول غير قابلة للتعديل عبر هذا المسار: " + ", ".join(unexpected),
        )
    return {key: data[key] for key in EVENT_EDITABLE_FIELDS if key in data}


def _public_event_conditions():
    return (
        Event.workflow_status == "approved",
        Event.ticker_status == "published",
    )


def _ordinary_put_is_blocked(event):
    # Fail closed for approved rows and every row marked published, including
    # contradictory legacy combinations that are not currently public.
    return event.workflow_status == "approved" or event.ticker_status == "published"

app = FastAPI(title="Yemen Radar API", version="2.0")
# Public read-only API access for the standalone YOSIN Ar frontend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://yemen-radar-yosin-ar-live.onrender.com"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Accept", "Content-Type"],
)
@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="12" fill="#07111d"/><circle cx="32" cy="32" r="23" fill="none" stroke="#00d8ee" stroke-width="2"/><circle cx="32" cy="32" r="14" fill="none" stroke="#00d8ee" stroke-width="1.5" opacity=".8"/><path d="M32 32 51 17M32 8v48M8 32h48" stroke="#00d8ee" stroke-width="1.5" opacity=".75"/><circle cx="32" cy="32" r="4" fill="#ffb703"/></svg>"""
    return Response(content=svg, media_type="image/svg+xml")

app.mount("/static", StaticFiles(directory="app/static"), name="static")
# عنوان لوحة القيادة الرسمي هو الجذر. عنوان المعاينة القديم يعيد المستخدم إليه.
@app.get("/preview", include_in_schema=False)
@app.get("/preview/", include_in_schema=False)
@app.get("/preview/index.html", include_in_schema=False)
def preview_dashboard_redirect():
    return RedirectResponse("/", status_code=308)

# تبقى صفحات الأقسام وأصولها متاحة تحت /preview أثناء الانتقال.
app.mount("/preview", StaticFiles(directory="app/static/yosin-preview", html=True), name="yosin_preview")

@app.get("/sw.js", include_in_schema=False)
def service_worker():
    worker_path = Path("app/static/sw.js")
    if not worker_path.is_file():
        raise HTTPException(404, "ملف Service Worker غير موجود")
    return Response(
        content=worker_path.read_text(encoding="utf-8"),
        media_type="application/javascript",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


MOBILE_AGENTS = ("android","iphone","ipod","blackberry","windows phone","mobile","opera mini")

@app.get("/", response_class=HTMLResponse)
def home():
    # نقطة تشغيل التطبيق الرسمي: واجهة YOSIN Ar التشغيلية الكاملة (index-v3).
    # مجلد yosin-preview يبقى منفصلاً للمعاينة ولا يُستخدم كواجهة الإنتاج.
    page = Path("app/static/index-v3.html")
    if not page.is_file():
        raise HTTPException(500, "ملف تشغيل التطبيق الرسمي غير موجود")
    return HTMLResponse(
        content=page.read_text(encoding="utf8"),
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/legacy", response_class=HTMLResponse)
def legacy_home():
    legacy_path = Path("app/static/index-v3.html")
    if not legacy_path.is_file():
        raise HTTPException(404, "الواجهة السابقة غير موجودة")
    return HTMLResponse(
        content=legacy_path.read_text(encoding="utf8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}
    )

@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    no_cache = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0"
    }
    admin_v5_path = Path("app/static/admin-v5.html")
    if not admin_v5_path.is_file():
        raise HTTPException(500, "ملف لوحة الإدارة V5 غير موجود")
    return HTMLResponse(content=admin_v5_path.read_text(encoding="utf8"), headers=no_cache)

@app.post("/api/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if not ADMIN_PASS:
        raise HTTPException(503, "إعداد كلمة مرور الإدارة ADMIN_PASSWORD غير مكتمل على الخادم")
    if not secrets.compare_digest(username, ADMIN_USER) or not secrets.compare_digest(password, ADMIN_PASS):
        raise HTTPException(401, "بيانات الدخول غير صحيحة")
    tok = signer.dumps({"user": username, "exp": datetime.now(timezone.utc).timestamp() + 43200})
    
    r = RedirectResponse("/admin", 303)

    # حذف الكوكي القديم المحصور في /api
    r.delete_cookie("yr_session", path="/api")

    # إنشاء جلسة صالحة لجميع صفحات المنصة
    r.set_cookie(
        "yr_session",
        tok,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        max_age=43200,
        path="/"
    )
    return r


@app.post("/api/logout")
def logout():
    r = RedirectResponse("/admin", 303)
    r.delete_cookie("yr_session", path="/")
    r.delete_cookie("yr_session", path="/api")
    return r


@app.get("/api/me")
def me(u=Depends(admin)): return {"user": u}


# ===== Developer console: separate authentication + read-only diagnostics =====
def developer_admin(req: Request):
    if developer_signer is None or not DEVELOPER_USER or not DEVELOPER_PASS:
        raise HTTPException(503, "حساب المطوّر غير مهيأ على الخادم")
    token = req.cookies.get("yr_dev_session")
    if not token:
        raise HTTPException(401, "يلزم تسجيل دخول المطوّر")
    try:
        data = developer_signer.loads(token)
        if data.get("exp", 0) < datetime.now(timezone.utc).timestamp():
            raise ValueError("expired")
        if data.get("role") != "developer":
            raise ValueError("invalid role")
        return data.get("user", "developer")
    except Exception:
        raise HTTPException(401, "انتهت جلسة المطوّر")


@app.get("/developer", response_class=HTMLResponse)
def developer_page():
    path = Path("app/static/developer.html")
    if not path.is_file():
        raise HTTPException(500, "ملف لوحة المطوّر غير موجود")
    html = path.read_text(encoding="utf8")
    html = html.replace("__DEV_AUTH_READY__", "true" if developer_signer and DEVELOPER_USER and DEVELOPER_PASS else "false")
    return HTMLResponse(content=html, headers={
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    })


@app.post("/developer/login")
def developer_login(request: Request, username: str = Form(...), password: str = Form(...)):
    if developer_signer is None or not DEVELOPER_USER or not DEVELOPER_PASS:
        raise HTTPException(503, "أضف DEVELOPER_USERNAME وDEVELOPER_PASSWORD وDEVELOPER_SECRET في Render")
    if not secrets.compare_digest(username, DEVELOPER_USER) or not secrets.compare_digest(password, DEVELOPER_PASS):
        raise HTTPException(401, "بيانات دخول المطوّر غير صحيحة")
    token = developer_signer.dumps({
        "user": username,
        "role": "developer",
        "exp": datetime.now(timezone.utc).timestamp() + 3600,
    })
    response = RedirectResponse("/developer", 303)
    response.set_cookie(
        "yr_dev_session", token, httponly=True,
        secure=request.url.scheme == "https", samesite="strict",
        max_age=3600, path="/",
    )
    return response


@app.post("/developer/logout")
def developer_logout():
    response = RedirectResponse("/developer", 303)
    response.delete_cookie("yr_dev_session", path="/")
    return response


@app.get("/api/developer/me")
def developer_me(u=Depends(developer_admin)):
    return {"user": u, "role": "developer"}


@app.get("/api/developer/overview")
def developer_overview(s: Session = Depends(get_db), u=Depends(developer_admin)):
    db_status = "connected"
    db_error = None
    counts = {}
    try:
        s.execute(text("SELECT 1"))
        counts = {
            "events": s.scalar(select(func.count(Event.id))) or 0,
            # Keep the legacy source registry count separate from operational source metrics.
            "source_registry_records": s.scalar(select(func.count(Source.id))) or 0,
            "monitor_sources": s.scalar(select(func.count(MonitorSource.id))) or 0,
            "event_source_names": s.scalar(select(func.count(func.distinct(func.nullif(func.trim(EventSource.source_name), ""))))) or 0,
            "event_source_urls": s.scalar(select(func.count(func.distinct(func.nullif(func.trim(EventSource.source_url), ""))))) or 0,
            "alerts": s.scalar(select(func.count(Alert.id))) or 0,
            "audit_records": s.scalar(select(func.count(Audit.id))) or 0,
        }
    except Exception as exc:
        db_status = "error"
        db_error = type(exc).__name__
    try:
        pool_checked_out = engine.pool.checkedout()
    except Exception:
        pool_checked_out = None
    return {
        "product": "رادار اليمن | YOSIN Ar",
        "version": app.version,
        "python": platform.python_version(),
        "started_at": APP_STARTED_AT.isoformat(),
        "uptime_seconds": max(0, int((datetime.now(timezone.utc) - APP_STARTED_AT).total_seconds())),
        "database": {
            "status": db_status,
            "dialect": engine.dialect.name,
            "pool_checked_out": pool_checked_out,
            "error_type": db_error,
        },
        "counts": counts,
        "api_routes": len([route for route in app.routes if getattr(route, "path", None)]),
        "configuration": {
            "admin_password": bool(ADMIN_PASS),
            "stable_session_secret": bool(os.getenv("SECRET_KEY")),
            "qa_database_configured": bool(QA_DATABASE_URL),
            "developer_auth_configured": bool(developer_signer and DEVELOPER_USER and DEVELOPER_PASS),
        },
        "access": "read-only",
    }


# ===== قراءة عامة (تغذي واجهة YOSIN Ar) =====

# ===== قراءة عامة (تغذي واجهة YOSIN Ar) =====
@app.get("/api/dashboard")
def dashboard(s: Session = Depends(get_db)):
    # Public dashboard source metrics must reflect the operational registry,
    # not the legacy editorial Source table (which may legitimately be empty).
    monitor_sources = s.scalar(select(func.count(MonitorSource.id)).where(MonitorSource.active.is_(True))) or 0
    event_source_names = s.scalar(select(func.count(func.distinct(func.nullif(func.trim(EventSource.source_name), ""))))) or 0
    event_source_urls = s.scalar(select(func.count(func.distinct(func.nullif(func.trim(EventSource.source_url), ""))))) or 0
    public_events = select(Event).where(*_public_event_conditions())
    return {"events": s.scalar(select(func.count(Event.id)).where(*_public_event_conditions())) or 0,
            "sources": monitor_sources,
            "monitor_sources": monitor_sources,
            "event_source_names": event_source_names,
            "event_source_urls": event_source_urls,
            "verifications": s.scalar(select(func.count(Verification.id))) or 0,
            "alerts": s.scalar(select(func.count(Alert.id)).where(Alert.acknowledged == False)) or 0,
            "latest": [obj(x, PUBLIC_EVENT_KEYS) for x in s.scalars(public_events.order_by(Event.id.desc()).limit(10)).all()]}

# ===== Public orbital telemetry proxy (ISS) =====
_iss_cache = {"at": 0.0, "data": None}

@app.get("/api/orbital/iss")
async def orbital_iss():
    # Cache briefly to respect the upstream service's approximate 1 req/sec limit.
    now = time.monotonic()
    cached = _iss_cache.get("data")
    if cached and now - _iss_cache["at"] < 8:
        return cached
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            response = await client.get("https://api.wheretheiss.at/v1/satellites/25544")
            response.raise_for_status()
            data = response.json()
        required = ("latitude", "longitude", "altitude", "velocity", "timestamp")
        if not isinstance(data, dict) or any(k not in data for k in required):
            raise ValueError("Invalid ISS telemetry response")
        _iss_cache.update({"at": now, "data": data})
        return data
    except Exception:
        if cached:
            return dict(cached, stale=True)
        raise HTTPException(status_code=502, detail="ISS telemetry source temporarily unavailable")
# ===== Public Google News RSS proxy for the intelligence center =====
_google_news_cache = {}

@app.get("/api/public/google-news")
async def public_google_news(
    q: str,
    hl: str = "en-US",
    gl: str = "US",
    ceid: str = "US:en",
    limit: int = 8,
):
    query = (q or "").strip()[:500]
    if not query:
        raise HTTPException(400, "Google News query is required")
    limit = max(1, min(int(limit), 20))
    cache_key = (query, hl[:20], gl[:8], ceid[:20], limit)
    now = time.monotonic()
    cached = _google_news_cache.get(cache_key)
    if cached and now - cached["at"] < 180:
        return cached["payload"]
    feed_url = "https://news.google.com/rss/search?" + str(httpx.QueryParams({
        "q": query, "hl": hl[:20], "gl": gl[:8], "ceid": ceid[:20]
    }))
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True,
                                     headers={"User-Agent": "YOSIN-Ar-News-Radar/1.0"}) as client:
            response = await client.get(feed_url)
            response.raise_for_status()
        parsed = feedparser.parse(response.content)
        if getattr(parsed, "bozo", False) and not parsed.entries:
            raise ValueError("Google News RSS returned invalid XML")
        items = []
        for entry in parsed.entries[:limit]:
            source = getattr(entry, "source", {}) or {}
            items.append({
                "title": str(getattr(entry, "title", "") or ""),
                "link": str(getattr(entry, "link", "") or ""),
                "date": str(getattr(entry, "published", "") or ""),
                "src": str(source.get("title", "") if isinstance(source, dict) else "")[:200],
            })
        payload = {"items": items, "stale": False}
        _google_news_cache[cache_key] = {"at": now, "payload": payload}
        return payload
    except Exception as exc:
        if cached:
            return dict(cached["payload"], stale=True)
        raise HTTPException(502, "Google News RSS temporarily unavailable") from exc

# ===== Public Yahoo Finance chart proxy =====
_yahoo_chart_cache = {}

@app.get("/api/public/yahoo-chart")
async def public_yahoo_chart(symbol: str):
    symbol = (symbol or "").strip()[:24]
    if not symbol or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789^=.-" for ch in symbol):
        raise HTTPException(400, "Invalid Yahoo Finance symbol")
    now = time.monotonic()
    cached = _yahoo_chart_cache.get(symbol)
    if cached and now - cached["at"] < 300:
        return cached["payload"]
    last_error = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = "https://" + host + "/v8/finance/chart/" + quote(symbol, safe="^=.-") + "?interval=1d&range=1mo"
        try:
            async with httpx.AsyncClient(timeout=18.0, follow_redirects=True,
                                         headers={"User-Agent": "Mozilla/5.0 (compatible; YOSIN-Ar/1.0)"}) as client:
                response = await client.get(url)
                response.raise_for_status()
                payload = response.json()
            result = payload.get("chart", {}).get("result") or []
            if not result:
                raise ValueError("Yahoo Finance returned no chart data")
            _yahoo_chart_cache[symbol] = {"at": now, "payload": payload}
            return payload
        except Exception as exc:
            last_error = exc
    if cached:
        return cached["payload"]
    raise HTTPException(502, "Yahoo Finance temporarily unavailable") from last_error

# ===== Public aviation weather and GDELT DOC proxies =====
# Server-side requests avoid browser CORS restrictions. Short TTL caches reduce upstream load.
_public_metar_cache = {}
_public_gdelt_doc_cache = {}

@app.get("/api/public/metar")
async def public_metar():
    key = "yemen-fixed-stations"
    now = time.monotonic()
    cached = _public_metar_cache.get(key)
    if cached and now - cached["at"] < 180:
        return cached["payload"]
    params = {"ids": "OYSN,OYAA,OYRN,OYHD", "format": "json"}
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True,
                                     headers={"User-Agent": "YOSIN-Ar-Weather/1.0"}) as client:
            response = await client.get("https://aviationweather.gov/api/data/metar", params=params)
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("Unexpected METAR response")
        _public_metar_cache[key] = {"at": now, "payload": payload}
        return payload
    except Exception as exc:
        if cached:
            return cached["payload"]
        raise HTTPException(502, "Aviation weather temporarily unavailable") from exc

@app.get("/api/public/gdelt-doc")
async def public_gdelt_doc(q: str, maxrecords: int = 8, timespan: str = "7d"):
    query = (q or "").strip()[:300]
    if not query:
        raise HTTPException(400, "GDELT query is required")
    maxrecords = max(1, min(int(maxrecords), 20))
    if timespan not in ("24h", "7d", "30d"):
        raise HTTPException(400, "Invalid GDELT timespan")
    key = (query, maxrecords, timespan)
    now = time.monotonic()
    cached = _public_gdelt_doc_cache.get(key)
    if cached and now - cached["at"] < 180:
        return cached["payload"]
    params = {"query": query, "mode": "ArtList", "format": "json",
              "maxrecords": maxrecords, "timespan": timespan}
    try:
        async with httpx.AsyncClient(timeout=16.0, follow_redirects=True,
                                     headers={"User-Agent": "YOSIN-Ar-Intelligence/1.0"}) as client:
            response = await client.get("https://api.gdeltproject.org/api/v2/doc/doc", params=params)
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Unexpected GDELT response")
        _public_gdelt_doc_cache[key] = {"at": now, "payload": payload}
        return payload
    except Exception as exc:
        if cached:
            return cached["payload"]
        raise HTTPException(502, "GDELT document feed temporarily unavailable") from exc

# ===== Public GDELT timeline proxy for intelligence indicators =====
_gdelt_timeline_cache = {}

@app.get("/api/public/gdelt-timeline")
async def public_gdelt_timeline(q: str, mode: str = "timelinevol", timespan: str = "7d"):
    query = (q or "").strip()[:500]
    if not query or mode not in ("timelinevol", "timelinetone"):
        raise HTTPException(400, "Invalid GDELT timeline request")
    if timespan not in ("7d", "30d"):
        raise HTTPException(400, "Invalid GDELT timespan")
    key = (query, mode, timespan)
    now = time.monotonic()
    cached = _gdelt_timeline_cache.get(key)
    if cached and now - cached["at"] < 300:
        return cached["payload"]
    params = {"query": query, "mode": mode, "format": "json", "timespan": timespan}
    try:
        async with httpx.AsyncClient(timeout=18.0, follow_redirects=True,
                                     headers={"User-Agent": "YOSIN-Ar-Intelligence/1.0"}) as client:
            response = await client.get("https://api.gdeltproject.org/api/v2/doc/doc", params=params)
            response.raise_for_status()
            payload = response.json()
        _gdelt_timeline_cache[key] = {"at": now, "payload": payload}
        return payload
    except Exception as exc:
        if cached:
            return cached["payload"]
        raise HTTPException(502, "GDELT timeline temporarily unavailable") from exc

@app.get("/api/events")
def events(q: str = "", s: Session = Depends(get_db)):
    rows = s.scalars(
        select(Event).where(*_public_event_conditions())
        .order_by(Event.id.desc()).limit(1000)
    ).all()
    if q: rows = [x for x in rows if q.lower() in (x.title + " " + x.summary + " " + x.country + " " + x.location).lower()]
    return [obj(x, PUBLIC_EVENT_KEYS) for x in rows]

@app.get("/api/public/news")
def public_news(limit: int = 30, category: str = "", region: str = "", lang: str = "ar",
                s: Session = Depends(get_db)):
    # Public newsroom: editor-approved and ticker-published records only.
    limit = max(1, min(int(limit), 100))
    stmt = select(Event).where(*_public_event_conditions())
    if category:
        stmt = stmt.where(Event.category == category)
    rows = s.scalars(stmt.order_by(Event.id.desc()).limit(2000)).all()
    if region == "yemen":
        rows = [x for x in rows if is_yemen_regionally_relevant(x.title, x.summary)]
    elif region == "redsea":
        redsea_terms = ("البحر الأحمر", "باب المندب", "خليج عدن", "الحديدة", "red sea", "bab el-mandeb", "bab al-mandab", "gulf of aden", "hodeidah")
        rows = [x for x in rows if any(term in ((x.title or "") + " " + (x.summary or "") + " " + (x.location or "")).casefold() for term in redsea_terms)]
    if lang == "ar":
        rows = [x for x in rows if is_arabic_headline(x.title)]
    elif lang == "en":
        rows = [x for x in rows if not is_arabic_headline(x.title)]
    rows.sort(key=lambda x: (
        parse_news_datetime(x.published_at or x.event_at) or datetime.min.replace(tzinfo=timezone.utc),
        x.id
    ), reverse=True)
    return [obj(x, PUBLIC_EVENT_KEYS) for x in rows[:limit]]


@app.get("/api/public/alerts")
def public_alerts(s: Session = Depends(get_db)):
    rows = s.scalars(select(Alert).where(Alert.acknowledged.is_(False))
                     .order_by(Alert.created_at.desc()).limit(20)).all()
    return [obj(x, ["id", "title", "details", "severity", "created_at"]) for x in rows]


@app.get("/api/public/assessments")
def public_assessments(s: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = s.scalars(select(Assessment).where(Assessment.status == "مدعوم بالأدلة")
                     .order_by(Assessment.assessed_at.desc(), Assessment.id.desc()).limit(30)).all()
    result = []
    for row in rows:
        try:
            expiry = datetime.fromisoformat((row.expires_at or "").replace("Z", "+00:00")) if row.expires_at else None
            if expiry and expiry.tzinfo is None: expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry and expiry < now: continue
        except ValueError:
            continue
        item = obj(row, ["id", "region", "title", "level", "status", "confidence", "evidence", "assessed_at", "expires_at", "analyst"])
        try: item["source_urls"] = json.loads(row.source_urls or "[]")
        except (TypeError, ValueError): item["source_urls"] = []
        result.append(item)
    return result


@app.get("/api/public/verifications")
def public_verifications(s: Session = Depends(get_db)):
    rows = s.scalars(select(Verification).where(Verification.publication_status == "published")
                     .order_by(Verification.published_at.desc(), Verification.id.desc()).limit(20)).all()
    return [obj(x, ["id", "claim", "verdict", "report", "published_at", "slug", "methodology"]) for x in rows]


@app.get("/api/public/monitor-sources")
def public_monitor_sources(s: Session = Depends(get_db)):
    rows = s.scalars(select(MonitorSource).where(MonitorSource.active.is_(True))
                     .order_by(MonitorSource.kind, MonitorSource.name).limit(100)).all()
    return [obj(x, ["id", "name", "kind", "url", "description", "active"]) for x in rows]


@app.get("/api/public/sources")
def public_sources(s: Session = Depends(get_db)):
    rows = s.scalars(select(Source).order_by(Source.name).limit(1000)).all()
    return [obj(x, ["id", "name", "url", "source_type", "reliability", "notes"]) for x in rows]


@app.get("/api/ticker/settings")
def public_ticker_settings(s: Session = Depends(get_db)):
    defaults = {"breaking": {"enabled": True, "speed_seconds": 150},
                "field": {"enabled": True, "speed_seconds": 150},
                "political_economic": {"enabled": True, "speed_seconds": 150}}
    for section in ["yemen","redsea","security","politics","economy","humanitarian","alerts","assessments","verification"]:
        defaults["box_" + section] = {"enabled": True, "speed_seconds": 150}
    for channel, row in defaults.items():
        setting = s.get(TickerSetting, channel)
        if setting:
            row["enabled"] = setting.enabled
            row["speed_seconds"] = max(60, min(300, setting.speed_seconds))
    return defaults

@app.get("/api/admin/ticker/settings")
def admin_ticker_settings(s: Session = Depends(get_db), u=Depends(admin)):
    return public_ticker_settings(s)

@app.put("/api/admin/ticker/settings")
def update_ticker_settings(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    for channel in ("breaking", "field", "political_economic", "box_yemen", "box_redsea", "box_security", "box_politics", "box_economy", "box_humanitarian", "box_alerts", "box_assessments", "box_verification"):
        values = d.get(channel)
        if not isinstance(values, dict): continue
        speed = values.get("speed_seconds", 150)
        if not isinstance(speed, int) or speed < 60 or speed > 300:
            raise HTTPException(400, "سرعة الشريط يجب أن تكون بين 60 و300 ثانية")
        row = s.get(TickerSetting, channel)
        if not row:
            row = TickerSetting(channel=channel); s.add(row)
        row.enabled = bool(values.get("enabled", True))
        row.speed_seconds = speed
        row.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    s.commit()
    log(s, "تحديث إعدادات الأشرطة", str(u))
    return public_ticker_settings(s)

AUTO_TICKER_CHANNELS = ("energy", "prediction")
AUTO_TICKER_LOCK = asyncio.Lock()
AUTO_TICKER_KEYWORDS = (
    "yemen", "houthi", "iran", "israel", "gaza", "palestine", "ukraine",
    "russia", "war", "ceasefire", "red sea", "hormuz", "saudi", "middle east",
    "syria", "lebanon", "iraq", "sudan", "oil", "crude"
)

def ensure_auto_ticker_settings(s: Session):
    changed = False
    for channel in AUTO_TICKER_CHANNELS:
        if s.get(TickerAutomationSetting, channel) is None:
            s.add(TickerAutomationSetting(channel=channel, enabled=False, interval_minutes=60))
            changed = True
    if changed:
        s.commit()
    return {x.channel: x for x in s.scalars(select(TickerAutomationSetting)).all() if x.channel in AUTO_TICKER_CHANNELS}

def _auto_ticker_time(value):
    try:
        dt = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError):
        return None

async def fetch_auto_energy_items(client: httpx.AsyncClient):
    api_key = os.getenv("EIA_API_KEY", "").strip()
    eia_error = ""
    if api_key:
        params = [
            ("api_key", api_key),
            ("frequency", "daily"),
            ("data[0]", "value"),
            ("facets[series][]", "RBRTE"),
            ("facets[series][]", "RWTC"),
            ("sort[0][column]", "period"),
            ("sort[0][direction]", "desc"),
            ("length", "10"),
        ]
        try:
            response = await client.get("https://api.eia.gov/v2/petroleum/pri/spt/data/", params=params)
            if response.status_code >= 400:
                raise ValueError("EIA API أعاد HTTP " + str(response.status_code))
            payload = response.json()
            if payload.get("error"):
                error = payload.get("error")
                if isinstance(error, dict):
                    error = error.get("message") or error.get("code") or "خطأ غير محدد"
                raise ValueError("EIA API: " + str(error)[:250])
            rows = ((payload.get("response") or {}).get("data") or [])
            if not isinstance(rows, list) or not rows:
                raise ValueError("EIA API لم يُرجع بيانات أسعار يومية لبرنت وغرب تكساس")
            series_config = {
                "RBRTE": ("خام برنت", "Brent crude", "https://www.eia.gov/dnav/pet/hist/RBRTED.htm"),
                "RWTC": ("خام غرب تكساس", "WTI crude", "https://www.eia.gov/dnav/pet/hist/RWTC D.htm".replace(" ", "")),
            }
            grouped = {key: [] for key in series_config}
            for row in rows:
                code = str(row.get("series") or "")
                if code not in grouped:
                    continue
                try:
                    value = float(row.get("value"))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(value):
                    grouped[code].append((str(row.get("period") or ""), value))
            items = []
            for code, (label, english, source_url) in series_config.items():
                observations = sorted(set(grouped[code]), key=lambda pair: pair[0], reverse=True)
                if not observations:
                    raise ValueError("EIA API لم يُرجع سعراً صالحاً للسلسلة " + code)
                period, price = observations[0]
                previous = observations[1][1] if len(observations) > 1 else None
                change = ((price - previous) / previous * 100) if previous not in (None, 0) else None
                items.append({
                    "channel": "energy",
                    "headline": label + " (" + english + ")",
                    "value": f"{price:,.2f} USD/برميل",
                    "change_text": (f"{change:+.2f}% مقارنة بالقراءة السابقة" if change is not None else "التغير غير متاح"),
                    "source_name": "U.S. Energy Information Administration (EIA) · السعر الفوري اليومي",
                    "source_url": source_url,
                    "observed_at": period + "T00:00:00+00:00"
                })
            return items
        except Exception as exc:
            eia_error = str(exc)[:180]
    else:
        eia_error = "مفتاح EIA_API_KEY غير مضبوط"

    # Yahoo Finance is a fallback only; it is never used when EIA succeeds.
    try:
        yahoo_data = await asyncio.to_thread(fetch_energy_indicators)
    except Exception as exc:
        raise ValueError("تعذر EIA (" + (eia_error or "خطأ غير محدد") + ") وتعذر مصدر Yahoo Finance: " + str(exc)[:180])
    indicators = yahoo_data.get("indicators") if isinstance(yahoo_data, dict) else None
    if not isinstance(indicators, list) or not indicators:
        raise ValueError("تعذر EIA (" + (eia_error or "خطأ غير محدد") + ")؛ Yahoo Finance لم يُرجع مؤشرات صالحة")
    units = {
        "BZ=F": "USD/برميل", "CL=F": "USD/برميل",
        "NG=F": "USD/MMBtu", "HO=F": "USD/غالون",
        "URA": "USD/سهم", "XLE": "USD/سهم",
    }
    items = []
    for indicator in indicators:
        symbol = str(indicator.get("symbol") or "")
        try:
            price = float(indicator.get("price"))
            change = float(indicator.get("change_pct"))
        except (TypeError, ValueError):
            continue
        items.append({
            "channel": "energy",
            "headline": str(indicator.get("name") or symbol)[:400],
            "value": f"{price:,.2f} {units.get(symbol, 'USD')}",
            "change_text": f"{change:+.2f}% مقارنة بالإغلاق السابق · بيانات يومية",
            "source_name": "Yahoo Finance · مصدر احتياطي بعد تعذر EIA (" + (eia_error or "غير متاح")[:100] + ")",
            "source_url": "https://finance.yahoo.com/quote/" + symbol.replace("=", "%3D") + "/",
            "observed_at": str(indicator.get("observed_at") or utc_stamp())
        })
    if not items:
        raise ValueError("تعذر EIA وYahoo Finance لم يُرجع أسعاراً صالحة")
    return items

def _json_array_field(value):
    if isinstance(value, list): return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            return []
    return []

async def fetch_auto_prediction_items(client: httpx.AsyncClient):
    url = "https://gamma-api.polymarket.com/events"
    response = await client.get(url, params={"active": "true", "closed": "false", "order": "volume24hr", "ascending": "false", "limit": 100})
    response.raise_for_status()
    events = response.json()
    if not isinstance(events, list):
        raise ValueError("استجابة Polymarket غير متوقعة")
    candidates = []
    for event in events:
        event_title = str(event.get("title") or "")
        event_slug = str(event.get("slug") or "")
        for market in event.get("markets") or []:
            question = str(market.get("question") or event_title).strip()
            searchable = (question + " " + event_title).casefold()
            if not any(term in searchable for term in AUTO_TICKER_KEYWORDS):
                continue
            outcomes = _json_array_field(market.get("outcomes"))
            prices = _json_array_field(market.get("outcomePrices"))
            yes_index = next((i for i, outcome in enumerate(outcomes) if str(outcome).casefold() in ("yes", "نعم")), 0)
            if yes_index >= len(prices):
                continue
            try: probability = float(prices[yes_index]) * 100
            except (TypeError, ValueError): continue
            if not 0 <= probability <= 100: continue
            slug = str(market.get("slug") or event_slug)
            link = "https://polymarket.com/event/" + slug if slug else "https://polymarket.com"
            volume = float(market.get("volumeNum") or market.get("volume") or 0)
            candidates.append((volume, {
                "channel": "prediction", "headline": question[:400],
                "value": f"{probability:.1f}% (نعم)",
                "change_text": "احتمال ضمن سوق تنبؤ؛ ليس حقيقة مؤكدة",
                "source_name": "Polymarket · Gamma API",
                "source_url": link, "observed_at": utc_stamp()
            }))
    candidates.sort(key=lambda item: item[0], reverse=True)
    unique, seen = [], set()
    for _, item in candidates:
        key = item["headline"].casefold()
        if key in seen: continue
        seen.add(key); unique.append(item)
        if len(unique) >= 8: break
    if not unique:
        raise ValueError("لم يُعثر على أسواق تنبؤ جيوسياسية نشطة مطابقة؛ تم الإبقاء على آخر بيانات منشورة")
    return unique

AUTO_TICKER_RATE_LIMIT_COOLDOWN_SECONDS = 15 * 60

async def run_auto_ticker_channel(channel: str):
    if channel not in AUTO_TICKER_CHANNELS:
        raise HTTPException(400, "قناة التحديث غير صالحة")
    async with AUTO_TICKER_LOCK:
        db = SessionLocal()
        try:
            settings = ensure_auto_ticker_settings(db)
            setting = settings[channel]
            previous_attempt = _auto_ticker_time(setting.last_attempt_at)
            if "429" in str(setting.last_error or "") and previous_attempt:
                remaining = AUTO_TICKER_RATE_LIMIT_COOLDOWN_SECONDS - (datetime.now(timezone.utc) - previous_attempt).total_seconds()
                if remaining > 0:
                    return {
                        "channel": channel, "ok": False, "cooldown": True, "items": 0,
                        "last_attempt_at": setting.last_attempt_at,
                        "last_success_at": setting.last_success_at,
                        "error": "المصدر فرض حدّ الطلبات (HTTP 429). أوقفنا إعادة المحاولة مؤقتاً لتجنب زيادة الحظر؛ أعد المحاولة بعد " + str(max(1, int(remaining // 60) + 1)) + " دقيقة."
                    }
            setting.last_attempt_at = utc_stamp()
            setting.last_error = ""
            db.commit()
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(18.0), headers={"User-Agent": "Mozilla/5.0 (compatible; YemenRadar/1.0)", "Accept": "application/json"}) as client:
                    items = await (fetch_auto_energy_items(client) if channel == "energy" else fetch_auto_prediction_items(client))
                if not items:
                    raise ValueError("المصدر لم يُرجع عناصر قابلة للنشر")
                db.query(TickerItem).filter(TickerItem.channel == channel, TickerItem.created_by == "auto-market-feed").delete(synchronize_session=False)
                for item in items:
                    db.add(TickerItem(**item, status="active", created_by="auto-market-feed"))
                setting.last_success_at = utc_stamp()
                setting.last_error = ""
                setting.last_items_count = len(items)
                setting.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                db.commit()
                log(db, "تحديث تلقائي لشريط الأسواق", channel + " · " + str(len(items)) + " عنصر")
                return {"channel": channel, "ok": True, "items": len(items), "last_attempt_at": setting.last_attempt_at, "last_success_at": setting.last_success_at, "error": ""}
            except Exception as exc:
                db.rollback()
                setting = db.get(TickerAutomationSetting, channel)
                if setting:
                    setting.last_error = str(exc)[:500]
                    setting.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                    db.commit()
                return {"channel": channel, "ok": False, "items": 0, "last_attempt_at": setting.last_attempt_at if setting else "", "last_success_at": setting.last_success_at if setting else "", "error": str(exc)[:500]}
        finally:
            db.close()

@app.get("/api/admin/ticker/auto")
def get_auto_ticker_settings(s: Session = Depends(get_db), u=Depends(admin)):
    settings = ensure_auto_ticker_settings(s)
    return {k: {"enabled": v.enabled, "interval_minutes": v.interval_minutes, "last_attempt_at": v.last_attempt_at, "last_success_at": v.last_success_at, "last_error": v.last_error, "last_items_count": v.last_items_count} for k, v in settings.items()}

@app.put("/api/admin/ticker/auto")
def put_auto_ticker_settings(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    settings = ensure_auto_ticker_settings(s)
    channels = d.get("channels") if isinstance(d.get("channels"), dict) else {}
    for channel in AUTO_TICKER_CHANNELS:
        values = channels.get(channel) or {}
        interval = int(values.get("interval_minutes", settings[channel].interval_minutes))
        if interval not in (15, 30, 60, 120, 240):
            raise HTTPException(400, "الفاصل الزمني يجب أن يكون 15 أو 30 أو 60 أو 120 أو 240 دقيقة")
        settings[channel].enabled = bool(values.get("enabled", False))
        settings[channel].interval_minutes = interval
        settings[channel].updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    s.commit()
    log(s, "تحديث إعدادات التحديث التلقائي للأشرطة", str(u))
    return get_auto_ticker_settings(s, u)

@app.post("/api/admin/ticker/auto/run")
async def run_auto_ticker_now(d: dict, u=Depends(admin)):
    channel = str(d.get("channel") or "").strip().lower()
    if channel in AUTO_TICKER_CHANNELS:
        return await run_auto_ticker_channel(channel)
    if channel not in ("", "all"):
        raise HTTPException(400, "قناة التحديث غير صالحة")
    results = []
    for item in AUTO_TICKER_CHANNELS:
        results.append(await run_auto_ticker_channel(item))
    return {"results": results, "ok": all(x["ok"] for x in results)}

async def auto_market_ticker_loop():
    await asyncio.sleep(30)
    while True:
        db = SessionLocal()
        due = []
        try:
            settings = ensure_auto_ticker_settings(db)
            now = datetime.now(timezone.utc)
            for channel, setting in settings.items():
                if not setting.enabled: continue
                last = _auto_ticker_time(setting.last_attempt_at)
                if last is None or (now - last).total_seconds() >= setting.interval_minutes * 60:
                    due.append(channel)
        except Exception as exc:
            print("AUTO MARKET TICKER SETTINGS ERROR:", repr(exc))
        finally:
            db.close()
        for channel in due:
            try:
                await run_auto_ticker_channel(channel)
            except Exception as exc:
                print("AUTO MARKET TICKER ERROR:", channel, repr(exc))
        await asyncio.sleep(60)

@app.get("/api/ticker/markets")
def public_market_ticker(s: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = s.scalars(select(TickerItem).where(TickerItem.status == "active").order_by(TickerItem.observed_at.desc(), TickerItem.id.desc()).limit(80)).all()
    result = {"energy": [], "prediction": []}
    for row in rows:
        if row.channel not in result: continue
        try:
            observed = datetime.fromisoformat((row.observed_at or "").replace("Z", "+00:00"))
            if observed.tzinfo is None: observed = observed.replace(tzinfo=timezone.utc)
            if (now - observed).total_seconds() > 86400: continue
        except ValueError:
            continue
        result[row.channel].append({"id": row.id, "headline": row.headline, "value": row.value,
            "change_text": row.change_text, "source_name": row.source_name, "source_url": row.source_url,
            "observed_at": row.observed_at})
    return result

@app.get("/api/admin/ticker")
def admin_ticker(s: Session = Depends(get_db), u=Depends(admin)):
    rows = s.scalars(select(TickerItem).order_by(TickerItem.id.desc()).limit(200)).all()
    return [obj(x, ["id", "channel", "headline", "value", "change_text", "source_name", "source_url", "observed_at", "status", "created_by"]) for x in rows]

@app.post("/api/admin/ticker")
def create_ticker_item(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    channel = str(d.get("channel") or "").strip().lower()
    headline = str(d.get("headline") or "").strip()
    source_url = str(d.get("source_url") or "").strip()
    source_name = str(d.get("source_name") or "").strip()
    if channel not in ("energy", "prediction"):
        raise HTTPException(400, "نوع الشريط غير صالح")
    if len(headline) < 3 or len(headline) > 400:
        raise HTTPException(400, "العنوان مطلوب وبحد أقصى 400 حرف")
    if not source_name or not source_url.startswith(("https://", "http://")):
        raise HTTPException(400, "اسم المصدر ورابطه مطلوبان")
    observed_at = str(d.get("observed_at") or utc_stamp()).strip()
    try:
        datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "تاريخ الرصد غير صالح")
    row = TickerItem(channel=channel, headline=headline, value=str(d.get("value") or "")[:100],
        change_text=str(d.get("change_text") or "")[:100], source_name=source_name[:200],
        source_url=source_url[:2000], observed_at=observed_at, status="active", created_by=str(u)[:120])
    s.add(row); s.commit(); s.refresh(row)
    log(s, "نشر تحديث شريط الأسواق", f"{channel} · {headline[:120]} · {u}")
    return obj(row, ["id", "channel", "headline", "value", "change_text", "source_name", "source_url", "observed_at", "status", "created_by"])

@app.delete("/api/admin/ticker/{item_id}")
def delete_ticker_item(item_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(TickerItem, item_id)
    if not row: raise HTTPException(404, "عنصر الشريط غير موجود")
    s.delete(row); s.commit()
    log(s, "حذف تحديث شريط الأسواق", f"#{item_id} · {u}")
    return {"ok": True}

def valid_event_coordinates(event):
    try:
        lat = float(str(event.latitude or "").strip())
        lon = float(str(event.longitude or "").strip())
        return -90 <= lat <= 90 and -180 <= lon <= 180
    except (TypeError, ValueError):
        return False


def regional_priority_score(title, summary=""):
    value = (str(title or "") + " " + str(summary or "")).casefold()
    if any(term in value for term in ("yemen", "yemeni", "houthi", "houthis", "اليمن", "الحوث", "صنعاء", "عدن", "الحديدة", "مأرب")):
        return 5
    if any(term in value for term in ("red sea", "bab el-mandeb", "bab al-mandab", "gulf of aden", "البحر الأحمر", "باب المندب", "خليج عدن")):
        return 4
    if any(term in value for term in ("persian gulf", "arabian gulf", "strait of hormuz", "الخليج العربي", "الخليج الفارسي", "مضيق هرمز")):
        return 3
    if any(term in value for term in ("middle east", "الشرق الأوسط", "السعودية", "إيران", "غزة", "مصر", "السودان", "إريتريا", "جيبوتي", "عمان", "الإمارات")):
        return 2
    return 1


@app.get("/api/ticker/breaking")
def public_breaking_ticker(s: Session = Depends(get_db)):
    return public_ticker_channel("breaking", s)

@app.get("/api/admin/workflow")
def admin_workflow(
    page: int | None = None, page_size: int = 50, q: str = "",
    status: str = "", ticker: str = "", source: str = "", age_minutes: int = 0,
    s: Session = Depends(get_db), u=Depends(admin)
):
    # Backward compatibility: callers without page params still receive a list.
    stmt = select(Event)
    filters = []
    term = str(q or "").strip().casefold()
    if term:
        like = "%" + term + "%"
        filters.append(or_(func.lower(Event.title).like(like), func.lower(Event.summary).like(like),
            func.lower(Event.location).like(like), func.lower(Event.country).like(like),
            func.lower(Event.source_name).like(like), func.lower(Event.source_url).like(like),
            func.lower(Event.publisher_url).like(like)))
    if status: filters.append(Event.workflow_status == status)
    if ticker: filters.append(Event.ticker_status == ticker)
    source_term = str(source or "").strip().casefold()
    if source_term:
        source_like = "%" + source_term + "%"
        filters.append(or_(func.lower(Event.source_name).like(source_like), func.lower(Event.source_url).like(source_like),
            func.lower(Event.publisher_url).like(source_like)))
    if age_minutes:
        age_minutes = max(1, min(int(age_minutes), 525600))
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=age_minutes)).isoformat()
        filters.append(or_(Event.published_at >= cutoff, Event.ingested_at >= cutoff))
    if filters: stmt = stmt.where(*filters)
    total_stmt = select(func.count(Event.id)).where(*filters) if filters else select(func.count(Event.id))
    total = int(s.scalar(total_stmt) or 0)
    paginated = page is not None
    if paginated:
        page = max(1, int(page or 1))
        page_size = max(10, min(int(page_size or 50), 100))
        rows = s.scalars(stmt.order_by(Event.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    else:
        rows = s.scalars(stmt.order_by(Event.id.desc()).limit(250)).all()
    items = []
    for x in rows:
        try:
            channels = json.loads(x.ticker_channels or '["breaking"]')
            if not isinstance(channels, list): channels = ["breaking"]
        except (TypeError, ValueError): channels = ["breaking"]
        items.append({
            "id": x.id, "title": x.title, "summary": x.summary, "category": x.category, "country": x.country,
            "location": x.location, "latitude": x.latitude, "longitude": x.longitude, "source_name": x.source_name,
            "source_url": x.source_url,
            "additional_sources": [{"source_name": z.source_name, "source_url": z.source_url, "publisher_url": z.publisher_url,
                "ingestion_source": z.ingestion_source, "published_at": z.published_at}
                for z in s.scalars(select(EventSource).where(EventSource.event_id == x.id)).all()],
            "publisher_url": x.publisher_url, "ingestion_source": x.ingestion_source, "published_at": x.published_at,
            "source_updated_at": x.source_updated_at, "published_date_basis": x.published_date_basis, "ingested_at": x.ingested_at,
            "publisher_article_url": x.publisher_article_url, "publisher_verified_published_at": x.publisher_verified_published_at,
            "publisher_verified_updated_at": x.publisher_verified_updated_at, "publisher_date_checked_at": x.publisher_date_checked_at,
            "publisher_date_status": x.publisher_date_status, "confidence": x.confidence, "status": x.status,
            "workflow_status": x.workflow_status, "ticker_status": x.ticker_status, "review_notes": x.review_notes,
            "risk_level": x.risk_level, "ticker_channels": channels
        })
    if paginated:
        return {"items": items, "total": total, "page": page, "page_size": page_size,
                "pages": max(1, (total + page_size - 1) // page_size)}
    return items


@app.post("/api/admin/events/{event_id}/check-publisher-date")
async def check_publisher_date(event_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Event, event_id)
    if not row:
        raise HTTPException(404, "الخبر غير موجود")
    target = row.source_url or row.publisher_url
    if not is_public_http_url(target):
        raise HTTPException(400, "رابط الوصول أو الناشر غير صالح للفحص")
    checked_at = utc_stamp()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=True, max_redirects=6,
                headers={"User-Agent": "YOSIN-Ar-NewsDateCheck/1.0", "Accept": "text/html,application/xhtml+xml"}) as client:
            response = await client.get(target)
            response.raise_for_status()
            final_url = str(response.url)
            if not is_public_http_url(final_url):
                raise HTTPException(400, "تم رفض وجهة إعادة توجيه غير عامة")
            content_type = response.headers.get("content-type", "").lower()
            if "html" not in content_type and "xhtml" not in content_type:
                raise HTTPException(422, "الوجهة النهائية ليست صفحة HTML لمقال")
            dates = extract_publisher_dates_from_html(response.text)
        row.publisher_article_url = final_url
        row.publisher_verified_published_at = dates["published"] or ""
        row.publisher_verified_updated_at = dates["updated"] or ""
        row.publisher_date_checked_at = checked_at
        row.publisher_date_status = "found" if dates["published"] or dates["updated"] else "not_found"
        s.commit()
        log(s, "فحص تاريخ الناشر", f"#{event_id} · {row.publisher_date_status} · {u}")
        return {
            "ok": True, "id": event_id, "article_url": final_url,
            "published_at": row.publisher_verified_published_at,
            "updated_at": row.publisher_verified_updated_at,
            "checked_at": checked_at, "status": row.publisher_date_status,
            "message": "تم العثور على بيانات تاريخ في صفحة الناشر" if row.publisher_date_status == "found" else "لم تُعثر على بيانات تاريخ واضحة في الصفحة؛ لم يتم استبدال تاريخ RSS"
        }
    except HTTPException:
        raise
    except Exception as exc:
        row.publisher_date_checked_at = checked_at
        row.publisher_date_status = "error"
        s.commit()
        raise HTTPException(502, "تعذر فحص صفحة الناشر: " + type(exc).__name__)


@app.post("/api/admin/events/{event_id}/review")
def review_event(event_id: int, d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, event_id)
    if not x: raise HTTPException(404, "الحدث غير موجود")
    decision = str(d.get("decision", "hold")).strip().lower()
    if decision not in ("approve", "reject", "hold", "preliminary"):
        raise HTTPException(400, "قرار المراجعة غير صالح")
    channels = d.get("channels", ["breaking"])
    if not isinstance(channels, list) or any(ch not in ("breaking", "field", "political_economic") for ch in channels):
        raise HTTPException(400, "قنوات النشر غير صالحة.")
    channels = list(dict.fromkeys(channels))
    if decision in ("approve", "preliminary") and not channels:
        raise HTTPException(400, "يجب اختيار شريط واحد على الأقل قبل النشر.")
    if decision in ("approve", "preliminary") and "field" in channels and not valid_event_coordinates(x):
        raise HTTPException(400, "شريط الرصد الميداني يتطلب إحداثيات جغرافية صحيحة؛ احذف هذا الشريط أو أضف الإحداثيات.")
    superseded_event = None
    if decision == "approve" and str(x.ingestion_source or "").startswith("admin_revision_of:"):
        try:
            parent_id = int(str(x.ingestion_source).partition(":")[2])
        except (TypeError, ValueError):
            raise HTTPException(409, "مرجع مسودة التعديل غير صالح؛ لم يُنشر أي تغيير")
        # Serialize approvals for revisions of the same published event. On
        # PostgreSQL the parent row lock is held until this transaction commits.
        # Refresh both identities after acquiring it: another reviewer may have
        # published a competing revision while this request waited for the lock.
        superseded_event = s.scalars(
            select(Event)
            .where(Event.id == parent_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).one_or_none()
        x = s.scalars(
            select(Event)
            .where(Event.id == event_id)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if not x:
            raise HTTPException(409, "مسودة التعديل لم تعد متاحة للاعتماد")
        if str(x.ingestion_source or "") != f"admin_revision_of:{parent_id}" or x.workflow_status != "review" or x.ticker_status != "hidden":
            raise HTTPException(409, "مسودة التعديل لم تعد قيد المراجعة؛ لم يُنشر أي تغيير")
        if "field" in channels and not valid_event_coordinates(x):
            raise HTTPException(400, "شريط الرصد الميداني يتطلب إحداثيات جغرافية صحيحة؛ احذف هذا الشريط أو أضف الإحداثيات.")
        if (not superseded_event or superseded_event.id == x.id
                or superseded_event.workflow_status != "approved"
                or superseded_event.ticker_status != "published"):
            raise HTTPException(409, "النسخة العامة الأصلية لم تعد منشورة؛ أعد فحص الخبر قبل الاعتماد")
    try:
        x.review_notes = str(d.get("notes", "")).strip()[:5000]
        x.reviewed_by = str(u)[:120]
        x.reviewed_at = utc_stamp()
        if decision == "approve":
            x.workflow_status = "approved"; x.ticker_status = "published"; x.ticker_channels = json.dumps(channels, ensure_ascii=False); x.ticker_published_at = utc_stamp()
        elif decision == "reject":
            x.workflow_status = "rejected"; x.ticker_status = "hidden"; x.ticker_channels = "[]"
        elif decision == "preliminary":
            x.workflow_status = "review"; x.ticker_status = "preliminary"; x.ticker_channels = json.dumps(channels, ensure_ascii=False); x.ticker_published_at = utc_stamp()
        else:
            x.workflow_status = "hold"; x.ticker_status = "hidden"; x.ticker_channels = "[]"
        if superseded_event is not None:
            superseded_event.workflow_status = "superseded"
            superseded_event.ticker_status = "hidden"
            superseded_event.ticker_channels = "[]"
            s.add(Audit(action="اعتماد إصدار خبر", details=f"#{x.id} حل محل النسخة المنشورة #{superseded_event.id} · المدير: {u}"))
        s.commit()
    except Exception:
        s.rollback()
        raise
    if superseded_event is None:
        log(s, "مراجعة تحريرية ونشر على الأشرطة", f"#{event_id} · {x.title[:220]} · القرار: {decision} · القنوات: {json.dumps(channels, ensure_ascii=False)} · الحالة: {x.workflow_status}/{x.ticker_status} · المدير: {u}")
    return {"ok": True, "id": x.id, "workflow_status": x.workflow_status, "ticker_status": x.ticker_status, "ticker_channels": json.loads(x.ticker_channels or "[]")}

@app.get("/api/ticker/channel/{channel}")
def public_ticker_channel(channel: str, lang: str = "", s: Session = Depends(get_db)):
    if channel not in ("breaking", "field", "political_economic"):
        raise HTTPException(404, "الشريط غير موجود")
    rows = s.scalars(
        select(Event).where(*_public_event_conditions())
        .order_by(Event.id.desc()).limit(500)
    ).all()
    eligible = []
    for x in rows:
        try:
            channels = json.loads(x.ticker_channels or '["breaking"]')
        except (TypeError, ValueError):
            channels = ["breaking"]
        if channel not in channels or (channel == "field" and not valid_event_coordinates(x)):
            continue
        if lang == "ar" and not is_arabic_headline(x.title):
            continue
        if not is_recent_news(x.published_at, 60):
            continue
        eligible.append(x)
    eligible.sort(key=lambda x: (regional_priority_score(x.title, x.summary),
        parse_news_datetime(x.published_at) or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    result, seen = [], []
    for x in eligible:
        key = normalized_headline(x.title)
        if not key or any(key == prior or SequenceMatcher(None, key, prior).ratio() >= 0.90 for prior in seen):
            continue
        seen.append(key)
        result.append({"id": x.id, "title": x.title, "summary": x.summary, "category": x.category,
            "country": x.country, "location": x.location, "latitude": x.latitude, "longitude": x.longitude,
            "source_name": x.source_name, "source_url": x.source_url, "publisher_url": x.publisher_url, "published_at": x.published_at,
            "event_at": x.event_at, "last_updated_at": x.ingested_at or x.ticker_published_at,
            "confidence": x.confidence, "status": x.status, "ticker_status": x.ticker_status,
            "workflow_status": x.workflow_status, "has_coordinates": valid_event_coordinates(x)})
        if len(result) >= 30:
            break
    return result

@app.get("/api/admin/operations")
def admin_operations(s: Session = Depends(get_db), u=Depends(admin)):
    return {
        "queue_pending": s.scalar(select(func.count(Event.id)).where(Event.workflow_status == "review")) or 0,
        "ticker_preliminary": s.scalar(select(func.count(Event.id)).where(Event.ticker_status == "preliminary")) or 0,
        "ticker_published": s.scalar(select(func.count(Event.id)).where(Event.ticker_status == "published")) or 0,
        "rejected": s.scalar(select(func.count(Event.id)).where(Event.workflow_status == "rejected")) or 0,
        "server_time": utc_stamp(),
        "ai_mode": "غير مربوط بمزود ذكاء اصطناعي خارجي"
    }

@app.get("/api/ingest/status")
def ingest_status(s: Session = Depends(get_db), u=Depends(admin)):
    # Audit timestamps represent recorded attempts, not proof that an upstream
    # provider is currently online. Keep the legacy last_success key for clients.
    names = {"RSS": "استيراد RSS", "GDELT": "استيراد GDELT", "USGS": "استيراد زلازل USGS"}
    result = {}
    for key, action in names.items():
        row = s.scalars(select(Audit).where(Audit.action == action).order_by(Audit.id.desc()).limit(1)).first()
        attempted_at = row.created_at.replace(tzinfo=timezone.utc).isoformat() if row and row.created_at else None
        result[key] = {
            "last_attempt_at": attempted_at,
            "last_success": attempted_at,
            "action": action,
            "details": row.details if row else "",
            "status": "attempt_recorded" if row else "not_recorded",
        }

    events_total = s.scalar(select(func.count(Event.id))) or 0
    geolocated = s.scalar(select(func.count(Event.id)).where(
        Event.latitude.is_not(None), Event.latitude != "",
        Event.longitude.is_not(None), Event.longitude != ""
    )) or 0
    review_queue = s.scalar(select(func.count(Event.id)).where(Event.workflow_status == "review")) or 0
    published = s.scalar(select(func.count(Event.id)).where(Event.ticker_status == "published")) or 0
    last_ingested = s.scalar(select(func.max(Event.ingested_at)))
    storage = {
        "events_total": events_total,
        "geolocated_events": geolocated,
        "review_queue": review_queue,
        "ticker_published": published,
        "last_event_ingested_at": last_ingested,
    }
    return {
        "interval_seconds": 120,
        "sources": result,
        "storage": storage,
        "pipeline_note": "يعرض السجل آخر محاولات الاستيعاب ومؤشرات قاعدة البيانات؛ لا يعني تسجيل المحاولة أن المصدر متصل الآن.",
        "server_time": utc_stamp(),
    }

@app.get("/api/geojson")
def geojson(s: Session = Depends(get_db)):
    rows = s.scalars(
        select(Event).where(*_public_event_conditions())
        .order_by(Event.id.desc()).limit(1000)
    ).all()
    feats = []
    for x in rows:
        try:
            lat = float(x.latitude); lng = float(x.longitude)
        except (TypeError, ValueError):
            continue
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            feats.append({"type": "Feature",
                          "geometry": {"type": "Point", "coordinates": [lng, lat]},
                          "properties": {"id": x.id, "title": x.title, "summary": x.summary, "category": x.category, "location": x.location,
                                         "country": x.country, "latitude": x.latitude, "longitude": x.longitude,
                                         "confidence": x.confidence, "status": x.status,
                                         "workflow_status": x.workflow_status, "ticker_status": x.ticker_status,
                                         "source_name": x.source_name, "source_url": x.source_url,
                                         "published_at": x.published_at, "event_at": x.event_at}})
    return {"type": "FeatureCollection", "features": feats}


# قوائم بيانات الإدارة لا تُعرض إلا بجلسة موثقة؛ تبقى واجهات الرصد العامة منفصلة.
# ===== بيانات الطيران الحقيقية عبر وسيط الخادم =====
AIRCRAFT_CACHE = {"key": None, "expires": 0, "payload": None}
# Respect provider rate limits: after HTTP 429, pause upstream calls for five minutes.
AIRCRAFT_BACKOFF_UNTIL = 0
AIRCRAFT_BACKOFF_SECONDS = 300
AIRCRAFT_SOURCE_URL = "https://www.adsb.lol/docs/open-data/api"

def aircraft_stale_payload(key, radius, reason=""):
    cached = AIRCRAFT_CACHE.get("payload")
    if cached and AIRCRAFT_CACHE.get("key") == key:
        result = dict(cached)
        result.update({"cached": True, "status": "stale", "notice": "بيانات آخر رصد محفوظة مؤقتاً؛ مصدر الطيران يفرض مهلة طلبات."})
        return result
    return {
        "states": [], "count": 0, "source": "ADSB.lol", "source_url": AIRCRAFT_SOURCE_URL,
        "updated_at": None, "coverage_radius_nm": radius, "cached": False,
        "status": "rate_limited", "notice": "مصدر الطيران يفرض حالياً مهلة للطلبات؛ لم تُعرض مواقع تقديرية."
    }

async def fetch_opensky_fallback(lat: float, lon: float, radius: int):
    """Fallback to OpenSky Network when ADSB.lol is unavailable or rate-limited."""
    import math
    lat_delta = radius / 60.0
    cos_lat = max(0.2, abs(math.cos(math.radians(lat))))
    lon_delta = min(180.0, radius / (60.0 * cos_lat))
    params = {
        "lamin": max(-90.0, lat - lat_delta),
        "lomin": max(-180.0, lon - lon_delta),
        "lamax": min(90.0, lat + lat_delta),
        "lomax": min(180.0, lon + lon_delta)
    }
    auth_user = os.getenv("OPENSKY_USERNAME", "").strip()
    auth_pass = os.getenv("OPENSKY_PASSWORD", "").strip()
    auth = (auth_user, auth_pass) if auth_user and auth_pass else None
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(
                "https://opensky-network.org/api/states/all",
                params=params, auth=auth,
                headers={"User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"}
            )
            response.raise_for_status()
            data = response.json()
        states = []
        for item in data.get("states") or []:
            try:
                if item[5] is None or item[6] is None:
                    continue
                states.append([
                    item[0], item[1], item[2], item[3], item[4],
                    float(item[5]), float(item[6]), item[7], item[8],
                    item[9], item[10]
                ])
            except (IndexError, TypeError, ValueError):
                continue
        return {
            "states": states, "count": len(states), "source": "OpenSky Network",
            "source_url": "https://opensky-network.org/",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "coverage_radius_nm": radius, "status": "online", "cached": False,
            "notice": "البيانات من OpenSky Network؛ قد تختلف التغطية والتأخير حسب المنطقة."
        }
    except Exception as exc:
        print("OPENSKY FALLBACK ERROR:", repr(exc))
        return None


@app.get("/api/live/aircraft")
@app.get("/api/flights")
async def live_aircraft(lat: float = 24, lon: float = 45, radius: int = 150):
    global AIRCRAFT_BACKOFF_UNTIL
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "إحداثيات غير صالحة")
    if not (10 <= radius <= 250):
        raise HTTPException(400, "نطاق الرصد يجب أن يكون بين 10 و250 ميلاً بحرياً")
    key = (round(lat, 2), round(lon, 2), radius)
    now = time.time()
    if AIRCRAFT_CACHE["key"] == key and AIRCRAFT_CACHE["expires"] > now:
        return AIRCRAFT_CACHE["payload"]
    if now < AIRCRAFT_BACKOFF_UNTIL:
        fallback = await fetch_opensky_fallback(lat, lon, radius)
        if fallback is not None:
            AIRCRAFT_CACHE.update({"key": key, "expires": time.time() + 45, "payload": fallback})
            record_source_health("OpenSky Network", fallback["source_url"], "online", "source-reported", fallback["updated_at"], fallback["updated_at"], fallback["count"])
            return fallback
        payload = aircraft_stale_payload(key, radius)
        record_source_health("ADSB.lol", AIRCRAFT_SOURCE_URL, "stale" if payload.get("count") else "offline", "cached" if payload.get("count") else "none", payload.get("updated_at"), datetime.now(timezone.utc).isoformat(), payload.get("count"), payload.get("notice"))
        return payload
    url = f"https://api.adsb.lol/v2/lat/{lat:.3f}/lon/{lon:.3f}/dist/{radius}"
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            response = await client.get(url, headers={"User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"})
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                try:
                    pause = max(AIRCRAFT_BACKOFF_SECONDS, min(1800, int(retry_after)))
                except (TypeError, ValueError):
                    pause = AIRCRAFT_BACKOFF_SECONDS
                AIRCRAFT_BACKOFF_UNTIL = time.time() + pause
                print(f"AIRCRAFT SOURCE RATE LIMITED: HTTP 429; pausing upstream requests for {pause}s")
                fallback = await fetch_opensky_fallback(lat, lon, radius)
                if fallback is not None:
                    AIRCRAFT_CACHE.update({"key": key, "expires": time.time() + 45, "payload": fallback})
                    record_source_health("OpenSky Network", fallback["source_url"], "online", "source-reported", fallback["updated_at"], fallback["updated_at"], fallback["count"], "ADSB.lol HTTP 429; OpenSky fallback")
                    return fallback
                payload = aircraft_stale_payload(key, radius)
                payload["retry_after_seconds"] = pause
                record_source_health("ADSB.lol", AIRCRAFT_SOURCE_URL, "stale" if payload.get("count") else "offline", "cached" if payload.get("count") else "none", payload.get("updated_at"), datetime.now(timezone.utc).isoformat(), payload.get("count"), "HTTP 429; upstream polling paused")
                return payload
            response.raise_for_status()
            data = response.json()
        aircraft = data.get("ac") or data.get("aircraft") or []
        states = []
        for item in aircraft:
            try:
                al = item.get("alt_baro")
                if al == "ground" or al is None:
                    al = item.get("alt_geom")
                alt_m = float(al) * 0.3048 if isinstance(al, (int, float)) else None
                gs = item.get("gs")
                speed_ms = float(gs) * 0.514444 if isinstance(gs, (int, float)) else None
                lon0, lat0 = item.get("lon"), item.get("lat")
                if lon0 is None or lat0 is None:
                    continue
                states.append([
                    item.get("hex", ""), item.get("flight", ""), None, None, None,
                    float(lon0), float(lat0), alt_m, False, speed_ms,
                    float(item.get("track") or 0)
                ])
            except (TypeError, ValueError):
                continue
        payload = {
            "states": states, "count": len(states), "source": "ADSB.lol",
            "source_url": AIRCRAFT_SOURCE_URL,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "coverage_radius_nm": radius, "status": "online", "cached": False
        }
        AIRCRAFT_CACHE.update({"key": key, "expires": time.time() + 60, "payload": payload})
        AIRCRAFT_BACKOFF_UNTIL = 0
        record_source_health("ADSB.lol", AIRCRAFT_SOURCE_URL, "online", "source-reported", payload["updated_at"], payload["updated_at"], payload["count"])
        return payload
    except Exception as exc:
        print("AIRCRAFT SOURCE ERROR:", repr(exc))
        fallback = await fetch_opensky_fallback(lat, lon, radius)
        if fallback is not None:
            AIRCRAFT_CACHE.update({"key": key, "expires": time.time() + 45, "payload": fallback})
            record_source_health("OpenSky Network", fallback["source_url"], "online", "source-reported", fallback["updated_at"], fallback["updated_at"], fallback["count"], "ADSB.lol fallback: " + str(exc))
            return fallback
        payload = aircraft_stale_payload(key, radius)
        record_source_health("ADSB.lol", AIRCRAFT_SOURCE_URL, "stale" if payload.get("count") else "offline", "cached" if payload.get("count") else "none", payload.get("updated_at"), datetime.now(timezone.utc).isoformat(), payload.get("count"), str(exc))
        if payload.get("count"):
            return payload
        raise HTTPException(502, "تعذر الوصول إلى مصدر ADS-B؛ لم تُعرض مواقع طائرات تقديرية")


# ===== ADS-B military feed server-side proxy =====
MILITARY_AIRCRAFT_CACHE = {"expires": 0, "payload": None}

@app.get("/api/live/military")
async def live_military_aircraft():
    global AIRCRAFT_BACKOFF_UNTIL
    now = time.time()
    cached = MILITARY_AIRCRAFT_CACHE.get("payload")
    if cached and MILITARY_AIRCRAFT_CACHE.get("expires", 0) > now:
        return cached
    if now < AIRCRAFT_BACKOFF_UNTIL:
        if cached and cached.get("count"):
            stale = dict(cached)
            stale.update({"status": "stale", "cached": True, "notice": "تعرض آخر بيانات ADS-B المحفوظة مؤقتاً بسبب مهلة المصدر."})
            return stale
        return {"ac": [], "count": 0, "source": "ADSB.lol", "status": "rate_limited",
                "notice": "مصدر ADS-B يفرض مهلة مؤقتة؛ لم تُعرض مواقع تقديرية."}
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            response = await client.get(
                "https://api.adsb.lol/v2/mil",
                headers={"User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"}
            )
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            try:
                pause = max(AIRCRAFT_BACKOFF_SECONDS, min(1800, int(retry_after)))
            except (TypeError, ValueError):
                pause = AIRCRAFT_BACKOFF_SECONDS
            AIRCRAFT_BACKOFF_UNTIL = time.time() + pause
            if cached and cached.get("count"):
                stale = dict(cached)
                stale.update({"status": "stale", "cached": True, "notice": "مصدر ADS-B يفرض مهلة؛ تعرض آخر بيانات محفوظة."})
                return stale
            return {"ac": [], "count": 0, "source": "ADSB.lol", "status": "rate_limited",
                    "retry_after_seconds": pause, "notice": "مصدر ADS-B يفرض مهلة مؤقتة؛ لم تُعرض مواقع تقديرية."}
        response.raise_for_status()
        data = response.json()
        aircraft = data.get("ac") or data.get("aircraft") or []
        regional = []
        for item in aircraft:
            try:
                lat, lon = float(item.get("lat")), float(item.get("lon"))
                if not (8 < lat < 42 and 20 < lon < 70):
                    continue
                regional.append({
                    "hex": item.get("hex"), "flight": item.get("flight"), "r": item.get("r"),
                    "t": item.get("t"), "lat": lat, "lon": lon,
                    "alt_baro": item.get("alt_baro"), "gs": item.get("gs"),
                    "track": item.get("track"), "emergency": item.get("emergency")
                })
            except (TypeError, ValueError):
                continue
        payload = {
            "ac": regional[:100], "count": min(len(regional), 100), "source": "ADSB.lol",
            "source_url": "https://www.adsb.lol/docs/open-data/api",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": "online", "cached": False
        }
        MILITARY_AIRCRAFT_CACHE.update({"expires": time.time() + 45, "payload": payload})
        AIRCRAFT_BACKOFF_UNTIL = 0
        return payload
    except Exception as exc:
        print("MILITARY AIRCRAFT SOURCE ERROR:", repr(exc))
        if cached and cached.get("count"):
            stale = dict(cached)
            stale.update({"status": "stale", "cached": True, "notice": "تعذر تحديث المصدر؛ تعرض آخر بيانات محفوظة."})
            return stale
        raise HTTPException(502, "تعذر الوصول إلى مصدر ADS-B العسكري؛ لم تُعرض مواقع تقديرية")



# ===== Provider adapters: normalized AIS contract =====
AIS_CACHE = {"expires": 0, "payload": None}
AIS_PROVIDERS = {"digitraffic": {"name":"Digitraffic / Fintraffic","url":"https://meri.digitraffic.fi/api/ais/v1/locations","coverage":"فنلندا والمياه الفنلندية المجاورة","coverage_region":"FI","license":"CC BY 4.0","attribution":"Source: Fintraffic / digitraffic.fi, license CC 4.0 BY","adapter":"digitraffic_geojson_v1"}}

def normalize_digitraffic_feature(feature):
    props=feature.get("properties") or {}; geometry=feature.get("geometry") or {}; coords=geometry.get("coordinates") or []
    if geometry.get("type")!="Point" or len(coords)<2: return None
    try:
        lon,lat=float(coords[0]),float(coords[1])
        if not (-180<=lon<=180 and -90<=lat<=90): return None
    except (TypeError,ValueError): return None
    ms=props.get("timestampExternal")
    observed=datetime.fromtimestamp(ms/1000,tz=timezone.utc).isoformat() if isinstance(ms,(int,float)) and ms>0 else None
    return {"mmsi":str(props.get("mmsi") or ""),"latitude":lat,"longitude":lon,"speed_knots":props.get("sog"),"course_degrees":props.get("cog"),"heading_degrees":props.get("heading"),"navigation_status":props.get("navStat"),"observed_at":observed}

AIS_ADAPTERS={"digitraffic_geojson_v1":normalize_digitraffic_feature}


# ===== Open Waters AIS live WebSocket (regional trial) =====
OPENWATERS_URL = "wss://ais.openwaters.io/v1/stream"
# Bounding box order follows the provider example: [min_lat, min_lon, max_lat, max_lon].
# This 8x8-degree test window covers the southern Red Sea, Bab el-Mandeb and Gulf of Aden.
OPENWATERS_BBOX = [[10, 42, 18, 50]]
OPENWATERS_MAX_VESSELS = 5000
OPENWATERS_STALE_SECONDS = 120
OPENWATERS_STATE = {
    "connected": False, "connecting": False, "last_message_at": None,
    "last_error": None, "last_control_type": None, "last_control_at": None, "welcome_received": False, "limits": {}, "role": None, "vessels": {}
}

def normalize_openwaters_event(event):
    if not isinstance(event, dict) or event.get("type") != "event":
        return None
    mmsi = str(event.get("mmsi") or "").strip()
    if not mmsi:
        return None
    try:
        lat, lon = float(event.get("lat")), float(event.get("lon"))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
    except (TypeError, ValueError):
        return None
    received_at = datetime.now(timezone.utc).isoformat()
    observed_at = event.get("time") or event.get("timestamp") or received_at
    return {
        "mmsi": mmsi, "latitude": lat, "longitude": lon,
        "msg_type": event.get("msg_type"), "observed_at": observed_at,
        "received_at": received_at, "source": "Open Waters AIS"
    }

async def openwaters_ais_loop():
    while True:
        OPENWATERS_STATE["connecting"] = True
        OPENWATERS_STATE["connected"] = False
        try:
            async with websockets.connect(
                OPENWATERS_URL, ping_interval=20, ping_timeout=20,
                open_timeout=15, close_timeout=5, max_size=2 * 1024 * 1024
            ) as ws:
                await ws.send(json.dumps({"type": "subscribe", "bbox": OPENWATERS_BBOX, "snapshot": True}))
                OPENWATERS_STATE["connected"] = True
                OPENWATERS_STATE["connecting"] = False
                OPENWATERS_STATE["last_error"] = None
                print("OPENWATERS AIS: connected; subscription sent")
                async for frame in ws:
                    try:
                        event = json.loads(frame)
                    except (TypeError, ValueError):
                        continue
                    if not isinstance(event, dict):
                        continue
                    OPENWATERS_STATE["last_control_type"] = event.get("type")
                    OPENWATERS_STATE["last_control_at"] = datetime.now(timezone.utc).isoformat()
                    if event.get("type") == "welcome":
                        OPENWATERS_STATE["welcome_received"] = True
                        OPENWATERS_STATE["limits"] = event.get("limits") or {}
                        OPENWATERS_STATE["role"] = event.get("role")
                        print("OPENWATERS AIS WELCOME:", json.dumps({
                            "role": OPENWATERS_STATE["role"],
                            "limits": OPENWATERS_STATE["limits"]
                        }))
                        continue
                    if event.get("type") == "ack":
                        print("OPENWATERS AIS SUBSCRIPTION ACK:", json.dumps(event)[:500])
                        continue
                    if event.get("type") == "error":
                        OPENWATERS_STATE["last_error"] = str(event.get("error") or event.get("message") or event)[:300]
                        print("OPENWATERS AIS PROVIDER ERROR:", OPENWATERS_STATE["last_error"])
                        continue
                    vessel = normalize_openwaters_event(event)
                    if vessel:
                        OPENWATERS_STATE["vessels"][vessel["mmsi"]] = vessel
                        OPENWATERS_STATE["last_message_at"] = vessel["received_at"]
                        if len(OPENWATERS_STATE["vessels"]) > OPENWATERS_MAX_VESSELS:
                            oldest = min(
                                OPENWATERS_STATE["vessels"],
                                key=lambda key: OPENWATERS_STATE["vessels"][key].get("received_at", "")
                            )
                            OPENWATERS_STATE["vessels"].pop(oldest, None)
                        record_source_health(
                            "Open Waters AIS", OPENWATERS_URL, "online",
                            "community-AIS-live", vessel["observed_at"],
                            vessel["received_at"], len(OPENWATERS_STATE["vessels"])
                        )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            OPENWATERS_STATE["last_error"] = str(exc)[:300]
            print("OPENWATERS AIS CONNECTION ERROR:", repr(exc))
        finally:
            OPENWATERS_STATE["connected"] = False
            OPENWATERS_STATE["connecting"] = False
        await asyncio.sleep(5)

@app.get("/api/live/ais/openwaters")
def live_ais_openwaters():
    now = datetime.now(timezone.utc)
    last_message = OPENWATERS_STATE.get("last_message_at")
    age = None
    if last_message:
        try:
            age = max(0, int((now - datetime.fromisoformat(last_message)).total_seconds()))
        except (TypeError, ValueError):
            age = None
    if OPENWATERS_STATE["connected"] and age is not None and age <= OPENWATERS_STALE_SECONDS:
        status = "online"
    elif OPENWATERS_STATE["connected"]:
        status = "connected_no_recent_positions"
    elif OPENWATERS_STATE["connecting"]:
        status = "connecting"
    elif OPENWATERS_STATE["vessels"]:
        status = "stale"
    else:
        status = "offline"
    vessels = sorted(
        OPENWATERS_STATE["vessels"].values(),
        key=lambda item: item.get("received_at", ""), reverse=True
    )
    return {
        "provider": "openwaters", "source": "Open Waters AIS",
        "source_url": "https://openwaters.io/ais/",
        "status": status, "connected": OPENWATERS_STATE["connected"],
        "coverage": "نطاق تجريبي: جنوب البحر الأحمر وباب المندب وخليج عدن",
        "bbox": OPENWATERS_BBOX, "count": len(vessels), "vessels": vessels,
        "last_message_at": last_message, "age_seconds": age,
        "last_error": OPENWATERS_STATE["last_error"],
        "welcome_received": OPENWATERS_STATE["welcome_received"],
        "last_control_type": OPENWATERS_STATE["last_control_type"],
        "last_control_at": OPENWATERS_STATE["last_control_at"],
        "limits": OPENWATERS_STATE["limits"], "role": OPENWATERS_STATE["role"],
        "cached": True, "license_note": "تحقق من شروط الترخيص والاستخدام قبل النشر العام."
    }


@app.get("/api/live/ais/openwaters/snapshot")
async def live_ais_openwaters_snapshot():
    params = {"bbox": "10,42,18,50"}
    headers = {"Accept": "application/geo+json, application/json",
               "User-Agent": "Yemen-Radar/1.0 (https://yemen-radar.onrender.com)"}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get("https://ais.openwaters.io/v1/vessels", params=params, headers=headers)
            response.raise_for_status()
            data = response.json()
        vessels = []
        for feature in data.get("features", []) if isinstance(data, dict) else []:
            geometry = feature.get("geometry") or {}
            props = feature.get("properties") or {}
            coords = geometry.get("coordinates") or []
            if geometry.get("type") != "Point" or len(coords) < 2:
                continue
            try:
                lon, lat = float(coords[0]), float(coords[1])
            except (TypeError, ValueError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            vessels.append({
                "mmsi": str(props.get("mmsi") or feature.get("id") or ""),
                "name": props.get("name"), "latitude": lat, "longitude": lon,
                "observed_at": props.get("seen") or props.get("time"),
                "source": props.get("source") or "Open Waters AIS",
                "speed_knots": props.get("sog"), "course_degrees": props.get("cog"),
                "kind": props.get("kind"), "station": props.get("station")
            })
        return {"provider": "openwaters", "mode": "http_snapshot", "status": "online",
                "bbox": OPENWATERS_BBOX, "count": len(vessels), "vessels": vessels,
                "truncated": data.get("truncated", False) if isinstance(data, dict) else False,
                "source_url": "https://ais.openwaters.io/v1/vessels"}
    except Exception as exc:
        print("OPENWATERS SNAPSHOT ERROR:", repr(exc))
        raise HTTPException(502, "تعذر جلب لقطة السفن من Open Waters: " + str(exc)[:250])


# ===== Open Waters AIS snapshots across Yemen Radar maritime regions =====
# Every REST tile stays below the provider's 100 square-degree anonymous query limit.
OPENWATERS_REGION_TILES = {
    "gulf_aden": {"name":"خليج عدن", "boxes":[[8,42,16,54]]},
    "bab_mandeb": {"name":"باب المندب", "boxes":[[12,42,14.5,45]]},
    "red_sea": {"name":"البحر الأحمر", "boxes":[[12,32,30,36],[12,36,30,40],[12,40,30,44.5]]},
    "arabian_sea": {"name":"بحر العرب", "boxes":[[8,48,25,53],[8,53,25,58],[8,58,25,62]]},
    "oman_gulf": {"name":"خليج عُمان", "boxes":[[22,56,27.5,62.5]]}
}

# Cache regional snapshots to respect the community provider limits.
OPENWATERS_REGIONS_CACHE = {}
OPENWATERS_REGIONS_CACHE_TTL = 300
OPENWATERS_RATE_LIMIT_UNTIL = 0.0
OPENWATERS_LAST_TILE_REQUEST = 0.0
OPENWATERS_TILE_REQUEST_LOCK = asyncio.Lock()

@app.get("/api/live/ais/openwaters/regions")
async def live_ais_openwaters_regions(area: str = "all"):
    selected = list(OPENWATERS_REGION_TILES) if area == "all" else [area.strip().lower()]
    if any(key not in OPENWATERS_REGION_TILES for key in selected):
        raise HTTPException(400, "نطاق بحري غير معروف")
    cache_key = tuple(selected)
    now = time.time()
    cache_entry = OPENWATERS_REGIONS_CACHE.get(cache_key)
    if cache_entry and cache_entry["expires"] > now:
        cached_payload = dict(cache_entry["payload"])
        cached_payload["cached"] = True
        return cached_payload
    headers = {
        "Accept": "application/geo+json, application/json",
        "User-Agent": "Yemen-Radar/1.0 (https://yemen-radar.onrender.com)"
    }

    async def fetch_tile(region_id, region, bbox, client):
        global OPENWATERS_RATE_LIMIT_UNTIL, OPENWATERS_LAST_TILE_REQUEST
        params = {"bbox": ",".join(str(value) for value in bbox)}
        try:
            async with OPENWATERS_TILE_REQUEST_LOCK:
                if time.time() < OPENWATERS_RATE_LIMIT_UNTIL:
                    return {"ok": False, "region_id": region_id, "count": 0, "vessels": [],
                            "error": "Open Waters rate limit cooldown is active (HTTP 429)"}
                wait_for = 1.25 - (time.monotonic() - OPENWATERS_LAST_TILE_REQUEST)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
                if time.time() < OPENWATERS_RATE_LIMIT_UNTIL:
                    return {"ok": False, "region_id": region_id, "count": 0, "vessels": [],
                            "error": "Open Waters rate limit cooldown is active (HTTP 429)"}
                OPENWATERS_LAST_TILE_REQUEST = time.monotonic()
                response = await client.get("https://ais.openwaters.io/v1/vessels", params=params, headers=headers)
                if response.status_code == 429:
                    OPENWATERS_RATE_LIMIT_UNTIL = time.time() + 900
                    return {"ok": False, "region_id": region_id, "count": 0, "vessels": [],
                            "error": "Open Waters returned HTTP 429; requests paused for 15 minutes"}
                response.raise_for_status()
            payload = response.json()
            rows = []
            for feature in payload.get("features", []) if isinstance(payload, dict) else []:
                geometry = feature.get("geometry") or {}
                props = feature.get("properties") or {}
                coords = geometry.get("coordinates") or []
                if geometry.get("type") != "Point" or len(coords) < 2:
                    continue
                try:
                    lon, lat = float(coords[0]), float(coords[1])
                except (TypeError, ValueError):
                    continue
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue
                rows.append({
                    "mmsi": str(props.get("mmsi") or feature.get("id") or ""),
                    "name": props.get("name") or props.get("vessel_name"),
                    "latitude": lat, "longitude": lon,
                    "observed_at": props.get("seen") or props.get("time"),
                    "source": "Open Waters AIS",
                    "source_detail": props.get("source"),
                    "station": props.get("station"),
                    "speed_knots": props.get("sog"),
                    "course_degrees": props.get("cog"),
                    "kind": props.get("kind"),
                    "region": region, "region_id": region_id
                })
            return {"ok": True, "region_id": region_id, "count": len(rows),
                    "vessels": rows, "truncated": bool(payload.get("truncated", False))}
        except Exception as exc:
            print("OPENWATERS REGION TILE ERROR:", region_id, bbox, repr(exc))
            return {"ok": False, "region_id": region_id, "count": 0, "vessels": [],
                    "error": str(exc)[:220]}

    async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
        jobs = [
            fetch_tile(region_id, OPENWATERS_REGION_TILES[region_id]["name"], bbox, client)
            for region_id in selected
            for bbox in OPENWATERS_REGION_TILES[region_id]["boxes"]
        ]
        results = await asyncio.gather(*jobs)

    successful = [item for item in results if item["ok"]]
    if not successful:
        errors = [{"region_id": item["region_id"], "error": item["error"]} for item in results]
        if cache_entry:
            stale_payload = dict(cache_entry["payload"])
            stale_payload.update({
                "cached": True, "stale": True, "status": "stale", "errors": errors,
                "notice": "تعذر تحديث المصدر؛ عُرضت آخر لقطة محفوظة مع تمييزها بأنها قديمة."
            })
            record_source_health(
                "Open Waters AIS", "https://openwaters.io/ais/", "stale", "cached",
                stale_payload.get("observed_at"), datetime.now(timezone.utc).isoformat(),
                stale_payload.get("count"), "تعذر تحديث جميع مربعات الرصد؛ عُرضت آخر لقطة محفوظة"
            )
            return stale_payload
        rate_limited = any("429" in str(item.get("error") or "") for item in results)
        failed_payload = {
            "provider": "openwaters", "source": "Open Waters AIS",
            "source_url": "https://openwaters.io/ais/", "mode": "regional_http_snapshots",
            "status": "rate_limited" if rate_limited else "offline",
            "count": 0, "vessels": [], "regions": [], "errors": errors,
            "fetched_at": datetime.now(timezone.utc).isoformat(), "cached": False,
            "notice": ("فرض مصدر Open Waters مهلة طلبات (HTTP 429). أوقفنا المحاولات مؤقتاً لحماية الحصة." if rate_limited
                       else "مصدر الملاحة غير متاح مؤقتاً؛ ستتم إعادة المحاولة لاحقاً.")
        }
        OPENWATERS_REGIONS_CACHE[cache_key] = {"expires": time.time() + OPENWATERS_REGIONS_CACHE_TTL,
                                               "payload": failed_payload}
        record_source_health(
            "Open Waters AIS", "https://openwaters.io/ais/",
            "rate_limited" if rate_limited else "offline", "unavailable",
            None, failed_payload["fetched_at"], 0, failed_payload["notice"]
        )
        return failed_payload

    by_mmsi = {}
    for result in successful:
        for vessel in result["vessels"]:
            key = vessel["mmsi"] or ("coord:" + str(vessel["latitude"]) + ":" + str(vessel["longitude"]))
            previous = by_mmsi.get(key)
            stamp = lambda item: str(item.get("observed_at") or "")
            if previous is None or stamp(vessel) >= stamp(previous):
                by_mmsi[key] = vessel

    vessels = sorted(by_mmsi.values(), key=lambda item: str(item.get("observed_at") or ""), reverse=True)
    fetched = datetime.now(timezone.utc).isoformat()
    region_summary = []
    for region_id in selected:
        matching = [item for item in results if item["region_id"] == region_id]
        region_summary.append({
            "id": region_id, "name": OPENWATERS_REGION_TILES[region_id]["name"],
            "tiles_ok": sum(1 for item in matching if item["ok"]),
            "tiles_total": len(matching),
            "count": len({v["mmsi"] or (str(v["latitude"])+":"+str(v["longitude"]))
                          for item in matching if item["ok"] for v in item["vessels"]}),
            "status": "online" if all(item["ok"] for item in matching) else ("partial" if any(item["ok"] for item in matching) else "offline")
        })
    errors = [item for item in results if not item["ok"]]
    payload = {
        "provider": "openwaters", "source": "Open Waters AIS",
        "source_url": "https://openwaters.io/ais/",
        "mode": "regional_http_snapshots",
        "status": "partial" if errors else ("online" if vessels else "connected_no_positions"),
        "coverage": "خليج عدن · باب المندب · البحر الأحمر · بحر العرب · خليج عُمان",
        "regions": region_summary, "count": len(vessels), "vessels": vessels,
        "observed_at": max((str(v.get("observed_at")) for v in vessels if v.get("observed_at")), default=None),
        "fetched_at": fetched, "tile_queries": len(results),
        "successful_tiles": len(successful), "failed_tiles": len(errors),
        "errors": [{"region_id": item["region_id"], "error": item["error"]} for item in errors],
        "truncated": any(item.get("truncated") for item in successful),
        "cached": False,
        "notice": "النتائج تشمل المواقع التي التقطتها شبكة AIS ضمن مربعات الاستعلام فقط؛ لا تمثل ضماناً لرصد جميع السفن."
    }
    OPENWATERS_REGIONS_CACHE[cache_key] = {
        "expires": time.time() + OPENWATERS_REGIONS_CACHE_TTL,
        "payload": payload
    }
    record_source_health(
        "Open Waters AIS", payload["source_url"],
        "partial" if errors else "online", "community-AIS-provider",
        payload["observed_at"], fetched, len(vessels),
        "بعض مربعات الاستعلام لم تستجب" if errors else (
            "استجابة ناجحة دون مواقع سفن ضمن النطاق" if not vessels else None
        )
    )
    return payload


@app.get("/api/live/ais/providers")
def live_ais_providers():
    return {"providers":[{"id":key,"name":cfg["name"],"coverage":cfg["coverage"],"coverage_region":cfg.get("coverage_region",""),"source_url":cfg["url"],"license":cfg["license"],"attribution":cfg["attribution"],"adapter":cfg["adapter"],"status":"registered"} for key,cfg in AIS_PROVIDERS.items()]}

@app.get("/api/live/ais")
async def live_ais(provider: str="digitraffic"):
    provider=provider.strip().lower(); config=AIS_PROVIDERS.get(provider)
    if not config: raise HTTPException(404,"مزود AIS غير مسجل")
    now=time.time()
    if provider=="digitraffic" and AIS_CACHE["payload"] is not None and AIS_CACHE["expires"]>now:
        cached=dict(AIS_CACHE["payload"]); cached["cached"]=True; return cached
    try:
        headers={"Accept":"application/geo+json, application/json","Accept-Encoding":"gzip","Digitraffic-User":"YOSIN-Ar Yemen Radar/1.0 (open data monitor)","User-Agent":"YOSIN-Ar Yemen Radar/1.0"}
        async with httpx.AsyncClient(timeout=10,follow_redirects=True) as client:
            response=await client.get(config["url"],headers=headers); response.raise_for_status(); data=response.json()
        adapter=AIS_ADAPTERS[config["adapter"]]; vessels=[]
        for feature in data.get("features",[]):
            vessel=adapter(feature)
            if vessel: vessels.append(vessel)
        fetched=datetime.now(timezone.utc).isoformat()
        times=[v["observed_at"] for v in vessels if v.get("observed_at")]
        provider_updated=data.get("dataUpdatedTime") if isinstance(data,dict) else None
        payload={"provider":provider,"provider_adapter":config["adapter"],"source":config["name"],"source_url":config["url"],"coverage":config["coverage"],"coverage_region":"FI","license":config["license"],"attribution":config["attribution"],"status":"online","confidence":"provider-reported","observed_at":max(times) if times else provider_updated,"provider_updated_at":provider_updated,"fetched_at":fetched,"count":len(vessels),"vessels":vessels,"cached":False}
        AIS_CACHE.update({"expires":now+15,"payload":payload})
        record_source_health("Digitraffic",config["url"],"online","provider-reported",payload["observed_at"],fetched,len(vessels))
        return payload
    except Exception as exc:
        print("AIS DIGITRAFFIC ERROR:",repr(exc))
        record_source_health("Digitraffic",config["url"],"offline","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=str(exc))
        if AIS_CACHE["payload"] is not None:
            stale=dict(AIS_CACHE["payload"]); stale["cached"]=True; stale["status"]="stale"; return stale
        raise HTTPException(502,"تعذر الوصول إلى Digitraffic؛ لم تُعرض مواقع سفن تقديرية")


# ===== MyShipTracking regional AIS provider =====
MYSHIPTRACKING_CACHE = {}
# Stop repeated billable requests after provider payment/credit rejection.
MYSHIPTRACKING_PAYMENT_BLOCKED_UNTIL = {}
MYSHIPTRACKING_PAYMENT_COOLDOWN = 6 * 60 * 60
MYSHIPTRACKING_AREAS = {
    "gulf_aden": {"name":"خليج عدن وباب المندب","minlon":42.0,"maxlon":54.0,"minlat":8.0,"maxlat":16.5},
    "red_sea": {"name":"البحر الأحمر","minlon":32.0,"maxlon":44.5,"minlat":12.0,"maxlat":30.0},
    "arabian_sea": {"name":"بحر العرب","minlon":48.0,"maxlon":62.0,"minlat":8.0,"maxlat":25.0},
    "oman_gulf": {"name":"خليج عُمان","minlon":54.0,"maxlon":62.0,"minlat":20.0,"maxlat":27.5},
}

@app.get("/api/live/ais/myshiptracking")
@app.get("/api/ships")
async def live_ais_myshiptracking(area: str = "gulf_aden"):
    api_key = os.getenv("MYSHIPTRACKING_API_KEY", "").strip()
    if not api_key:
        return {"provider":"MyShipTracking","status":"unconfigured","requires_key":True,
                "message":"أضف MYSHIPTRACKING_API_KEY إلى متغيرات بيئة Render ثم أعد النشر.",
                "area":area,"count":0,"vessels":[]}
    area = area.strip().lower()
    zone = MYSHIPTRACKING_AREAS.get(area)
    if not zone:
        raise HTTPException(400, "نطاق بحري غير معروف")
    now = time.time()
    cached = MYSHIPTRACKING_CACHE.get(area)
    if cached and cached["expires"] > now:
        payload = dict(cached["payload"]); payload["cached"] = True
        return payload
    blocked_until = MYSHIPTRACKING_PAYMENT_BLOCKED_UNTIL.get(area, 0)
    if blocked_until > now:
        return {"provider":"MyShipTracking","source":"MyShipTracking AIS API",
                "status":"payment_required","requires_payment":True,"area":area,
                "coverage":zone["name"],"count":0,"vessels":[],"cached":False,
                "retry_after_seconds":int(blocked_until-now),
                "message":"مزود MyShipTracking رفض الطلب برمز 402؛ أوقفنا إعادة المحاولة مؤقتاً لتجنب طلبات مدفوعة متكررة. تحقق من الرصيد أو الخطة في حساب المزود."}
    params = {
        "minlon": zone["minlon"], "maxlon": zone["maxlon"],
        "minlat": zone["minlat"], "maxlat": zone["maxlat"],
        "response": "simple", "minutesBack": 60
    }
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            response = await client.get(
                "https://api.myshiptracking.com/api/v2/vessel/zone",
                params=params,
                headers={"Authorization": f"Bearer {api_key}", "Accept":"application/json"}
            )
            response.raise_for_status()
            data = response.json()
        if data.get("status") != "success":
            raise RuntimeError(data.get("message") or data.get("code") or "مزود AIS أعاد استجابة غير ناجحة")
        vessels = []
        for item in data.get("data") or []:
            try:
                lat, lon = float(item.get("lat")), float(item.get("lng"))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue
            except (TypeError, ValueError):
                continue
            vessels.append({
                "mmsi": str(item.get("mmsi") or ""),
                "imo": item.get("imo"),
                "name": item.get("vessel_name") or "اسم غير متاح",
                "vessel_type": item.get("vtype"),
                "latitude": lat, "longitude": lon,
                "speed_knots": item.get("speed"),
                "course_degrees": item.get("course"),
                "navigation_status": item.get("nav_status"),
                "observed_at": item.get("received")
            })
        fetched = datetime.now(timezone.utc).isoformat()
        observed = max((v["observed_at"] for v in vessels if v.get("observed_at")), default=None)
        payload = {
            "provider":"MyShipTracking","source":"MyShipTracking AIS API",
            "source_url":"https://api.myshiptracking.com/docs/vessels-in-zone",
            "coverage":zone["name"],"area":area,"status":"online",
            "confidence":"terrestrial-AIS-provider","license":"وفق شروط حساب MyShipTracking",
            "attribution":"Source: MyShipTracking AIS API",
            "observed_at":observed,"fetched_at":fetched,
            "count":len(vessels),"vessels":vessels,"cached":False,
            "credit_charged":response.headers.get("X-Credit-Charged")
        }
        MYSHIPTRACKING_CACHE[area] = {"expires":now+45,"payload":payload}
        record_source_health("MyShipTracking", payload["source_url"], "online" if vessels else "stale",
                             "terrestrial-AIS-provider" if vessels else "none",
                             observed, fetched, len(vessels),
                             None if vessels else "لا توجد مواقع سفن حديثة ضمن هذا النطاق خلال آخر 60 دقيقة")
        return payload
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        detail = "MyShipTracking أعاد 402 Payment Required؛ تحقق من رصيد الحساب أو صلاحية الخطة."
        print("MYSHIPTRACKING AIS HTTP ERROR:", status_code, str(exc)[:300])
        if status_code == 402:
            MYSHIPTRACKING_PAYMENT_BLOCKED_UNTIL[area] = time.time() + MYSHIPTRACKING_PAYMENT_COOLDOWN
            record_source_health("MyShipTracking","https://api.myshiptracking.com/docs/vessels-in-zone",
                                 "payment_required","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=detail)
            if cached:
                stale = dict(cached["payload"]); stale["cached"] = True; stale["status"] = "stale"
                stale["provider_error"] = "402 Payment Required"
                return stale
            return {"provider":"MyShipTracking","source":"MyShipTracking AIS API",
                    "status":"payment_required","requires_payment":True,"area":area,
                    "coverage":zone["name"],"count":0,"vessels":[],"cached":False,
                    "retry_after_seconds":MYSHIPTRACKING_PAYMENT_COOLDOWN,"message":detail}
        record_source_health("MyShipTracking","https://api.myshiptracking.com/docs/vessels-in-zone",
                             "offline","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=str(exc)[:300])
        if cached:
            stale = dict(cached["payload"]); stale["cached"] = True; stale["status"] = "stale"
            return stale
        raise HTTPException(502, "تعذر جلب بيانات MyShipTracking: " + str(exc)[:180])
    except Exception as exc:
        print("MYSHIPTRACKING AIS ERROR:", repr(exc))
        record_source_health("MyShipTracking","https://api.myshiptracking.com/docs/vessels-in-zone",
                             "offline","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=str(exc)[:300])
        if cached:
            stale = dict(cached["payload"]); stale["cached"] = True; stale["status"] = "stale"
            return stale
        raise HTTPException(502, "تعذر جلب بيانات MyShipTracking: " + str(exc)[:180])


@app.get("/api/live/ais/myshiptracking/track")
async def myshiptracking_vessel_track(mmsi: str, days: int = 1, timegroup: int = 15):
    """Fetch a bounded historical AIS track only when an analyst requests it."""
    api_key = os.getenv("MYSHIPTRACKING_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "مفتاح MyShipTracking غير مضبوط")
    mmsi = str(mmsi).strip()
    if not mmsi.isdigit() or len(mmsi) != 9:
        raise HTTPException(400, "رقم MMSI يجب أن يتكون من 9 أرقام")
    if days < 1 or days > 1:
        raise HTTPException(400, "النسخة التجريبية: طلب المسار محدود بيوم واحد لتقليل الرصيد والنتائج")
    if timegroup < 1 or timegroup > 60:
        raise HTTPException(400, "قيمة تجميع الوقت يجب أن تكون بين 1 و60 دقيقة")
    params = {"mmsi": mmsi, "days": days, "timegroup": timegroup}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(
                "https://api.myshiptracking.com/api/v2/vessel/track",
                params=params,
                headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
            )
            response.raise_for_status()
            data = response.json()
        if data.get("status") != "success":
            raise RuntimeError(data.get("message") or data.get("code") or "لم يُرجع المزود مساراً")
        points = []
        for item in data.get("data") or []:
            try:
                lat, lon = float(item.get("lat")), float(item.get("lng"))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue
                points.append({
                    "latitude": lat, "longitude": lon,
                    "course_degrees": item.get("course"),
                    "speed_knots": item.get("speed"),
                    "observed_at": item.get("time")
                })
            except (TypeError, ValueError):
                continue
        points.sort(key=lambda x: x.get("observed_at") or "")
        return {
            "provider": "MyShipTracking",
            "status": "online" if points else "empty",
            "mmsi": mmsi, "days_requested": days,
            "timegroup_minutes": timegroup,
            "count": len(points), "points": points,
            "credit_charged": response.headers.get("X-Credit-Charged"),
            "source_url": "https://api.myshiptracking.com/docs/vessel-historical-track-api",
            "message": None if points else "لا توجد نقاط مسار تاريخية متاحة لهذه السفينة ضمن الفترة المحددة."
        }
    except HTTPException:
        raise
    except Exception as exc:
        print("MYSHIPTRACKING TRACK ERROR:", repr(exc))
        raise HTTPException(502, "تعذر جلب مسار السفينة من MyShipTracking: " + str(exc)[:160])


# ===== Unified source health and normalized live feeds =====
SOURCE_HEALTH = {}
def record_source_health(source, source_url, status, confidence, observed_at=None, fetched_at=None, count=None, detail=None):
    SOURCE_HEALTH[source] = {"source":source,"source_url":source_url,"observed_at":observed_at,"fetched_at":fetched_at or datetime.now(timezone.utc).isoformat(),"status":status,"confidence":confidence,"count":count,"detail":detail}

@app.get("/api/sources/health")
def source_health():
    now = datetime.now(timezone.utc)
    result = []
    for name, url, ttl in [("ADSB.lol","https://www.adsb.lol/docs/open-data/api",60),("OpenSky Network","https://opensky-network.org/",90),("Open Waters AIS","wss://ais.openwaters.io/v1/stream",120),("Digitraffic","https://meri.digitraffic.fi/api/ais/v1/locations",90),("MyShipTracking","https://api.myshiptracking.com/docs/vessels-in-zone",90),("AIS provider",os.getenv("AIS_UPSTREAM_WS_URL",""),45),("NASA EONET","https://eonet.gsfc.nasa.gov/",1800),("OpenEye Cameras","https://openeye.cam/docs",600)]:
        row = dict(SOURCE_HEALTH.get(name) or {"source":name,"source_url":url,"observed_at":None,"fetched_at":None,"status":"unconfigured" if name=="AIS provider" and not url else "unknown","confidence":"none","count":None,"detail":"لم يُسجل اتصال بعد"})
        if name == "MyShipTracking" and not os.getenv("MYSHIPTRACKING_API_KEY", "").strip() and name not in SOURCE_HEALTH:
            row.update({"status":"unconfigured","confidence":"none","count":None,"detail":"يتطلب MYSHIPTRACKING_API_KEY؛ لم يُرسل طلب إلى المزود"})
        if name == "Open Waters AIS":
            state = OPENWATERS_STATE
            last_message = state.get("last_message_at")
            age_message = None
            if last_message:
                try: age_message = max(0, int((now-datetime.fromisoformat(last_message.replace("Z","+00:00"))).total_seconds()))
                except Exception: pass
            if state.get("connected") and age_message is not None and age_message <= OPENWATERS_STALE_SECONDS:
                ow_status, ow_detail = "online", "اتصال حي مع استقبال مواقع AIS"
            elif state.get("connected"):
                ow_status, ow_detail = "connected_no_recent_positions", "الاتصال قائم لكن لم تصل مواقع سفن حديثة"
            elif state.get("connecting"):
                ow_status, ow_detail = "connecting", "جارٍ إنشاء اتصال WebSocket"
            elif state.get("last_error"):
                ow_status, ow_detail = "offline", str(state.get("last_error"))[:250]
            else:
                ow_status, ow_detail = "offline", "لا يوجد اتصال نشط بمزود Open Waters"
            row.update({"status":ow_status,"confidence":"community-AIS-live" if age_message is not None else "none",
                        "count":len(state.get("vessels") or {}),"observed_at":last_message,
                        "fetched_at":now.isoformat(),"detail":ow_detail,
                        "role":state.get("role"),"limits":state.get("limits") or {},
                        "last_control_type":state.get("last_control_type")})
        if name == "MyShipTracking" and MYSHIPTRACKING_PAYMENT_BLOCKED_UNTIL and max(MYSHIPTRACKING_PAYMENT_BLOCKED_UNTIL.values()) > time.time():
            row.update({"status":"payment_required","confidence":"none","count":0,
                        "fetched_at":now.isoformat(),"detail":"مزود MyShipTracking أعاد 402 Payment Required؛ أوقفت إعادة المحاولة مؤقتاً"})
        fetched = row.get("fetched_at")
        if fetched:
            try:
                age = (now-datetime.fromisoformat(fetched.replace("Z","+00:00"))).total_seconds()
                row["age_seconds"] = max(0,int(age))
                if age > ttl and row["status"] in ("online", "partial"): row["status"]="stale"
            except Exception: row["age_seconds"] = None
        else: row["age_seconds"] = None
        row["max_age_seconds"] = ttl
        result.append(row)
    result.append({"source":"Satellite imagery","source_url":"","observed_at":None,"fetched_at":None,"status":"unconfigured","confidence":"none","count":None,"detail":"لا يوجد مزود صور أقمار صناعية موصول حالياً","age_seconds":None,"max_age_seconds":None})
    return {"sources":result,"fetched_at":now.isoformat()}

@app.get("/api/live/aircraft/stream")
async def aircraft_sse(lat: float=24, lon: float=45, radius: int=150):
    async def events():
        while True:
            try:
                payload = await live_aircraft(lat=lat,lon=lon,radius=radius)
                fetched = datetime.now(timezone.utc).isoformat()
                normalized = {"source":"ADSB.lol","source_url":payload.get("source_url"),"observed_at":payload.get("updated_at"),"fetched_at":fetched,"status":"online","confidence":"source-reported","count":payload.get("count",0),"data":payload}
                record_source_health("ADSB.lol",normalized["source_url"],"online",normalized["confidence"],normalized["observed_at"],fetched,normalized["count"])
                yield "data: "+json.dumps(normalized,ensure_ascii=False)+"\n\n"
            except Exception as exc:
                record_source_health("ADSB.lol","https://www.adsb.lol/docs/open-data/api","offline","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=str(exc))
                yield "event: source_error\ndata: "+json.dumps({"source":"ADSB.lol","status":"offline","detail":"مصدر الطيران غير متاح"},ensure_ascii=False)+"\n\n"
            await asyncio.sleep(20)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

@app.websocket("/ws/ais")
async def ais_websocket(websocket: WebSocket):
    await websocket.accept()
    upstream_url=os.getenv("AIS_UPSTREAM_WS_URL","").strip()
    api_key=os.getenv("AIS_API_KEY","").strip()
    if not upstream_url:
        await websocket.send_json({"source":"AIS","status":"unconfigured","confidence":"none","detail":"AIS_UPSTREAM_WS_URL وAIS_API_KEY غير مضبوطين في إعدادات الخادم"})
        await websocket.close(code=1013)
        return
    try:
        import websockets
        headers={"Authorization":f"Bearer {api_key}"} if api_key else {}
        async with websockets.connect(upstream_url,additional_headers=headers,open_timeout=12,ping_interval=20,ping_timeout=20) as upstream:
            record_source_health("AIS provider",upstream_url,"online","provider-reported",fetched_at=datetime.now(timezone.utc).isoformat())
            async for message in upstream:
                fetched=datetime.now(timezone.utc).isoformat()
                try:
                    parsed=json.loads(message)
                    observed=(parsed.get("timestamp") or parsed.get("observed_at")) if isinstance(parsed,dict) else None
                except Exception: parsed,observed=message,None
                await websocket.send_json({"source":"AIS provider","source_url":upstream_url,"observed_at":observed,"fetched_at":fetched,"status":"online","confidence":"provider-reported","data":parsed})
    except WebSocketDisconnect: return
    except Exception as exc:
        record_source_health("AIS provider",upstream_url,"offline","none",fetched_at=datetime.now(timezone.utc).isoformat(),detail=str(exc))
        try:
            await websocket.send_json({"source":"AIS provider","status":"offline","confidence":"none","detail":"تعذر الاتصال بمزود AIS"})
            await websocket.close(code=1011)
        except Exception: pass

# ===== NASA EONET public natural-events feed =====
EONET_CACHE = {"expires": 0, "payload": None}

@app.get("/api/live/earth-events")
async def live_earth_events():
    now = time.time()
    if EONET_CACHE["payload"] is not None and EONET_CACHE["expires"] > now:
        cached = dict(EONET_CACHE["payload"])
        cached["cached"] = True
        return cached
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            response = await client.get("https://eonet.gsfc.nasa.gov/api/v3/events", params={"status": "open", "limit": 200}, headers={"User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"})
            response.raise_for_status()
            data = response.json()
        events = []
        for item in data.get("events", []):
            geometries = item.get("geometry") or []
            if not geometries:
                continue
            geometry = geometries[-1]
            coords = geometry.get("coordinates") or []
            if geometry.get("type") != "Point" or len(coords) < 2:
                continue
            try:
                lon, lat = float(coords[0]), float(coords[1])
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    continue
            except (TypeError, ValueError):
                continue
            cats = item.get("categories") or []
            sources = item.get("sources") or []
            events.append({"title": item.get("title", "Natural event"), "category": (cats[0].get("title") if cats else "Natural event"), "date": geometry.get("date"), "latitude": lat, "longitude": lon, "source_url": sources[0].get("url") if sources else None, "url": item.get("link")})
        payload = {"events": events, "source": "NASA EONET", "source_url": "https://eonet.gsfc.nasa.gov/", "fetched_at": datetime.now(timezone.utc).isoformat(), "cached": False, "stale": False}
        record_source_health("NASA EONET", payload["source_url"], "online", "provider-reported", payload["fetched_at"], payload["fetched_at"], len(events))
        EONET_CACHE.update({"expires": now + 900, "payload": payload})
        return payload
    except Exception as exc:
        print("NASA EONET ERROR:", repr(exc))
        fetched = datetime.now(timezone.utc).isoformat()
        if EONET_CACHE["payload"] is not None:
            stale = dict(EONET_CACHE["payload"])
            stale["cached"] = True
            stale["stale"] = True
            record_source_health("NASA EONET", "https://eonet.gsfc.nasa.gov/", "stale", "cached",
                                 stale.get("fetched_at"), fetched, len(stale.get("events") or []), str(exc)[:250])
            return stale
        record_source_health("NASA EONET", "https://eonet.gsfc.nasa.gov/", "offline", "none",
                             fetched_at=fetched, detail=str(exc)[:250])
        raise HTTPException(502, "تعذر الاتصال بمصدر NASA EONET")

BROADCAST_CACHE = {"expires": 0, "payload": None}
BROADCAST_CHANNELS = {
    "Bloomberg": ("bloomberg",), "Sky News": ("sky news",),
    "Euronews": ("euronews",), "DW": ("dw news", "deutsche welle"),
    "CNN": ("cnn headlines", "cnn international", "cnn"),
    "France 24": ("france 24",), "Al Arabiya": ("al arabiya",),
    "Al Jazeera": ("al jazeera english", "al jazeera"),
    "LiveNOW from FOX": ("livenow from fox", "livenow fox")
}

@app.get("/api/live/broadcasts")
async def live_broadcasts():
    now = time.time()
    if BROADCAST_CACHE["payload"] is not None and BROADCAST_CACHE["expires"] > now:
        return BROADCAST_CACHE["payload"]
    try:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            response = await client.get("https://live-news-api.tk.gg/api/channels", headers={"Accept": "application/json", "User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"})
            response.raise_for_status()
            data = response.json()
        found = {}
        for item in data if isinstance(data, list) else []:
            title = str(item.get("channelTitle", "")).strip()
            normalized = title.casefold()
            match = next((name for name, aliases in BROADCAST_CHANNELS.items() if any(alias in normalized for alias in aliases)), None)
            video_id = str(item.get("videoId", "")).strip()
            if match and video_id and all(c.isalnum() or c in "_-" for c in video_id):
                found[match] = {"name": match, "video_id": video_id, "title": str(item.get("title", "")), "channel_title": title, "viewers": (item.get("liveData") or {}).get("concurrentViewers"), "live": True}
        channels = [found.get(name, {"name": name, "video_id": "", "title": "", "channel_title": "", "viewers": None, "live": False}) for name in BROADCAST_CHANNELS]
        payload = {"channels": channels, "live_count": len(found), "source": "Live News API; official YouTube embeds", "source_url": "https://live-news-api.tk.gg/api/channels", "updated_at": datetime.now(timezone.utc).isoformat()}
        BROADCAST_CACHE.update({"expires": now + 300, "payload": payload})
        return payload
    except Exception as exc:
        print("BROADCAST SOURCE ERROR:", repr(exc))
        if BROADCAST_CACHE["payload"] is not None:
            stale = dict(BROADCAST_CACHE["payload"]); stale["stale"] = True; return stale
        raise HTTPException(502, "تعذر جلب حالة البث المباشر")


# ===== كاميرات الويب العامة عبر Windy Webcams API =====
WEBCAMS_CACHE = {}

def normalize_windy_camera(item):
    loc = item.get("location") or {}
    player = item.get("player") or {}
    urls = item.get("urls") or {}
    images = item.get("images") or {}
    current_image = images.get("current") or {}
    try:
        lat = float(loc.get("latitude")); lon = float(loc.get("longitude"))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180): return None
    except (TypeError, ValueError):
        return None
    live_url = player.get("live") if isinstance(player.get("live"), str) else ""
    day_url = player.get("day") if isinstance(player.get("day"), str) else ""
    live_available = bool(live_url)
    return {
        "id": str(item.get("webcamId") or item.get("id") or ""),
        "title": str(item.get("title") or "كاميرا عامة"),
        "lat": lat, "lon": lon,
        "city": str(loc.get("city") or ""),
        "country": str(loc.get("country") or ""),
        "region": str(loc.get("region") or ""),
        "categories": item.get("categories") or [],
        "status": str(item.get("status") or "unknown"),
        "last_updated": item.get("lastUpdatedOn"),
        "live_available": live_available,
        "player_url": live_url or day_url or "",
        "image_url": current_image.get("icon") or current_image.get("preview") or "",
        "detail_url": urls.get("detail") or "",
        "source": "Windy Webcams"
    }


OPEN_EYE_CAMERA_CACHE = {}

@app.get("/api/live/cameras")
async def live_public_cameras(west: float = -180, south: float = -85, east: float = 180, north: float = 85, zoom: int = 4):
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -85 <= south <= 85 and -85 <= north <= 85 and south < north):
        raise HTTPException(400, "نطاق الخريطة غير صالح")
    zoom = max(1, min(18, zoom))
    key = (round(west, 2), round(south, 2), round(east, 2), round(north, 2), zoom)
    now = time.time()
    cached = OPEN_EYE_CAMERA_CACHE.get(key)
    if cached and cached["expires"] > now:
        payload = dict(cached["payload"]); payload["cached"] = True; return payload
    try:
        async with httpx.AsyncClient(timeout=22, follow_redirects=True) as client:
            response = await client.get("https://api.openeye.cam/v1/catalog/map",
                params={"bbox": f"{west},{south},{east},{north}", "zoom": zoom, "cluster": "auto", "limit": 500},
                headers={"Accept": "application/json", "User-Agent": "YOSIN-Ar-Public-Camera-Map/1.0"})
            response.raise_for_status()
            data = response.json()
        items = []
        for row in data.get("items", []):
            try:
                lat, lon = float(row.get("lat")), float(row.get("lon"))
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    items.append({"id": str(row.get("id") or ""), "title": str(row.get("title") or row.get("handle") or "كاميرا عامة"), "lat": lat, "lon": lon, "category": str(row.get("category") or "public"), "count": 1, "kind": "camera", "source": "OpenEye"})
            except (TypeError, ValueError): continue
        for row in data.get("clusters", []):
            try:
                lat, lon = float(row.get("lat")), float(row.get("lon"))
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    items.append({"id": str(row.get("id") or ""), "title": "مجموعة كاميرات", "lat": lat, "lon": lon, "category": "cluster", "count": int(row.get("count") or 0), "kind": "cluster", "source": "OpenEye"})
            except (TypeError, ValueError): continue
        payload = {"available": True, "items": items, "total": data.get("total", len(items)), "free": data.get("free"), "mode": data.get("mode", "items"), "source": "OpenEye public camera catalogue", "source_url": "https://openeye.cam/docs", "updated_at": datetime.now(timezone.utc).isoformat(), "cached": False}
        record_source_health("OpenEye Cameras", payload["source_url"], "online", "provider-reported",
                             payload["updated_at"], payload["updated_at"], payload["total"])
        OPEN_EYE_CAMERA_CACHE[key] = {"expires": now + 180, "payload": payload}
        return payload
    except Exception as exc:
        print("PUBLIC CAMERA MAP ERROR:", repr(exc))
        fetched = datetime.now(timezone.utc).isoformat()
        if cached:
            stale = dict(cached["payload"]); stale["stale"] = True
            record_source_health("OpenEye Cameras", "https://openeye.cam/docs", "stale", "cached",
                                 stale.get("updated_at"), fetched, stale.get("total", len(stale.get("items") or [])), str(exc)[:250])
            return stale
        record_source_health("OpenEye Cameras", "https://openeye.cam/docs", "offline", "none",
                             fetched_at=fetched, detail=str(exc)[:250])
        raise HTTPException(502, "تعذر الاتصال بفهرس الكاميرات العامة")

@app.get("/api/live/cameras/{camera_id}")
async def live_public_camera_detail(camera_id: str):
    if not camera_id or len(camera_id) > 180 or not all(c.isalnum() or c in "_-" for c in camera_id):
        raise HTTPException(400, "معرّف كاميرا غير صالح")
    try:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            response = await client.get(f"https://api.openeye.cam/v1/catalog/{camera_id}", headers={"Accept": "application/json", "User-Agent": "YOSIN-Ar-Public-Camera-Map/1.0"})
            response.raise_for_status()
            data = response.json()
        item = data.get("item") or data.get("camera") or data
        view = item.get("view") or {}
        redistribution = item.get("redistribution") or {}
        attribution = redistribution.get("attribution") or {}
        return {"id": camera_id, "title": item.get("title") or item.get("name") or item.get("handle") or "كاميرا عامة",
            "category": item.get("category"), "live": item.get("live"), "last_frame_age_s": item.get("last_frame_age_s"),
            "frame_ts": item.get("frame_ts"), "view": view, "preview_url": item.get("preview_url"),
            "redistribution": redistribution, "attribution": attribution,
            "source": attribution.get("name") or item.get("source") or "OpenEye camera directory",
            "source_url": attribution.get("url") or item.get("source_url") or item.get("url"),
            "updated_at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        print("PUBLIC CAMERA DETAIL ERROR:", repr(exc))
        raise HTTPException(502, "تعذر جلب تفاصيل الكاميرا من المصدر")

@app.get("/api/live/webcams")
async def live_webcams(limit: int = 50, offset: int = 0):
    if not (1 <= limit <= 50) or not (0 <= offset <= 1000):
        raise HTTPException(400, "حدود طلب الكاميرات غير صالحة")
    api_key = os.getenv("WINDY_WEBCAMS_API_KEY", "").strip()
    if not api_key:
        return {"available": False, "requires_key": True, "cameras": [], "loaded": 0, "total": None,
                "source": "Windy Webcams API", "source_url": "https://api.windy.com/webcams/docs",
                "message": "يتطلب هذا المصدر مفتاح WINDY_WEBCAMS_API_KEY؛ لم يتم عرض نقاط تقديرية."}
    cache_key = (limit, offset)
    now = time.time()
    cached = WEBCAMS_CACHE.get(cache_key)
    if cached and cached["expires"] > now: return cached["payload"]
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            response = await client.get("https://api.windy.com/webcams/api/v3/webcams",
                params={"limit": limit, "offset": offset, "include": "categories,images,location,player,urls", "lang": "en"},
                headers={"x-windy-api-key": api_key, "Accept": "application/json", "User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"})
            response.raise_for_status(); data = response.json()
        rows = data if isinstance(data, list) else (data.get("webcams") or data.get("result", {}).get("webcams") or data.get("data") or [])
        cameras = [x for x in (normalize_windy_camera(v) for v in rows) if x and x["id"]]
        total = data.get("total") if isinstance(data, dict) else None
        if total is None and isinstance(data, dict): total = (data.get("result") or {}).get("total")
        payload = {"available": True, "requires_key": False, "cameras": cameras, "loaded": len(cameras), "total": total,
                   "offset": offset, "limit": limit, "source": "Windy Webcams API", "source_url": "https://api.windy.com/webcams/docs",
                   "updated_at": datetime.now(timezone.utc).isoformat(), "stale": False}
        WEBCAMS_CACHE[cache_key] = {"expires": now + 300, "payload": payload}
        return payload
    except Exception as exc:
        print("WEBCAMS SOURCE ERROR:", repr(exc))
        if cached:
            stale = dict(cached["payload"]); stale["stale"] = True; return stale
        raise HTTPException(502, "تعذر الاتصال بمصدر كاميرات الويب")

@app.get("/api/live/webcams/{webcam_id}")
async def live_webcam_detail(webcam_id: str):
    api_key = os.getenv("WINDY_WEBCAMS_API_KEY", "").strip()
    if not api_key: raise HTTPException(503, "مفتاح مصدر الكاميرات غير مضبوط")
    if not webcam_id.isalnum(): raise HTTPException(400, "معرّف كاميرا غير صالح")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(f"https://api.windy.com/webcams/api/v3/webcams/{webcam_id}",
                params={"include": "categories,location,player,urls", "lang": "en"},
                headers={"x-windy-api-key": api_key, "Accept": "application/json"})
            response.raise_for_status(); data = response.json()
        item = data.get("webcam") or data.get("result") or data
        camera = normalize_windy_camera(item)
        if not camera: raise HTTPException(404, "بيانات الكاميرا غير متاحة")
        return camera
    except HTTPException: raise
    except Exception as exc:
        print("WEBCAM DETAIL ERROR:", repr(exc)); raise HTTPException(502, "تعذر جلب تفاصيل الكاميرا")

FX_CACHE = {"expires": 0, "payload": None}
CYBER_CACHE = {"expires": 0, "payload": None}

@app.get("/api/live/fx")
async def live_fx():
    now = time.time()
    if FX_CACHE["payload"] is not None and FX_CACHE["expires"] > now:
        return FX_CACHE["payload"]
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get("https://api.frankfurter.dev/v2/rates", params={"base": "USD", "quotes": "EUR,GBP,JPY,SAR,EGP,YER"})
            response.raise_for_status()
            rows = response.json()
        payload = {"base": "USD", "rates": rows, "date": max((x.get("date", "") for x in rows), default=""), "source": "Frankfurter", "source_url": "https://frankfurter.dev/", "updated_at": datetime.now(timezone.utc).isoformat()}
        FX_CACHE.update({"expires": now + 3600, "payload": payload})
        return payload
    except Exception as exc:
        print("FX SOURCE ERROR:", repr(exc))
        if FX_CACHE["payload"] is not None:
            stale = dict(FX_CACHE["payload"]); stale["stale"] = True; return stale
        raise HTTPException(502, "تعذر الاتصال بمصدر أسعار الصرف المرجعية")

@app.get("/api/live/cyber")
async def live_cyber():
    now = time.time()
    if CYBER_CACHE["payload"] is not None and CYBER_CACHE["expires"] > now:
        return CYBER_CACHE["payload"]
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
            response = await client.get("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", headers={"User-Agent": "YOSIN-Ar-Open-Source-Monitor/1.0"})
            response.raise_for_status()
            data = response.json()
        items = sorted(data.get("vulnerabilities", []), key=lambda x: x.get("dateAdded", ""), reverse=True)[:8]
        payload = {"count": data.get("count", len(data.get("vulnerabilities", []))), "version": data.get("catalogVersion", ""), "dateReleased": data.get("dateReleased", ""), "items": items, "source": "CISA KEV", "source_url": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog", "updated_at": datetime.now(timezone.utc).isoformat()}
        CYBER_CACHE.update({"expires": now + 3600, "payload": payload})
        return payload
    except Exception as exc:
        print("CYBER SOURCE ERROR:", repr(exc))
        if CYBER_CACHE["payload"] is not None:
            stale = dict(CYBER_CACHE["payload"]); stale["stale"] = True; return stale
        raise HTTPException(502, "تعذر الاتصال بفهرس CISA KEV")

@app.get("/api/monitor-sources")
def public_monitor_sources(s: Session = Depends(get_db)):
    rows = s.scalars(select(MonitorSource).where(MonitorSource.active == True).order_by(MonitorSource.id.desc())).all()
    return [obj(x, ["id","name","kind","url","description","active","created_at"]) for x in rows]

@app.get("/api/admin/monitor-sources")
def admin_monitor_sources(s: Session = Depends(get_db), u=Depends(admin)):
    rows = s.scalars(select(MonitorSource).order_by(MonitorSource.id.desc())).all()
    return [obj(x, ["id","name","kind","url","description","active","created_at"]) for x in rows]

@app.post("/api/admin/monitor-sources")
def add_monitor_source(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    name = str(d.get("name", "")).strip()
    url = str(d.get("url", "")).strip()
    kind = str(d.get("kind", "news")).strip()
    if len(name) < 2 or not url.startswith(("https://", "http://")):
        raise HTTPException(400, "اسم المصدر ورابط HTTP/HTTPS صالح مطلوبان")
    if kind not in ("news", "camera", "stream", "preview", "data"):
        raise HTTPException(400, "نوع المصدر غير صالح")
    x = MonitorSource(name=name, kind=kind, url=url, description=str(d.get("description", "")).strip(), active=True)
    s.add(x); s.commit(); s.refresh(x); log(s, "إضافة مصدر مراقبة", name)
    return obj(x, ["id","name","kind","url","description","active","created_at"])

@app.patch("/api/admin/monitor-sources/{source_id}")
def toggle_monitor_source(source_id: int, d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(MonitorSource, source_id)
    if not x: raise HTTPException(404, "المصدر غير موجود")
    x.active = bool(d.get("active", x.active))
    s.commit(); log(s, "تحديث حالة مصدر مراقبة", x.name)
    return obj(x, ["id","name","kind","url","description","active","created_at"])

@app.delete("/api/admin/monitor-sources/{source_id}")
def delete_monitor_source(source_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(MonitorSource, source_id)
    if not x: raise HTTPException(404, "المصدر غير موجود")
    s.delete(x); s.commit(); log(s, "حذف مصدر مراقبة", x.name)
    return {"ok": True}

@app.get("/api/sources")
def sources(s: Session = Depends(get_db), u=Depends(admin)):
    return [obj(x, ["id","name","url","source_type","reliability","notes"]) for x in s.scalars(select(Source).order_by(Source.id.desc())).all()]

@app.get("/api/admin/source-blocks")
def list_source_blocks(s: Session = Depends(get_db), u=Depends(admin)):
    return [{"id": x.id, "domain": x.domain, "source_name": x.source_name, "reason": x.reason,
             "created_by": x.created_by, "created_at": x.created_at.isoformat() if x.created_at else ""}
            for x in s.scalars(select(SourceBlock).order_by(SourceBlock.id.desc())).all()]

@app.post("/api/admin/source-blocks/from-event/{event_id}")
def block_event_source(event_id: int, d: dict = None, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, event_id)
    if not x: raise HTTPException(404, "الخبر غير موجود")
    domain = source_domain(x.publisher_url or x.source_url)
    name = (x.source_name or "").strip()
    # A feed aggregator is not the publisher: never block its shared domain
    # when the editorial action targets one publisher carried by that aggregator.
    if is_news_aggregator_domain(domain):
        domain = ""
    if not domain and not name: raise HTTPException(400, "تعذر تحديد هوية المصدر؛ لا يمكن حظره بأمان.")
    existing = s.scalars(select(SourceBlock)).all()
    if any((domain and b.domain == domain) or (name and normalized_source_name(b.source_name) == normalized_source_name(name)) for b in existing):
        raise HTTPException(409, "المصدر محظور بالفعل.")
    reason = str((d or {}).get("reason", "حظر تحريري بقرار الأدمن")).strip()[:2000]
    block = SourceBlock(domain=domain, source_name=name, reason=reason, created_by=str(u)[:120])
    s.add(block)
    purge = bool((d or {}).get("remove_existing", True))
    removed = 0
    if purge:
        rows = s.scalars(select(Event)).all()
        for row in rows:
            row_domain = source_domain(row.publisher_url or row.source_url)
            row_name = normalized_source_name(row.source_name)
            if (domain and row_domain and (row_domain == domain or row_domain.endswith("." + domain))) or (name and row_name == normalized_source_name(name)):
                s.delete(row); removed += 1
    s.commit()
    log(s, "حظر مصدر إخباري", (domain or name) + "؛ حذف " + str(removed) + " خبر")
    return {"ok": True, "domain": domain, "source_name": name, "removed_events": removed}

@app.delete("/api/admin/source-blocks/{block_id}")
def unblock_source(block_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    block = s.get(SourceBlock, block_id)
    if not block: raise HTTPException(404, "قاعدة الحظر غير موجودة")
    label = block.domain or block.source_name
    s.delete(block); s.commit(); log(s, "رفع حظر مصدر إخباري", label)
    return {"ok": True}

@app.get("/api/verifications")
def verifications(s: Session = Depends(get_db), u=Depends(admin)):
    return [obj(x, ["id","claim","verdict","evidence","analyst","created_at"]) for x in s.scalars(select(Verification).order_by(Verification.id.desc())).all()]

@app.get("/api/alerts")
def alerts(s: Session = Depends(get_db), u=Depends(admin)):
    return [obj(x, ["id","title","details","severity","acknowledged","created_at"]) for x in s.scalars(select(Alert).order_by(Alert.id.desc())).all()]

@app.get("/api/assessments")
def assessments(s: Session = Depends(get_db), u=Depends(admin)):
    now = datetime.now(timezone.utc)
    rows = s.scalars(select(Assessment).order_by(Assessment.assessed_at.desc(), Assessment.id.desc()).limit(200)).all()
    result = []
    for row in rows:
        item = obj(row, ["id","region","title","level","status","confidence","evidence","assessed_at","expires_at","analyst","created_at"])
        try:
            item["source_urls"] = json.loads(row.source_urls or "[]")
        except (TypeError, ValueError):
            item["source_urls"] = []
        try:
            expiry = datetime.fromisoformat((row.expires_at or "").replace("Z", "+00:00")) if row.expires_at else None
            item["expired"] = bool(expiry and expiry < now)
        except ValueError:
            item["expired"] = True
        result.append(item)
    return result

# ===== كتابة — تتطلب صلاحية =====
@app.get("/api/admin/custom-events")
def list_custom_events(s: Session = Depends(get_db), u=Depends(admin)):
    rows = s.scalars(select(Event).where(Event.category == "حدث مخصص").order_by(Event.id.desc()).limit(500)).all()
    return [obj(x, EVENT_KEYS) for x in rows]


@app.post("/api/admin/custom-events")
def create_custom_event(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    title = str(d.get("title") or d.get("name") or "").strip()
    if len(title) < 3: raise HTTPException(400, "اسم الحدث مطلوب")
    try:
        lat, lon = float(d.get("latitude", d.get("lat"))), float(d.get("longitude", d.get("lon")))
    except (TypeError, ValueError):
        raise HTTPException(400, "الإحداثيات مطلوبة ويجب أن تكون أرقاماً")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "الإحداثيات خارج النطاق الجغرافي الصحيح")
    layer_id = str(d.get("layer_id") or "hotspots").strip()[:80]
    if not layer_id or not all(ch.isalnum() or ch in "_-" for ch in layer_id):
        layer_id = "hotspots"
    x = Event(
        title=title[:500], summary=str(d.get("summary") or d.get("detail") or "")[:10000],
        category="حدث مخصص", country=str(d.get("country") or "")[:120],
        location=str(d.get("location") or "")[:250], latitude=str(lat), longitude=str(lon),
        source_name="YOSIN Ar · لوحة الإدارة", source_url=str(d.get("source_url") or "")[:2000],
        ingestion_source="admin_custom:" + layer_id,
        confidence=str(d.get("confidence") or "غير متحقق")[:40], status="قيد المراجعة",
        workflow_status="review", ticker_status="hidden", ticker_channels="[]",
        risk_level=str(d.get("risk_level") or "low")[:20], ingested_at=utc_stamp()
    )
    s.add(x); s.commit(); s.refresh(x)
    log(s, "إضافة حدث مخصص", f"#{x.id} · {x.title} · {lat},{lon} · {u}")
    return obj(x, EVENT_KEYS)


@app.delete("/api/admin/custom-events/{event_id}")
def delete_custom_event(event_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, event_id)
    if not x or x.category != "حدث مخصص": raise HTTPException(404, "الحدث المخصص غير موجود")
    title = x.title
    s.delete(x); s.commit()
    log(s, "حذف حدث مخصص", f"#{event_id} · {title} · {u}")
    return {"ok": True}


@app.post("/api/events")
def add_event(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    values = _validated_event_editorial_payload(d)
    if len(str(values.get("title", "")).strip()) < 3: raise HTTPException(400, "العنوان مطلوب")
    x = Event(**values, workflow_status="review", ticker_status="hidden", ticker_channels="[]")
    s.add(x); s.commit(); s.refresh(x)
    log(s, "إضافة حدث", x.title); return obj(x, EVENT_KEYS)


@app.post("/api/admin/events/{event_id}/revision")
def create_event_revision(event_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    original = s.get(Event, event_id)
    if not original:
        raise HTTPException(404, "الخبر غير موجود")
    if original.workflow_status != "approved" or original.ticker_status != "published":
        raise HTTPException(409, "إنشاء مسودة تعديل متاح للنسخة المنشورة الحالية فقط")
    values = {key: getattr(original, key) for key in EVENT_EDITABLE_FIELDS}
    values.pop("status", None)
    values.pop("risk_level", None)
    revision = Event(
        **values,
        status="قيد المراجعة",
        workflow_status="review",
        ticker_status="hidden",
        ticker_channels="[]",
        ticker_published_at="",
        ingestion_source=f"admin_revision_of:{original.id}",
        ingested_at=utc_stamp(),
        review_notes="",
        reviewed_by="",
        reviewed_at="",
        publisher_article_url=original.publisher_article_url,
        publisher_verified_published_at=original.publisher_verified_published_at,
        publisher_verified_updated_at=original.publisher_verified_updated_at,
        publisher_date_checked_at=original.publisher_date_checked_at,
        publisher_date_status=original.publisher_date_status,
        risk_level=original.risk_level,
    )
    try:
        s.add(revision)
        s.flush()
        source_rows = s.scalars(select(EventSource).where(EventSource.event_id == original.id)).all()
        for row in source_rows:
            s.add(EventSource(
                event_id=revision.id,
                source_name=row.source_name,
                source_url=row.source_url,
                publisher_url=row.publisher_url,
                ingestion_source=row.ingestion_source,
                published_at=row.published_at,
            ))
        s.add(Audit(action="إنشاء مسودة تعديل خبر", details=f"#{revision.id} من النسخة المنشورة #{original.id} · المدير: {u}"))
        s.commit()
    except Exception:
        s.rollback()
        raise
    s.refresh(revision)
    return obj(revision, EVENT_KEYS)

@app.put("/api/events/{i}")
def edit_event(i: int, d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, i)
    if not x: raise HTTPException(404, "غير موجود")
    values = _validated_event_editorial_payload(d)
    if values and _ordinary_put_is_blocked(x):
        raise HTTPException(409, "لا يمكن تعديل خبر منشور عبر PUT؛ استخدم مسار مراجعة تحريرية معتمد")
    for k, value in values.items():
        setattr(x, k, value)
    s.commit(); log(s, "تعديل خبر", f"#{i} · {x.title[:240]} · تصنيف: {x.category} · مراجعة: {x.workflow_status} · شريط: {x.ticker_status}"); return obj(x, EVENT_KEYS)

@app.delete("/api/events/{i}")
def del_event(i: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, i)
    if not x: raise HTTPException(404, "غير موجود")
    deleted_title = x.title
    s.delete(x); s.commit(); log(s, "حذف خبر", f"#{i} · {deleted_title[:240]}"); return {"ok": True}

@app.post("/api/sources")
def add_source(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    if not d.get("name"): raise HTTPException(400, "اسم المصدر مطلوب")
    x = Source(name=d["name"], url=d.get("url",""), source_type=d.get("source_type","إعلام"), reliability=d.get("reliability","غير مصنف"), notes=d.get("notes",""))
    s.add(x); s.commit(); s.refresh(x); log(s, "إضافة مصدر", x.name)
    return obj(x, ["id","name","url","source_type","reliability","notes"])

@app.delete("/api/sources/{i}")
def del_source(i: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Source, i)
    if not x: raise HTTPException(404, "غير موجود")
    s.delete(x); s.commit(); log(s, "حذف مصدر", str(i)); return {"ok": True}

@app.post("/api/verifications")
def add_verification(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    if not d.get("claim"): raise HTTPException(400, "الادعاء مطلوب")
    x = Verification(claim=d["claim"], verdict=d.get("verdict","غير محسوم"), evidence=d.get("evidence",""), analyst=u, slug="yr-fc-" + secrets.token_hex(6), publication_status="draft")
    s.add(x); s.commit(); s.refresh(x); log(s, "تسجيل تحقق", x.verdict)
    return obj(x, ["id","claim","verdict","evidence","analyst","created_at"])

def _verification_payload(row, public=False):
    try:
        sources = json.loads(row.sources_json or "[]")
    except (TypeError, ValueError):
        sources = []
    fields = {
        "id": row.id, "slug": row.slug, "claim": row.claim, "verdict": row.verdict,
        "confirmed_facts": row.confirmed_facts, "unverified_claims": row.unverified_claims,
        "missing_evidence": row.missing_evidence, "methodology": row.methodology,
        "sources": sources, "report": row.report, "publication_status": row.publication_status,
        "research_status": getattr(row, "research_status", "not_started"), "automated_generated": bool(getattr(row, "automated_generated", False)),
        "published_at": row.published_at, "created_at": row.created_at.isoformat() if row.created_at else "",
    }
    if not public:
        fields.update({"evidence": row.evidence, "analyst": row.analyst, "reviewed_by": row.reviewed_by})
    return fields


@app.get("/api/fact-checks")
def public_fact_checks(s: Session = Depends(get_db)):
    rows = s.scalars(select(Verification).where(Verification.publication_status == "published").order_by(Verification.published_at.desc(), Verification.id.desc()).limit(100)).all()
    return [_verification_payload(row, public=True) for row in rows]


@app.get("/api/fact-checks/{slug}")
def public_fact_check(slug: str, s: Session = Depends(get_db)):
    row = s.scalar(select(Verification).where(Verification.slug == slug, Verification.publication_status == "published"))
    if not row:
        raise HTTPException(404, "مادة التحقق غير موجودة أو غير منشورة")
    return _verification_payload(row, public=True)


@app.get("/fact-checks", response_class=HTMLResponse)
def fact_checks_index():
    page = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#08121d"><title>مركز التحقق | رادار اليمن</title><style>body{margin:0;background:#08121d;color:#e8eef5;font-family:Tahoma,Arial,sans-serif;line-height:1.8}.wrap{max-width:1000px;margin:32px auto;padding:20px}.brand{color:#d9b76e;font-weight:bold}.card{background:#111f2d;border:1px solid #263b4d;border-radius:14px;padding:20px;margin:14px 0}.muted{color:#a8b7c6}a{color:#75cdb4}.verdict{color:#f1c879;font-weight:bold}</style></head><body><main class="wrap"><div class="brand">YR · YOSIN Ar</div><h1>مركز التحقق</h1><p class="muted">مواد تحقق منشورة، موثقة بالمصادر والمنهجية. لكل مادة رابط دائم وسجل أدلة.</p><div id="list">جارٍ تحميل المواد المنشورة…</div></main><script>const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));fetch('/api/fact-checks').then(r=>r.json()).then(rows=>{document.getElementById('list').innerHTML=rows.length?rows.map(x=>'<article class="card"><h2><a href="/fact-check/'+encodeURIComponent(x.slug)+'">'+esc(x.claim)+'</a></h2><div class="verdict">'+esc(x.verdict)+'</div><p>'+esc((x.report||'').slice(0,320))+'</p><small class="muted">'+esc(x.slug)+' · '+esc(x.published_at||'')+'</small></article>').join(''):'<p>لا توجد مواد تحقق منشورة حالياً.</p>'}).catch(()=>document.getElementById('list').textContent='تعذر تحميل مواد التحقق.');</script></body></html>"""
    return HTMLResponse(page)


@app.get("/fact-check/{slug}", response_class=HTMLResponse)
def fact_check_page(slug: str):
    page = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#08121d"><title>مادة تحقق | رادار اليمن</title><style>
    body{margin:0;background:#08121d;color:#e8eef5;font-family:Tahoma,Arial,sans-serif;line-height:1.8}.wrap{max-width:920px;margin:36px auto;padding:20px}.brand{color:#d9b76e;font-weight:bold;letter-spacing:2px}.panel{background:#111f2d;border:1px solid #263b4d;border-radius:14px;padding:24px;margin:18px 0}.muted{color:#a8b7c6}.verdict{font-size:22px;color:#d9b76e;font-weight:bold}.section{border-top:1px solid #263b4d;padding-top:12px;margin-top:18px}a{color:#75cdb4;overflow-wrap:anywhere}.share{display:inline-block;padding:9px 14px;border:1px solid #557084;border-radius:8px;text-decoration:none;margin:5px 0}.error{color:#ff9c9c}</style></head><body><main class="wrap"><div class="brand">YR · YOSIN Ar</div><h1>مادة تحقق مستقلة</h1><div id="content" class="panel">جارٍ تحميل ملف التحقق…</div></main><script>
    const slug=__SLUG__;const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    fetch('/api/fact-checks/'+encodeURIComponent(slug)).then(r=>{if(!r.ok)throw Error('مادة التحقق غير متاحة');return r.json()}).then(d=>{
    const sources=(d.sources||[]).map(s=>'<li><b>'+esc(s.source_type==='primary'?'مصدر أولي':'مصدر ثانوي')+'</b> · <a rel="noopener noreferrer" target="_blank" href="'+esc(s.url)+'">'+esc(s.title||s.publisher||s.url)+'</a><p class="muted">'+esc(s.publisher||'')+' · '+esc(s.notes||'')+'</p><p>'+esc(s.comparison||'')+'</p></li>').join('');
    document.title=esc(d.claim)+' | تحقق YR';document.getElementById('content').innerHTML='<div class="muted">رقم المادة: '+esc(d.slug)+' · المنهجية: '+esc(d.methodology)+'</div><h2>'+esc(d.claim)+'</h2><div class="verdict">'+esc(d.verdict)+'</div><p>'+esc(d.report)+'</p><div class="section"><h3>ما ثبت بالأدلة</h3><p>'+esc(d.confirmed_facts||'لم يُسجل بعد')+'</p></div><div class="section"><h3>ما بقي ادعاءً أو غير محسوم</h3><p>'+esc(d.unverified_claims||'لا توجد تفاصيل مسجلة')+'</p></div><div class="section"><h3>ما ينقص التحقق منه</h3><p>'+esc(d.missing_evidence||'لا توجد تفاصيل مسجلة')+'</p></div><div class="section"><h3>المصادر والأدلة</h3><ol>'+sources+'</ol></div><p class="muted">نُشرت المادة: '+esc(d.published_at||'غير محدد')+'</p><a class="share" href="/api/fact-checks/'+encodeURIComponent(slug)+'/card.svg">إنفوجرافيك المشاركة (SVG)</a> <a class="share" href="#" onclick="navigator.clipboard.writeText(location.href);return false">نسخ رابط المادة</a><div class="section"><h3>سجل التحديثات التحريرية</h3><ul id="history"><li>جارٍ تحميل السجل…</li></ul></div>';fetch('/api/fact-checks/'+encodeURIComponent(slug)+'/history').then(r=>r.ok?r.json():[]).then(items=>document.getElementById('history').innerHTML=items.map(x=>'<li>'+esc(x.action)+' · '+esc(x.created_at)+'</li>').join('')||'<li>لا توجد تحديثات منشورة مسجلة.</li>');
    }).catch(e=>document.getElementById('content').innerHTML='<p class="error">'+esc(e.message)+'</p>');
    </script></body></html>"""
    return HTMLResponse(page.replace("__SLUG__", json.dumps(slug, ensure_ascii=False)))


@app.get("/api/fact-checks/{slug}/history")
def public_fact_check_history(slug: str, s: Session = Depends(get_db)):
    row = s.scalar(select(Verification).where(Verification.slug == slug, Verification.publication_status == "published"))
    if not row:
        raise HTTPException(404, "مادة التحقق غير موجودة")
    revisions = s.scalars(select(FactCheckRevision).where(
        FactCheckRevision.verification_id == row.id
    ).order_by(FactCheckRevision.created_at.asc())).all()
    return [{"action": item.action, "created_at": item.created_at.isoformat() if item.created_at else ""} for item in revisions]


@app.get("/api/fact-checks/{slug}/card.svg")
def fact_check_card(slug: str, s: Session = Depends(get_db)):
    row = s.scalar(select(Verification).where(Verification.slug == slug, Verification.publication_status == "published"))
    if not row:
        raise HTTPException(404, "مادة التحقق غير موجودة")
    def svg_text(value):
        return escape(str(value or ""), quote=True)
    claim = svg_text(row.claim[:125])
    verdict = svg_text(row.verdict)
    ident = svg_text(row.slug)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630"><rect width="1200" height="630" fill="#08121d"/><rect x="28" y="28" width="1144" height="574" rx="28" fill="#111f2d" stroke="#d9b76e" stroke-width="3"/><text x="1100" y="105" fill="#d9b76e" font-size="42" font-family="Arial" font-weight="bold" text-anchor="end">YR · رادار اليمن</text><text x="1100" y="175" fill="#a8b7c6" font-size="28" font-family="Arial" text-anchor="end">مركز التحقق · مادة موثقة</text><text x="1100" y="270" fill="#ffffff" font-size="38" font-family="Arial" text-anchor="end">{claim}</text><rect x="730" y="345" width="370" height="90" rx="16" fill="#263b4d"/><text x="915" y="405" fill="#f1c879" font-size="38" font-family="Arial" font-weight="bold" text-anchor="middle">{verdict}</text><text x="1100" y="520" fill="#a8b7c6" font-size="22" font-family="Arial" text-anchor="end">المنهجية: YR-FV v1.0</text><text x="1100" y="560" fill="#a8b7c6" font-size="20" font-family="Arial" text-anchor="end">{ident} · yemen-radar</text></svg>'''
    return Response(content=svg, media_type="image/svg+xml", headers={"Cache-Control":"public, max-age=300"})


@app.get("/api/admin/fact-checks")
def admin_fact_checks(s: Session = Depends(get_db), u=Depends(admin)):
    rows = s.scalars(select(Verification).order_by(Verification.id.desc()).limit(300)).all()
    return [_verification_payload(row) for row in rows]


@app.post("/api/admin/fact-checks")
def create_fact_check(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    claim = str(d.get("claim") or "").strip()
    if len(claim) < 12:
        raise HTTPException(400, "يجب إدخال الادعاء كاملاً (12 حرفاً على الأقل)")
    sources = d.get("sources", [])
    if not isinstance(sources, list) or len(sources) > 40:
        raise HTTPException(400, "قائمة المصادر غير صالحة")
    clean_sources = []
    for source in sources:
        if not isinstance(source, dict):
            raise HTTPException(400, "صيغة المصدر غير صالحة")
        url = str(source.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            raise HTTPException(400, "كل مصدر يجب أن يتضمن رابط HTTP أو HTTPS صالحاً")
        clean_sources.append({
            "title": str(source.get("title") or "مصدر").strip()[:300],
            "publisher": str(source.get("publisher") or "").strip()[:200],
            "url": url[:2000],
            "published_at": str(source.get("published_at") or "").strip()[:80],
            "notes": str(source.get("notes") or "").strip()[:2000],
            "source_type": "primary" if source.get("source_type") == "primary" or source.get("is_primary") is True else "secondary",
            "comparison": str(source.get("comparison") or "").strip()[:2000],
        })
    row = Verification(
        claim=claim, verdict="غير محسوم", analyst=u, slug="yr-fc-" + secrets.token_hex(6),
        publication_status="draft", sources_json=json.dumps(clean_sources, ensure_ascii=False),
        methodology="YR-FV v1.0"
    )
    s.add(row); s.commit(); s.refresh(row)
    log(s, "إنشاء ملف تحقق", row.slug)
    return _verification_payload(row)


@app.put("/api/admin/fact-checks/{verification_id}")
def update_fact_check(verification_id: int, d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Verification, verification_id)
    if not row:
        raise HTTPException(404, "ملف التحقق غير موجود")
    allowed_verdicts = ("غير محسوم", "صحيح", "صحيح جزئياً", "مضلل", "زائف", "قديم خارج السياق", "يتعذر التحقق")
    verdict = str(d.get("verdict", row.verdict)).strip()
    if verdict not in allowed_verdicts:
        raise HTTPException(400, "تصنيف النتيجة غير صالح")
    row.verdict = verdict
    for field in ("confirmed_facts", "unverified_claims", "missing_evidence", "report", "evidence"):
        if field in d:
            setattr(row, field, str(d[field] or "").strip()[:30000])
    if "sources" in d:
        sources = d["sources"]
        if not isinstance(sources, list) or len(sources) > 40:
            raise HTTPException(400, "قائمة المصادر غير صالحة")
        clean_sources = []
        for source in sources:
            url = str(source.get("url") or "").strip() if isinstance(source, dict) else ""
            if not url.startswith(("https://", "http://")):
                raise HTTPException(400, "رابط مصدر غير صالح")
            clean_sources.append({"title": str(source.get("title") or "مصدر")[:300], "publisher": str(source.get("publisher") or "")[:200], "url": url[:2000], "published_at": str(source.get("published_at") or "")[:80], "notes": str(source.get("notes") or "")[:2000], "source_type": "primary" if source.get("source_type") == "primary" or source.get("is_primary") is True else "secondary", "comparison": str(source.get("comparison") or "")[:2000]})
        row.sources_json = json.dumps(clean_sources, ensure_ascii=False)
    save_fact_check_revision(s, row, u, "تحديث")
    s.commit(); log(s, "تحديث ملف تحقق", row.slug)
    return _verification_payload(row)


def _research_terms(claim):
    cleaned = " ".join(str(claim or "").split())
    # Keep the full claim for phrase search, but cap upstream query length.
    return cleaned[:240]


@app.post("/api/admin/fact-checks/{verification_id}/research")
def research_fact_check(verification_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Verification, verification_id)
    if not row:
        raise HTTPException(404, "ملف التحقق غير موجود")
    claim = _research_terms(row.claim)
    if len(claim) < 12:
        raise HTTPException(400, "الادعاء غير كافٍ للبحث")
    query = claim.replace('"', ' ')
    collected = []
    errors = []
    # GDELT DOC 2.1 is a discovery index, not a truth oracle.
    try:
        with httpx.Client(timeout=18, follow_redirects=True, headers={"User-Agent":"YemenRadarFactCheck/1.0 (research; contact: admin@yemen-radar.local)"}) as client:
            response = client.get("https://api.gdeltproject.org/api/v2/doc/doc", params={
                "query": query, "mode":"ArtList", "format":"json", "maxrecords":30, "sort":"HybridRel"
            })
            response.raise_for_status()
            payload = response.json()
            for item in payload.get("articles", [])[:30]:
                url = str(item.get("url") or "")
                if not url.startswith(("https://","http://")):
                    continue
                collected.append({
                    "title": str(item.get("title") or "")[:500],
                    "publisher": str(item.get("domain") or ""),
                    "url": url[:2000],
                    "published_at": str(item.get("seendate") or ""),
                    "snippet": str(item.get("socialimage") or "")[:300],
                    "source_type":"secondary",
                    "discovery":"GDELT DOC 2.1",
                    "notes":"نتيجة فهرسة/اكتشاف؛ لا تعد بذاتها دليلاً على صحة الادعاء.",
                })
    except Exception as exc:
        errors.append("GDELT: " + type(exc).__name__)
    # Google News RSS supplies an additional discovery channel; duplicate URLs are removed below.
    try:
        feed_url = "https://news.google.com/rss/search?q=" + httpx.QueryParams({"q": query}).get("q","") + "&hl=ar&gl=YE&ceid=YE:ar"
        feed = feedparser.parse(feed_url)
        for item in feed.entries[:30]:
            url = str(getattr(item, "link", "") or "")
            if not url.startswith(("https://","http://")):
                continue
            title = str(getattr(item, "title", "") or "")
            summary = clean_html(str(getattr(item, "summary", "") or ""))
            publisher = ""
            if " - " in title:
                title, publisher = title.rsplit(" - ", 1)
            collected.append({
                "title": title[:500], "publisher": publisher[:200], "url":url[:2000],
                "published_at":str(getattr(item,"published","") or "")[:120],
                "snippet":summary[:1200],"source_type":"secondary",
                "discovery":"Google News RSS",
                "notes":"مقتطف فهرسة إخباري؛ يلزم فتح المصدر الأصلي وفحص سياقه.",
            })
    except Exception as exc:
        errors.append("Google News RSS: " + type(exc).__name__)
    # URL-level de-duplication. Multiple syndications are retained only when URLs differ.
    unique = {}
    for item in collected:
        unique.setdefault(item["url"].split("#",1)[0], item)
    sources = list(unique.values())[:50]
    domains = {}
    for item in sources:
        host = item["url"].split("://",1)[1].split("/",1)[0].lower()
        if host.startswith("www."): host=host[4:]
        domains[host] = domains.get(host,0)+1
    titles = [x["title"] for x in sources if x.get("title")]
    # Conservative result: headline discovery cannot establish truth or falsity.
    verdict = "يتعذر التحقق" if not sources else "غير محسوم"
    confirmed = "تم العثور على مواد منشورة تتناول موضوع الادعاء. هذه نتيجة بحث أولي في فهارس الأخبار، وليست إثباتاً مستقلاً لمضمون الادعاء."
    unverified = "لم يتم تأكيد الادعاء أو نفيه؛ عناوين الأخبار ومقتطفات الفهرسة لا تكفي وحدها لإثبات الوقائع."
    missing = "يلزم فتح المصادر الأصلية، والتحقق من النص الكامل وتاريخه وسياقه، والوصول إلى وثائق أو بيانات أولية مستقلة عند توفرها."
    if not sources:
        confirmed = "لم يعثر البحث الآلي عبر قنوات الاكتشاف المتاحة على نتائج قابلة للاستخدام. عدم العثور على نتائج لا يعني أن الادعاء زائف."
        unverified = "يبقى الادعاء دون حسم."
    report_parts = [
        "تقرير بحث أولي آلي — YR-FV v1.1",
        "الادعاء محل الفحص: " + claim,
        "الحالة: " + verdict,
        "منهج العمل: البحث في فهرس GDELT DOC 2.1 وخلاصة Google News RSS، ثم إزالة روابط النتائج المكررة وتجميع عناوين المواد والناشرين وتواريخها.",
        "نتائج البحث المكتشفة: " + str(len(sources)),
        "الملاحظة الاستدلالية: ظهور مادة في فهرس إخباري يدل على وجود تغطية منشورة، ولا يثبت صحة الادعاء أو بطلانه. لم تُفحص النصوص الكاملة للمصادر في هذه المرحلة.",
        "ما أمكن إثباته: " + confirmed,
        "ما بقي غير محسوم: " + unverified,
        "ما ينقص: " + missing,
        "حدود الأتمتة: هذا التقرير لا يدّعي قراءة أو توثيق صفحات المصادر كاملة ولا يستنتج الحقيقة من تكرار العناوين. يلزم فحص المصادر الأولية ومراجعة بشرية قبل اعتماد حكم قاطع.",
    ]
    if errors:
        report_parts.append("قنوات تعذر الوصول إليها: " + "؛ ".join(errors))
    row.sources_json = json.dumps(sources, ensure_ascii=False)
    row.verdict = verdict
    row.confirmed_facts = confirmed
    row.unverified_claims = unverified
    row.missing_evidence = missing
    row.report = "\\n\\n".join(report_parts)
    row.methodology = "YR-FV v1.1 · GDELT DOC + Google News RSS · discovery-only"
    row.research_status = "discovery_complete"
    row.research_log_json = json.dumps({
        "query":query,"channels":["GDELT DOC 2.1","Google News RSS"],
        "discovered":len(sources),"errors":errors,"domains":domains,
        "completed_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limitations":"Headline/snippet discovery only; no source text verification."
    },ensure_ascii=False)
    row.automated_generated = True
    save_fact_check_revision(s,row,u,"إتمام البحث الآلي الأولي")
    s.commit()
    log(s,"إتمام البحث الآلي الأولي",row.slug)
    return {"ok":True,"slug":row.slug,"status":row.research_status,"verdict":row.verdict,
            "sources_found":len(sources),"report":row.report,"limitations":"نتائج الاكتشاف لا تثبت الحقيقة. يلزم فحص محتوى المصادر الأصلية قبل الحكم النهائي."}


@app.post("/api/admin/fact-checks/{verification_id}/audit")
def audit_fact_check(verification_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Verification, verification_id)
    if not row:
        raise HTTPException(404, "ملف التحقق غير موجود")
    try:
        sources = json.loads(row.sources_json or "[]")
    except (TypeError, ValueError):
        sources = []
    domains = set()
    valid_sources = 0
    primary_sources = 0
    for source in sources:
        url = str(source.get("url") or "")
        if url.startswith(("https://", "http://")):
            host = url.split("://", 1)[1].split("/", 1)[0].split("@")[-1].split(":")[0].lower()
            if host.startswith("www."):
                host = host[4:]
            if host:
                domains.add(host)
                valid_sources += 1
        if source.get("source_type") == "primary":
            primary_sources += 1
    checks = [
        {"key":"claim","label":"صياغة الادعاء","passed":len(str(row.claim or "").strip()) >= 12},
        {"key":"sources","label":"روابط مصادر قابلة للفحص","passed":valid_sources > 0},
        {"key":"independence","label":"استقلال المصادر أو وجود مصدر أولي","passed":len(domains) >= 2 or primary_sources > 0},
        {"key":"confirmed","label":"توثيق ما ثبت أو ما لم يثبت","passed":bool(str(row.confirmed_facts or "").strip() or str(row.unverified_claims or "").strip())},
        {"key":"gaps","label":"توضيح فجوات المعلومات","passed":bool(str(row.missing_evidence or "").strip())},
        {"key":"report","label":"تقرير تحريري مفصل","passed":len(str(row.report or "").strip()) >= 200},
    ]
    passed = sum(1 for item in checks if item["passed"])
    return {"slug":row.slug,"passed":passed,"total":len(checks),"ready_for_editorial_review":passed == len(checks),"checks":checks,
            "notice":"هذا فحص اكتمال وتناسق إداري فقط؛ لا يثبت صحة الادعاء ولا يفحص صدق محتوى المصادر."}


@app.post("/api/admin/fact-checks/{verification_id}/publish")
def publish_fact_check(verification_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Verification, verification_id)
    if not row:
        raise HTTPException(404, "ملف التحقق غير موجود")
    try:
        sources = json.loads(row.sources_json or "[]")
    except (TypeError, ValueError):
        sources = []
    # Publication is controlled by the research workflow state, not by manually populated text fields.
    if getattr(row, "research_status", "not_started") != "completed":
        raise HTTPException(409, "لم تكتمل دورة البحث والتوثيق والمقارنة بعد.")
    row.publication_status = "published"
    row.reviewed_by = u
    row.published_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    save_fact_check_revision(s, row, u, "نشر")
    s.commit(); log(s, "نشر مادة تحقق", row.slug)
    return _verification_payload(row)


@app.post("/api/admin/fact-checks/{verification_id}/unpublish")
def unpublish_fact_check(verification_id: int, s: Session = Depends(get_db), u=Depends(admin)):
    row = s.get(Verification, verification_id)
    if not row:
        raise HTTPException(404, "ملف التحقق غير موجود")
    row.publication_status = "draft"
    row.published_at = ""
    save_fact_check_revision(s, row, u, "إلغاء النشر")
    s.commit(); log(s, "إلغاء نشر مادة تحقق", row.slug)
    return {"ok": True, "slug": row.slug}


@app.post("/api/assessments")
def add_assessment(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    region = str(d.get("region") or "").strip()
    title = str(d.get("title") or "").strip()
    evidence = str(d.get("evidence") or "").strip()
    if len(region) < 2 or len(title) < 5 or len(evidence) < 10:
        raise HTTPException(400, "المنطقة والعنوان والأدلة مطلوبة؛ يجب ألا يقل نص الأدلة عن 10 أحرف")
    level = str(d.get("level") or "متوسطة").strip()
    status = str(d.get("status") or "أولي").strip()
    confidence = str(d.get("confidence") or "منخفضة").strip()
    if level not in ("منخفضة", "متوسطة", "مرتفعة", "حرجة"):
        raise HTTPException(400, "مستوى التقييم غير صالح")
    if status not in ("أولي", "قيد التحقق", "مدعوم بالأدلة", "متنازع عليه", "منتهي"):
        raise HTTPException(400, "حالة التقييم غير صالحة")
    if confidence not in ("منخفضة", "متوسطة", "مرتفعة"):
        raise HTTPException(400, "درجة الثقة غير صالحة")
    urls = d.get("source_urls") or []
    if isinstance(urls, str):
        urls = [line.strip() for line in urls.splitlines() if line.strip()]
    if not isinstance(urls, list) or not urls or len(urls) > 10:
        raise HTTPException(400, "أضف رابط مصدر واحداً على الأقل وبحد أقصى 10 روابط")
    clean_urls = []
    for url in urls:
        value = str(url).strip()
        if not (value.startswith("https://") or value.startswith("http://")) or len(value) > 2000:
            raise HTTPException(400, "روابط المصادر يجب أن تبدأ بـ http:// أو https://")
        clean_urls.append(value)
    assessed_at = str(d.get("assessed_at") or datetime.now(timezone.utc).isoformat()).strip()
    expires_at = str(d.get("expires_at") or "").strip()
    try:
        assessed_dt = datetime.fromisoformat(assessed_at.replace("Z", "+00:00"))
        if assessed_dt.tzinfo is None: assessed_dt = assessed_dt.replace(tzinfo=timezone.utc)
        if expires_at:
            expires_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if expires_dt.tzinfo is None: expires_dt = expires_dt.replace(tzinfo=timezone.utc)
            if expires_dt <= assessed_dt: raise ValueError("expiry")
    except ValueError:
        raise HTTPException(400, "تاريخ التقييم أو انتهاء الصلاحية غير صالح")
    row = Assessment(
        region=region[:160], title=title[:300], level=level, status=status,
        confidence=confidence, evidence=evidence[:12000],
        source_urls=json.dumps(clean_urls, ensure_ascii=False),
        assessed_at=assessed_dt.isoformat(), expires_at=expires_at,
        analyst=str(u)[:120]
    )
    s.add(row); s.commit(); s.refresh(row)
    log(s, "تسجيل تقييم", region + " · " + title[:120])
    result = obj(row, ["id","region","title","level","status","confidence","evidence","assessed_at","expires_at","analyst","created_at"])
    result["source_urls"] = clean_urls
    result["expired"] = False
    return result

@app.post("/api/alerts")
def add_alert(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    if not d.get("title"): raise HTTPException(400, "العنوان مطلوب")
    x = Alert(title=d["title"], details=d.get("details",""), severity=d.get("severity","متوسطة"))
    s.add(x); s.commit(); s.refresh(x); log(s, "إنشاء تنبيه", x.title)
    return obj(x, ["id","title","details","severity","acknowledged","created_at"])

@app.post("/api/alerts/{i}/ack")
def ack(i: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Alert, i)
    if not x: raise HTTPException(404, "غير موجود")
    x.acknowledged = True; s.commit(); log(s, "إغلاق تنبيه", str(i)); return {"ok": True}

@app.get("/api/audit")
def audit(s: Session = Depends(get_db), u=Depends(admin)):
    return [obj(x, ["id","action","details","created_at"]) for x in s.scalars(select(Audit).order_by(Audit.id.desc()).limit(100)).all()]

@app.get("/api/export.csv")
def export(s: Session = Depends(get_db), u=Depends(admin)):
    out = io.StringIO(); w = csv.writer(out); w.writerow(EVENT_KEYS)
    for x in s.scalars(select(Event)).all(): w.writerow([getattr(x, k) for k in EVENT_KEYS])
    return StreamingResponse(iter([out.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=yemen-radar.csv"})

# ===== الاستيراد من المصادر المفتوحة =====
GDELT_LAST_REQUEST = 0
CITY_COORDS = {
 "Aden": (12.7855, 45.0187), "عدن": (12.7855, 45.0187),
 "Sanaa": (15.3694, 44.1910), "Sana'a": (15.3694, 44.1910), "صنعاء": (15.3694, 44.1910),
 "Taiz": (13.5795, 44.0209), "تعز": (13.5795, 44.0209),
 "Hodeidah": (14.7979, 42.9545), "Hodeida": (14.7979, 42.9545), "الحديدة": (14.7979, 42.9545),
 "Marib": (15.4625, 45.3258), "مأرب": (15.4625, 45.3258),
 "Mukalla": (14.5425, 49.1242), "المكلا": (14.5425, 49.1242),
 "Riyadh": (24.7136, 46.6753), "الرياض": (24.7136, 46.6753),
 "Jeddah": (21.4858, 39.1925), "جدة": (21.4858, 39.1925),
 "Houthi": (15.35, 43.5), "الحوثي": (15.35, 43.5),
 "Red Sea": (18.0, 40.0), "البحر الأحمر": (18.0, 40.0),
 "Gulf of Aden": (12.0, 47.5), "عدن Gulf": (12.0, 47.5),
 "Dubai": (25.2048, 55.2708), "دبي": (25.2048, 55.2708),
 "Abu Dhabi": (24.4539, 54.3773), "أبوظبي": (24.4539, 54.3773),
 "Doha": (25.2854, 51.5310), "الدوحة": (25.2854, 51.5310),
 "Tehran": (35.6892, 51.3890), "طهران": (35.6892, 51.3890),
 "Tel Aviv": (32.0853, 34.7818), "تل أبيب": (32.0853, 34.7818),
 "Jerusalem": (31.7683, 35.2137), "القدس": (31.7683, 35.2137),
 "Baghdad": (33.3152, 44.3661), "بغداد": (33.3152, 44.3661),
 "Cairo": (30.0444, 31.2357), "القاهرة": (30.0444, 31.2357),
 "Sudan": (15.5007, 32.5599), "السودان": (15.5007, 32.5599),
 "Khartoum": (15.5007, 32.5599), "الخرطوم": (15.5007, 32.5599),
 "Ukraine": (49.0, 32.0), "أوكرانيا": (49.0, 32.0),
 "Kyiv": (50.4501, 30.5234), "كييف": (50.4501, 30.5234),
 "Taiwan": (23.6978, 120.9605), "تايوان": (23.6978, 120.9605),
 "Korea": (36.5, 127.5), "كوريا": (36.5, 127.5),
 "Sahel": (15.0, 1.0), "الساحل": (15.0, 1.0),
 "Libya": (26.3351, 17.2283), "ليبيا": (26.3351, 17.2283),
 "Mediterranean": (34.5, 18.0), "المتوسط": (34.5, 18.0),
}
def detect_city(text):
    text = (text or "").lower()
    for city, coords in CITY_COORDS.items():
        if city.lower() in text:
            return coords
    return None

# Core geography is always relevant. Other Middle East / Red Sea-adjacent
# countries require a meaningful geopolitical, security, economic or humanitarian
# development so generic local-life stories are not ingested just by country name.
CORE_RELEVANCE_TERMS = (
    "yemen", "yemeni", "houthi", "houthis", "ansar allah", "ansarullah",
    "red sea", "bab el-mandeb", "bab al-mandab", "gulf of aden", "aden gulf",
    "arabian sea", "western indian ocean", "persian gulf", "arabian gulf",
    "strait of hormuz", "hormuz", "suez canal", "suez", "socotra",
    "marib", "maarib", "sanaa", "sana'a", "aden", "hodeidah", "hudaydah",
    "taiz", "shabwa", "hadramout", "al mahrah", "saada", "al jawf",
    "اليمن", "يمني", "الحوثي", "الحوثيون", "أنصار الله", "البحر الأحمر",
    "باب المندب", "خليج عدن", "بحر العرب", "المحيط الهندي الغربي",
    "الخليج العربي", "الخليج الفارسي", "مضيق هرمز", "قناة السويس",
    "سقطرى", "مأرب", "صنعاء", "عدن", "الحديدة", "تعز", "شبوة",
    "حضرموت", "المهرة", "صعدة", "الجوف", "الساحل الغربي"
)

REGIONAL_COUNTRY_TERMS = (
    "saudi arabia", "riyadh", "jeddah", "oman", "muscat", "qatar", "doha",
    "bahrain", "kuwait", "iraq", "baghdad", "iran", "tehran", "uae",
    "emirates", "abu dhabi", "dubai", "israel", "palestine", "gaza",
    "jordan", "syria", "lebanon", "egypt", "sudan", "khartoum",
    "eritrea", "djibouti", "somalia", "middle east", "middle-eastern",
    "السعودية", "الرياض", "جدة", "عمان", "مسقط", "قطر", "الدوحة",
    "البحرين", "الكويت", "العراق", "بغداد", "إيران", "طهران",
    "الإمارات", "أبوظبي", "دبي", "فلسطين", "غزة", "إسرائيل",
    "الأردن", "سوريا", "لبنان", "مصر", "السودان", "الخرطوم",
    "إريتريا", "جيبوتي", "الصومال", "الشرق الأوسط"
)

REGIONAL_DEVELOPMENT_TERMS = (
    "war", "attack", "strike", "missile", "drone", "military", "army",
    "navy", "security", "defence", "defense", "armed", "clash", "ceasefire",
    "sanction", "diplomacy", "diplomatic", "government", "president",
    "minister", "election", "parliament", "coup", "protest", "oil", "gas",
    "shipping", "vessel", "tanker", "port", "trade", "energy", "border",
    "refugee", "displacement", "humanitarian", "earthquake", "flood",
    "explosion", "terror", "hostage", "prisoner", "crisis", "agreement",
    "عملية", "هجوم", "غارة", "قصف", "صاروخ", "مسيرة", "طائرة مسيرة",
    "عسكري", "عسكرية", "الجيش", "القوات", "البحرية", "أمن", "أمني",
    "اشتباك", "مواجهات", "حرب", "هدنة", "وقف إطلاق النار", "عقوبات",
    "دبلوماسي", "دبلوماسية", "حكومة", "رئيس", "وزير", "انتخابات",
    "برلمان", "انقلاب", "احتجاج", "نفط", "غاز", "ملاحة", "سفينة",
    "ناقلة", "ميناء", "تجارة", "طاقة", "حدود", "لاجئون", "نزوح",
    "إنساني", "زلزال", "فيضانات", "انفجار", "أزمة", "اتفاق"
)

def normalize_relevance_text(value):
    # Normalize RSS hashtags and punctuation: Bab_al_Mandeb / Bab-al-Mandeb.
    value = str(value or "").casefold().replace("_", " ")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip()


def is_yemen_regionally_relevant(title, summary=""):
    value = normalize_relevance_text(str(title or "") + " " + str(summary or ""))
    core_terms = CORE_RELEVANCE_TERMS + (
        "bab al mandeb", "bab el mandab", "bab el mandeb",
        "red sea", "bab al mandab", "bab el mandab"
    )
    if any(normalize_relevance_text(term) in value for term in core_terms):
        return True
    has_regional_country = any(normalize_relevance_text(term) in value for term in REGIONAL_COUNTRY_TERMS)
    has_regional_development = any(normalize_relevance_text(term) in value for term in REGIONAL_DEVELOPMENT_TERMS)
    return has_regional_country and has_regional_development


def parse_news_datetime(value):
    if not value:
        return None
    try:
        if hasattr(value, "tm_year"):
            parsed = datetime(*value[:6], tzinfo=timezone.utc)
        else:
            raw = str(value).strip()
            if not raw:
                return None
            if re.fullmatch(r"\d{8}T\d{6}Z?", raw):
                parsed = datetime.strptime(raw.rstrip("Z"), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
            else:
                try:
                    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                except ValueError:
                    parsed = parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, IndexError):
        return None



def extract_publisher_dates_from_html(html):
    """Extract publisher-declared timestamps from common article metadata."""
    source = (html or "")[:1500000]
    found = {"published": None, "updated": None}
    patterns = {
        "published": [
            r"<meta[^>]+(?:property|name)=[\"'](?:article:published_time|og:published_time|datePublished|pubdate)[\"'][^>]+content=[\"']([^\"']+)",
            r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"'](?:article:published_time|og:published_time|datePublished|pubdate)[\"']",
            r'"datePublished"\s*:\s*"([^"]+)"',
            r"<time[^>]+itemprop=[\"']datePublished[\"'][^>]+datetime=[\"']([^\"']+)"
        ],
        "updated": [
            r"<meta[^>]+(?:property|name)=[\"'](?:article:modified_time|og:updated_time|dateModified|lastmod)[\"'][^>]+content=[\"']([^\"']+)",
            r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"'](?:article:modified_time|og:updated_time|dateModified|lastmod)[\"']",
            r'"dateModified"\s*:\s*"([^"]+)"'
        ]
    }
    for kind, expressions in patterns.items():
        for pattern in expressions:
            match = re.search(pattern, source, re.I | re.S)
            if match:
                raw = next((group for group in match.groups() if group), "")
                parsed = parse_news_datetime(raw)
                if parsed:
                    found[kind] = parsed.isoformat()
                    break
    return found

def is_public_http_url(value):
    try:
        parsed = httpx.URL(str(value))
        if parsed.scheme not in ("http", "https") or not parsed.host:
            return False
        host = parsed.host.lower().rstrip(".")
        if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
            return False
        try:
            import ipaddress
            ip = ipaddress.ip_address(host.strip("[]"))
            if not ip.is_global:
                return False
        except ValueError:
            pass
        return True
    except Exception:
        return False


def extract_news_dates(entry):
    # Keep publisher publication and update timestamps separate.
    published = None
    for key in ("published_parsed", "published", "created_parsed", "created", "date_parsed", "date"):
        published = parse_news_datetime(entry.get(key))
        if published:
            break
    updated = None
    for key in ("updated_parsed", "updated"):
        updated = parse_news_datetime(entry.get(key))
        if updated:
            break
    return published, updated


def extract_news_datetime(entry):
    # Compatibility helper: publication time first, update time only as fallback.
    published, updated = extract_news_dates(entry)
    return published or updated


def news_age_minutes(published, now=None):
    if not published:
        return None
    now = now or datetime.now(timezone.utc)
    return (now - published).total_seconds() / 60.0


def is_recent_news(value, window_minutes=60):
    published = parse_news_datetime(value)
    age = news_age_minutes(published)
    return age is not None and -5 <= age <= window_minutes


# Conservative publisher-domain allowlist. A matching domain confirms publisher
# identity only; it does not independently verify the claims in an article.
OFFICIAL_SOURCE_DOMAINS = (
    "gov", "gov.uk", "mil", "mil.uk",
    "un.org", "who.int", "imo.org", "europa.eu", "icrc.org",
)


def is_official_source(url):
    try:
        parsed = httpx.URL(str(url))
        if parsed.scheme not in ("http", "https") or not parsed.host:
            return False
        host = parsed.host.lower().rstrip(".")
    except Exception:
        return False
    return any(host == domain or host.endswith("." + domain)
               for domain in OFFICIAL_SOURCE_DOMAINS)


ARABIC_NEWS_STOPWORDS = {
    "في","من","على","الى","إلى","عن","مع","بعد","قبل","هذا","هذه","ذلك","تلك",
    "الذي","التي","الذين","كما","حيث","انه","أن","إن","قال","تقول","يقول","أكد",
    "اعلن","أعلن","خلال","بين","ضد","حول","بشأن","بسبب","ضمن","اليوم","امس","أمس",
    "مصادر","مصدر","اخبار","أخبار","تقرير","تفاصيل","عاجل","جديد","جديدة","بشكل",
    "the","a","an","and","or","to","of","in","on","for","with","says","said","after"
}

def normalized_headline(value):
    value = (value or "").casefold()
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value)
    value = value.translate(str.maketrans({"أ":"ا","إ":"ا","آ":"ا","ى":"ي","ة":"ه"}))
    value = re.sub(r"[^\w\s]", " ", value)
    return " ".join(value.split())

def topic_tokens(value):
    normalized = normalized_headline(value)
    tokens = {x for x in normalized.split() if len(x) > 2 and x not in ARABIC_NEWS_STOPWORDS and not x.isdigit()}
    return tokens

# Broad topic words are not enough to establish that two reports describe
# the same incident. Require overlap in more discriminative terms as well.
GENERIC_INCIDENT_TOKENS = {
    "اليمن", "يمني", "يمنية", "اليمنيه", "الحوثي", "الحوثيين", "حوثيون",
    "الحكومة", "حكومه", "قوات", "القوات", "الجيش", "عسكري", "عسكرية",
    "هجوم", "هجمات", "هجوما", "قصف", "غارات", "غارة", "اشتباكات",
    "مواجهات", "استهداف", "استهدفت", "استهدف", "اعلن", "اعلنت", "يعلن",
    "قال", "قالت", "يقول", "تقول", "مصادر", "مسؤول", "مسؤولون", "اليوم",
    "امس", "عاجل", "تطورات", "الشرق", "الاوسط", "منطقة", "مناطق",
    "السعودية", "السعودي", "السعوديه", "دولي", "دولية", "دوليه",
    "international", "yemen", "houthi", "houthis", "forces", "army",
    "government", "attack", "attacks", "strike", "strikes", "clashes",
    "says", "said", "reports", "report"
}

KNOWN_LOCATION_ALIASES = {
    "صنعاء": "sanaa", "صنعاء": "sanaa", "sanaa": "sanaa",
    "عدن": "aden", "aden": "aden",
    "تعز": "taiz", "taiz": "taiz",
    "الحديدة": "hodeidah", "الحديده": "hodeidah", "hodeidah": "hodeidah",
    "مأرب": "marib", "مارب": "marib", "marib": "marib",
    "شبوة": "shabwa", "shabwa": "shabwa",
    "حضرموت": "hadramout", "hadramout": "hadramout",
    "المكلا": "mukalla", "mukalla": "mukalla",
    "الضالع": "dhale", "dhale": "dhale",
    "لحج": "lahij", "lahij": "lahij",
    "أبين": "abyan", "ابين": "abyan", "abyan": "abyan",
    "البيضاء": "bayda", "bayda": "bayda",
    "إب": "ibb", "اب": "ibb", "ibb": "ibb",
    "ذمار": "dhamar", "dhamar": "dhamar",
    "حجة": "hajjah", "حجه": "hajjah", "hajjah": "hajjah",
    "صعدة": "saada", "صعده": "saada", "saada": "saada",
    "الجوف": "jawf", "jawf": "jawf",
    "ريمة": "raymah", "ريمه": "raymah", "raymah": "raymah",
    "سقطرى": "socotra", "socotra": "socotra",
    "جازان": "jazan", "جيزان": "jazan", "jazan": "jazan",
    "نجران": "najran", "najran": "najran",
    "الرياض": "riyadh", "riyadh": "riyadh",
    "جدة": "jeddah", "jeddah": "jeddah",
    "مكة": "mecca", "مكه": "mecca", "mecca": "mecca",
    "الدمام": "dammam", "dammam": "dammam",
}

def incident_specific_tokens(value):
    return {
        token for token in topic_tokens(value)
        if token not in GENERIC_INCIDENT_TOKENS
    }

def incident_locations(value):
    words = set(normalized_headline(value).split())
    return {
        canonical for alias, canonical in KNOWN_LOCATION_ALIASES.items()
        if alias in words
    }

def locations_conflict(first, second):
    # A city mismatch is a strong warning against merging two incidents.
    # Missing location data is not treated as a conflict.
    return bool(first and second and first.isdisjoint(second))

def news_duplicate_score(title, summary, row):
    incoming_text = (title or "") + " " + (summary or "")[:1200]
    existing_text = (row.title or "") + " " + (row.summary or "")[:1200]
    incoming = topic_tokens(incoming_text)
    existing = topic_tokens(existing_text)
    if len(incoming) < 3 or len(existing) < 3:
        return 0.0
    intersection = incoming & existing
    if len(intersection) < 3:
        return 0.0
    union = incoming | existing
    jaccard = len(intersection) / max(1, len(union))
    containment = len(intersection) / min(len(incoming), len(existing))
    title_ratio = SequenceMatcher(None, normalized_headline(title), normalized_headline(row.title)).ratio()
    return max(title_ratio, jaccard * 0.65 + containment * 0.35)

def find_duplicate_event(s, title, url, summary=""):
    if url:
        exact = s.scalar(select(Event).where(Event.source_url == url))
        if exact:
            return exact, "exact_url"
        # A URL may already have been attached as a secondary source to an event.
        # Check that table too, otherwise a later feed pass can create a new event.
        attached = s.scalar(
            select(Event).join(EventSource, EventSource.event_id == Event.id)
            .where(EventSource.source_url == url)
            .order_by(Event.id.desc())
        )
        if attached:
            return attached, "exact_url"
    target = normalized_headline(title)
    if len(target) < 18:
        return None, ""
    cutoff = datetime.utcnow() - timedelta(days=3)
    recent_rows = s.scalars(
        select(Event).where(Event.created_at >= cutoff)
        .order_by(Event.id.desc()).limit(1200)
    ).all()
    best = None
    best_score = 0.0
    best_kind = ""
    incoming_text = (title or "") + " " + (summary or "")[:1200]
    incoming = topic_tokens(incoming_text)
    incoming_specific = incident_specific_tokens(incoming_text)
    incoming_locations = incident_locations(incoming_text)
    for row in recent_rows:
        existing_text = (row.title or "") + " " + (row.summary or "")[:1200]
        existing = topic_tokens(existing_text)
        common = incoming & existing
        title_ratio = SequenceMatcher(None, normalized_headline(title), normalized_headline(row.title)).ratio()
        score = news_duplicate_score(title, summary, row)
        existing_locations = incident_locations(existing_text)
        if locations_conflict(incoming_locations, existing_locations):
            continue
        if title_ratio >= 0.90 and len(common) >= 3:
            return row, "same_headline"
        if len(common) < 4 or len(incoming) < 4 or len(existing) < 4:
            continue
        specific_common = incoming_specific & incident_specific_tokens(existing_text)
        if len(specific_common) < 2:
            continue
        union = incoming | existing
        jaccard = len(common) / max(1, len(union))
        containment = len(common) / min(len(incoming), len(existing))
        # Stronger threshold plus distinctive overlap reduces broad-topic collisions.
        if score >= 0.82 and jaccard >= 0.50 and containment >= 0.80:
            if score > best_score:
                best, best_score, best_kind = row, score, "same_incident"
    return (best, best_kind) if best else (None, "")


def record_additional_source(s, event, source_name="", source_url="", publisher_url="", ingestion_source="", published_at=""):
    if not source_url and not publisher_url:
        return
    existing = s.scalar(select(EventSource.id).where(
        EventSource.event_id == event.id,
        EventSource.source_url == (source_url or "")
    ))
    if existing:
        return
    s.add(EventSource(
        event_id=event.id, source_name=(source_name or "")[:250],
        source_url=source_url or "", publisher_url=publisher_url or "",
        ingestion_source=(ingestion_source or "")[:250], published_at=(published_at or "")[:80]
    ))

def classify_event(title="", summary="", fallback="أخبار"):
    value = ((title or "") + " " + (summary or "")).lower()
    rules = [
        ("زلازل", ("زلزال","هزة أرضية","هزة ارضية","earthquake","seismic")),
        ("أمن", ("اشتباك","قصف","غارة","هجوم","انفجار","مقتل","قتلى","إصابة","اصابة","صاروخ","مسيّرة","مسيرة","طائرة بدون طيار","أمني","أمنية","clash","airstrike","attack","explosion","missile","drone","killed","military")),
        ("سياسة", ("رئيس","حكومة","وزير","برلمان","انتخابات","مفاوضات","اتفاق","دبلوماسي","سياسي","president","government","minister","parliament","election","talks","diplomatic")),
        ("إنساني", ("نازح","نزوح","لاجئ","لاجئون","مساعدات","إغاثة","مجاعة","غذاء","إنساني","humanitarian","displaced","refugee","aid","famine")),
        ("اقتصاد", ("نفط","غاز","اقتصاد","عملة","سعر الصرف","ميناء","تجارة","شحن","أسعار","oil","economy","currency","trade","shipping","market")),
    ]
    for category, terms in rules:
        if any(term in value for term in terms):
            return category
    return fallback or "أخبار"

def utc_stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def source_domain(url):
    try:
        parsed = httpx.URL(str(url or "").strip())
        host = (parsed.host or "").lower().strip(".")
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""

def normalized_source_name(value):
    return " ".join(str(value or "").casefold().split())

def is_news_aggregator_domain(domain):
    domain = (domain or "").lower().strip(".")
    return any(domain == item or domain.endswith("." + item) for item in (
        "news.google.com", "google.com", "news.yahoo.com", "bing.com"
    ))

def source_is_blocked(s, url="", source_name="", domain_hint=""):
    domain = source_domain(url) or source_domain("https://" + str(domain_hint or "").strip())
    name = normalized_source_name(source_name)
    for block in s.scalars(select(SourceBlock)).all():
        blocked_domain = (block.domain or "").lower().strip(".")
        if domain and blocked_domain and (domain == blocked_domain or domain.endswith("." + blocked_domain)):
            return True
        blocked_name = normalized_source_name(block.source_name)
        if name and blocked_name and name == blocked_name:
            return True
    return False

@app.post("/api/ingest/gdelt")
async def ingest_gdelt(s: Session = Depends(get_db), u=Depends(admin)):
    global GDELT_LAST_REQUEST
    now = time.time()
    if now - GDELT_LAST_REQUEST < 60:
        raise HTTPException(429, "يرجى الانتظار دقيقة قبل إعادة المحاولة")
    GDELT_LAST_REQUEST = now
    request_started = time.monotonic()
    r = None
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=True,
                                     headers={"Accept": "application/json", "User-Agent": "YemenRadar/1.0"}) as c:
            r = await c.get("https://api.gdeltproject.org/api/v2/doc/doc",
                            params={"query": "Yemen OR Red Sea OR Gulf of Aden OR Houthi",
                                    "mode": "ArtList", "format": "json", "maxrecords": 50, "sort": "DateDesc"})
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, dict) or not isinstance(data.get("articles", []), list):
                raise ValueError("GDELT returned an unexpected JSON structure")
    except Exception as e:
        upstream_status = (r.status_code if r is not None else
                           getattr(getattr(e, "response", None), "status_code", None))
        error_type = type(e).__name__
        elapsed = round(time.monotonic() - request_started, 2)
        response_text = ""
        content_type = ""
        if r is not None:
            content_type = str(r.headers.get("content-type", ""))[:120]
            response_text = " ".join((r.text or "").split())[:300]
        failure = {
            "summary": "فشل الاتصال أو قراءة استجابة GDELT",
            "error_type": error_type,
            "upstream_status": upstream_status,
            "content_type": content_type or None,
            "response_preview": response_text or None,
            "elapsed_seconds": elapsed,
            "attempted_at": utc_stamp(),
        }
        try:
            log(s, "استيراد GDELT", json.dumps(failure, ensure_ascii=False))
        except Exception as audit_error:
            s.rollback()
            print("GDELT AUDIT ERROR:", repr(audit_error))
        print("GDELT ERROR:", repr(e))
        if upstream_status == 429:
            raise HTTPException(502, "رفضت خدمة GDELT الطلب مؤقتاً (HTTP 429). انتظر قبل إعادة المحاولة.")
        if upstream_status:
            raise HTTPException(502, f"خدمة GDELT أعادت استجابة HTTP {upstream_status}")
        if isinstance(e, httpx.TimeoutException):
            raise HTTPException(504, "انتهت مهلة الاتصال بخدمة GDELT")
        raise HTTPException(502, "تعذر الاتصال بخدمة GDELT أو قراءة استجابتها")
    stats = {"scanned": 0, "added": 0, "duplicates_skipped": 0,
             "missing_date_or_link": 0, "outside_time_window": 0,
             "region_filtered": 0, "blocked": 0}
    for a in data.get("articles", []):
        stats["scanned"] += 1
        url = a.get("url", "")
        title = clean_html(a.get("title", "")).strip()
        published = a.get("seendate", "")
        if not url or not title:
            stats["missing_date_or_link"] += 1
            continue
        if not is_recent_news(published, 60):
            stats["outside_time_window"] += 1
            continue
        if not is_yemen_regionally_relevant(title):
            stats["region_filtered"] += 1
            continue
        source_name = a.get("domain", "GDELT")
        if source_is_blocked(s, url, source_name, a.get("domain", "")):
            stats["blocked"] += 1
            continue
        duplicate, match_kind = find_duplicate_event(s, title, url, "")
        if duplicate:
            record_additional_source(s, duplicate, source_name, url, "", "GDELT", published)
            stats["duplicates_skipped"] += 1
            stats.setdefault("duplicate_breakdown", {}).setdefault(match_kind, 0)
            stats["duplicate_breakdown"][match_kind] += 1
            continue
        coords = detect_city(title)
        s.add(Event(title=title[:500], summary="", category=classify_event(title, "", "أخبار"), country=a.get("sourceCountry", ""),
                    location="موقع مستنتج من عنوان الخبر - يحتاج تأكيد" if coords else "",
                    latitude=str(coords[0]) if coords else "", longitude=str(coords[1]) if coords else "",
                    source_url=url, source_name=source_name,
                    published_at=published, event_at="", ingested_at=utc_stamp(),
                    confidence="غير متحقق", status="قيد المراجعة",
                    workflow_status="review", ticker_status="hidden", ticker_published_at=""))
        stats["added"] += 1
    s.commit()
    summary = "؛ ".join([
        f"أضيف {stats['added']}", f"فُحص {stats['scanned']}",
        f"مكرر {stats['duplicates_skipped']}", f"خارج الوقت {stats['outside_time_window']}",
        f"خارج النطاق {stats['region_filtered']}", f"محظور {stats['blocked']}"
    ])
    stats["summary"] = summary
    stats["request_elapsed_seconds"] = round(time.monotonic() - request_started, 2)
    log(s, "استيراد GDELT", json.dumps(stats, ensure_ascii=False, default=str))
    return stats

# Per-process upstream cooldowns prevent repeated Google News 429 responses.
RSS_SOURCE_BACKOFF_UNTIL = {}

@app.post("/api/ingest/rss")
async def ingest_rss(s: Session = Depends(get_db), u=Depends(admin)):
    feeds = [
        ("Google News - Yemen Arabic", "https://news.google.com/rss/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86&hl=ar&gl=YE&ceid=YE:ar"),
        ("Google News - Yemen English", "https://news.google.com/rss/search?q=Yemen+OR+Red+Sea&hl=en-US&gl=US&ceid=US:en"),
        ("Google News - Middle East Arabic", "https://news.google.com/rss/search?q=%D8%A7%D9%84%D8%B4%D8%B1%D9%82+%D8%A7%D9%84%D8%A3%D9%88%D8%B3%D8%B7&hl=ar&gl=EG&ceid=EG:ar"),
        ("BBC News World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml"),
        ("Deutsche Welle English", "https://rss.dw.com/xml/rss-en-all"),
        ("The Guardian World", "https://www.theguardian.com/world/rss"),
    ]
    configured_sources = s.scalars(select(Source).where(Source.url != "").order_by(Source.id.desc())).all()
    known_feed_urls = {url for _, url in feeds}
    for configured in configured_sources:
        feed_url = str(configured.url or "").strip()
        try:
            feed_path = httpx.URL(feed_url).path.casefold() if feed_url else ""
        except Exception:
            # A malformed URL in the editorial source directory must not abort RSS ingestion.
            continue
        looks_like_feed = any(token in feed_path for token in (".rss", ".xml", "/feed", "/rss", "/atom"))
        if feed_url and looks_like_feed and feed_url not in known_feed_urls and is_public_http_url(feed_url):
            feeds.append(((configured.name or "مصدر إداري")[:120], feed_url))
            known_feed_urls.add(feed_url)
    stats = {"added": 0, "duplicates_skipped": 0, "scanned": 0,
             "outside_time_window": 0, "missing_date_or_link": 0, "missing_date": 0,
             "followup_eligible": 0, "followup_added": 0, "followup_duplicates": 0,
             "region_filtered": 0, "blocked": 0, "failed_sources": [],
             "rate_limited_sources": [], "source_diagnostics": [],
             "duplicate_breakdown": {"exact_url": 0, "same_headline": 0, "same_incident": 0},
             "diagnostic_samples": {"outside_time_window": [], "missing_date": [],
                                    "region_filtered": [], "blocked": [],
                                    "duplicates": [], "added": []}}
    def add_diagnostic_sample(
        reason, title, source, published="", url="",
        related_event=None, match_kind=""
    ):
        samples = stats["diagnostic_samples"].setdefault(reason, [])
        if len(samples) >= 5:
            return

        item = {
            "title": (title or "بدون عنوان")[:240],
            "source": (source or "غير معروف")[:120],
            "published_at": (published or "")[:80],
            "url": (url or "")[:1000],
            "url_domain": source_domain(url),
            "aggregator_url": is_news_aggregator_domain(source_domain(url))
        }

        if related_event is not None:
            item["related_event_id"] = related_event.id
            item["related_event_title"] = (related_event.title or "")[:240]
            item["related_event_source"] = (related_event.source_name or "")[:160]
            item["related_event_url"] = (related_event.source_url or "")[:1000]
            item["related_event_domain"] = source_domain(related_event.source_url)

        if reason == "duplicates" and match_kind:
            item["match_kind"] = match_kind

        samples.append(item)

    async with httpx.AsyncClient(timeout=20, follow_redirects=True,
            headers={"User-Agent": "YOSIN-Ar-Yemen-Radar/1.0 (+https://yemen-radar.onrender.com)",
                     "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}) as c:
        for source_name, feed_url in feeds:
            source_stat = {"source": source_name, "scanned": 0, "newest_published": None,
                           "newest_age_minutes": None, "status": "pending"}
            cooldown_until = RSS_SOURCE_BACKOFF_UNTIL.get(source_name, 0)
            if time.time() < cooldown_until:
                source_stat["status"] = "cooldown"
                source_stat["retry_in_seconds"] = int(cooldown_until - time.time())
                stats["rate_limited_sources"].append(source_name)
                stats["source_diagnostics"].append(source_stat)
                continue
            try:
                r = await c.get(feed_url)
                if r.status_code == 429 and source_name.startswith("Google News"):
                    retry_after = r.headers.get("Retry-After")
                    pause = 900
                    if retry_after:
                        try:
                            pause = max(60, min(3600, int(retry_after.strip())))
                        except (TypeError, ValueError):
                            try:
                                retry_at = parsedate_to_datetime(retry_after)
                                if retry_at.tzinfo is None:
                                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                                pause = max(60, min(3600, int((retry_at - datetime.now(timezone.utc)).total_seconds())))
                            except Exception:
                                pass
                    RSS_SOURCE_BACKOFF_UNTIL[source_name] = time.time() + pause
                    source_stat["status"] = "rate_limited"
                    source_stat["retry_in_seconds"] = pause
                    stats["rate_limited_sources"].append(source_name)
                    stats["failed_sources"].append({"source": source_name, "error": "HTTPStatusError", "status_code": 429, "retry_in_seconds": pause})
                    stats["source_diagnostics"].append(source_stat)
                    print(f"RSS RATE LIMITED: {source_name}; pausing for {pause}s")
                    continue
                r.raise_for_status()
                RSS_SOURCE_BACKOFF_UNTIL.pop(source_name, None)
                feed = feedparser.parse(r.text)
                source_stat["status"] = "ok"
                for a in feed.entries:
                    stats["scanned"] += 1
                    source_stat["scanned"] += 1
                    source_published_dt, source_updated_dt = extract_news_dates(a)
                    effective_date = source_published_dt or source_updated_dt
                    if effective_date and (source_stat["newest_published"] is None or effective_date > parse_news_datetime(source_stat["newest_published"])):
                        source_stat["newest_published"] = effective_date.isoformat()
                        source_stat["newest_age_minutes"] = round(news_age_minutes(effective_date), 1)
                    url = a.get("link", "")
                    title = clean_html(a.get("title", "")).strip()
                    published = source_published_dt.isoformat() if source_published_dt else (source_updated_dt.isoformat() if source_updated_dt else "")
                    date_basis = "published" if source_published_dt else ("updated_fallback" if source_updated_dt else "unknown")
                    if not url or not title:
                        stats["missing_date_or_link"] += 1
                        add_diagnostic_sample("missing_date", title, source_name, published, url)
                        continue
                    published_dt = effective_date
                    age_minutes = news_age_minutes(published_dt)
                    if published_dt is None:
                        stats["missing_date"] += 1
                        add_diagnostic_sample("missing_date", title, source_name, published, url)
                        continue
                    if age_minutes < -5 or age_minutes > 360:
                        stats["outside_time_window"] += 1
                        add_diagnostic_sample("outside_time_window", title, source_name, published, url)
                        continue
                    is_followup = age_minutes > 60
                    summary = clean_html(a.get("summary", ""))[:5000]
                    if not is_yemen_regionally_relevant(title, summary):
                        stats["region_filtered"] += 1
                        add_diagnostic_sample("region_filtered", title, source_name, published, url)
                        continue
                    source_info = a.get("source", {}) or {}
                    original_source_name = source_info.get("title") or source_name
                    original_source_url = source_info.get("href") or ""
                    if source_is_blocked(s, original_source_url, original_source_name):
                        stats["blocked"] += 1
                        add_diagnostic_sample("blocked", title, original_source_name, published, url)
                        continue
                    if is_followup:
                        stats["followup_eligible"] += 1
                    duplicate, match_kind = find_duplicate_event(s, title, url, summary)
                    if duplicate:
                        if not duplicate.summary and summary:
                            duplicate.summary = summary
                        record_additional_source(s, duplicate, original_source_name, url, original_source_url, source_name, published)
                        stats["duplicates_skipped"] += 1
                        if is_followup:
                            stats["followup_duplicates"] += 1
                        stats["duplicate_breakdown"][match_kind] += 1
                        add_diagnostic_sample(
                            "duplicates", title, original_source_name,
                            published, url, duplicate, match_kind
                        )
                        continue
                    coords = detect_city(title + " " + summary)
                    s.add(Event(title=title[:500], summary=summary, category=classify_event(title, summary, "أخبار"),
                                country=a.get("source", {}).get("country",""),
                                location="موقع مستنتج من نص الخبر - يحتاج تأكيد" if coords else "",
                                latitude=str(coords[0]) if coords else "", longitude=str(coords[1]) if coords else "",
                                source_url=url, source_name=original_source_name,
                                publisher_url=original_source_url, ingestion_source=source_name,
                                published_at=published_dt.isoformat(), source_updated_at=source_updated_dt.isoformat() if source_updated_dt else "",
                                published_date_basis=date_basis, event_at="", ingested_at=utc_stamp(),
                                confidence="غير متحقق", status="قيد المراجعة", workflow_status="review",
                                ticker_status="hidden", ticker_published_at=""))
                    stats["added"] += 1
                    if is_followup:
                        stats["followup_added"] += 1
                    add_diagnostic_sample("added", title, original_source_name, published, url)
            except Exception as e:
                error_type = type(e).__name__
                status_code = getattr(getattr(e, "response", None), "status_code", None)
                stats["failed_sources"].append({"source": source_name, "error": error_type, "status_code": status_code})
                source_stat["status"] = "failed"
                print("RSS ERROR:", source_name, repr(e))
            finally:
                if source_stat not in stats["source_diagnostics"]:
                    stats["source_diagnostics"].append(source_stat)
    s.commit()
    summary = "؛ ".join([
        f"أضيف {stats['added']}", f"فُحص {stats['scanned']}",
        f"مكرر {stats['duplicates_skipped']}",
        f"متابعة مؤهلة 1–6 ساعات {stats['followup_eligible']} (جديد {stats['followup_added']}، مكرر {stats['followup_duplicates']})",
        f"بلا تاريخ صالح {stats['missing_date']}", f"أقدم من 6 ساعات {stats['outside_time_window']}",
        f"خارج النطاق {stats['region_filtered']}", f"محظور {stats['blocked']}",
        f"مصادر فاشلة {len(stats['failed_sources'])}"
    ])
    # Store bounded samples in the existing audit table; no schema migration is needed.
    audit_details = {"summary": summary, "diagnostics": stats["diagnostic_samples"],
                     "duplicate_breakdown": stats["duplicate_breakdown"],
                     "source_diagnostics": stats["source_diagnostics"],
                     "failed_sources": stats["failed_sources"]}
    log(s, "استيراد RSS", json.dumps(audit_details, ensure_ascii=False, default=str))
    return stats

@app.post("/api/qa/rss")
async def rss_qa_dry_run(feed_url: str, s: Session = Depends(get_qa_db), u=Depends(admin)):
    """Read-only RSS QA using a separately authenticated SELECT-only PostgreSQL role."""
    allowed_feeds = {
        "https://news.google.com/rss/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86&hl=ar&gl=YE&ceid=YE:ar": "Google News - Yemen Arabic",
        "https://news.google.com/rss/search?q=Yemen+OR+Red+Sea&hl=en-US&gl=US&ceid=US:en": "Google News - Yemen English",
        "https://news.google.com/rss/search?q=%D8%A7%D9%84%D8%B4%D8%B1%D9%82+%D8%A7%D9%84%D8%A3%D9%88%D8%B3%D8%B7&hl=ar&gl=EG&ceid=EG:ar": "Google News - Middle East Arabic",
        "https://feeds.bbci.co.uk/news/world/rss.xml": "BBC News World",
        "https://www.aljazeera.com/xml/rss/all.xml": "Al Jazeera English",
        "https://rss.dw.com/xml/rss-en-all": "Deutsche Welle English",
        "https://www.theguardian.com/world/rss": "The Guardian World",
    }
    source_name = allowed_feeds.get((feed_url or "").strip())
    if not source_name:
        raise HTTPException(400, "هذا المختبر يقبل روابط المصادر المعتمدة فقط")
    started = time.monotonic()
    try:
        # No If-None-Match / If-Modified-Since headers are sent or persisted.
        # This fetch is independent of the production RSS poller's cache state.
        async with httpx.AsyncClient(timeout=20, follow_redirects=True,
                headers={"User-Agent": "YOSIN-Ar-Yemen-Radar-QA/1.0",
                         "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}) as client:
            response = await client.get(feed_url)
            response.raise_for_status()
            feed = feedparser.parse(response.content)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, f"فشل المصدر: HTTP {exc.response.status_code}")
    except httpx.TimeoutException:
        raise HTTPException(504, "انتهت مهلة جلب الخلاصة")
    except Exception as exc:
        raise HTTPException(502, f"تعذر جلب أو تحليل الخلاصة: {type(exc).__name__}")

    report = []
    counts = {"parsed": 0, "would_be_saved": 0, "duplicates": 0,
              "quality_rejected": 0, "outside_time_window": 0,
              "region_filtered": 0, "blocked": 0}
    for item in feed.entries[:100]:
        counts["parsed"] += 1
        title = clean_html(item.get("title", "")).strip()
        url = str(item.get("link", "") or "").strip()
        summary = clean_html(item.get("summary", ""))[:5000]
        published_dt, updated_dt = extract_news_dates(item)
        effective_date = published_dt or updated_dt
        issues = []
        if not title:
            issues.append("عنوان مفقود")
        if len(title) > 500:
            issues.append("العنوان يتجاوز الحد الإنتاجي 500 حرف")
        if not url:
            issues.append("رابط المادة مفقود")
        elif not url.startswith(("http://", "https://")):
            issues.append("صيغة الرابط غير صالحة")
        if effective_date is None:
            issues.append("تاريخ النشر/التحديث غير صالح أو مفقود")
        if not summary:
            issues.append("ملخص غير متاح — لا يمنع الحفظ في المسار الإنتاجي")
        if issues and (not title or not url or effective_date is None or len(title) > 500):
            counts["quality_rejected"] += 1
            report.append({"title": title[:240] or "بدون عنوان", "url": url[:1000],
                           "quality_issues": issues, "would_be_saved": False,
                           "dedup_status": "لم يصل إلى فحص التكرار",
                           "decision": "رفض جودة البيانات"})
            continue
        age_minutes = news_age_minutes(effective_date)
        if age_minutes < -5 or age_minutes > 360:
            counts["outside_time_window"] += 1
            report.append({"title": title[:240], "url": url[:1000], "quality_issues": issues,
                           "would_be_saved": False, "dedup_status": "لم يُفحص — خارج النافذة الزمنية",
                           "decision": "خارج نافذة آخر 6 ساعات"})
            continue
        if not is_yemen_regionally_relevant(title, summary):
            counts["region_filtered"] += 1
            report.append({"title": title[:240], "url": url[:1000], "quality_issues": issues,
                           "would_be_saved": False, "dedup_status": "لم يُفحص — خارج نطاق الصلة",
                           "decision": "غير ذي صلة بالنطاق الإقليمي"})
            continue
        source_info = item.get("source", {}) or {}
        original_source_name = source_info.get("title") or source_name
        original_source_url = source_info.get("href") or ""
        if source_is_blocked(s, original_source_url, original_source_name):
            counts["blocked"] += 1
            report.append({"title": title[:240], "url": url[:1000], "quality_issues": issues,
                           "would_be_saved": False, "dedup_status": "لم يُفحص — المصدر محظور",
                           "decision": "مصدر محظور"})
            continue
        duplicate, match_reason = find_duplicate_event(s, title, url, summary)
        if duplicate:
            counts["duplicates"] += 1
            report.append({"title": title[:240], "url": url[:1000], "quality_issues": issues,
                           "would_be_saved": False, "dedup_status": match_reason,
                           "matched_event_id": duplicate.id,
                           "matched_event_title": (duplicate.title or "")[:240],
                           "decision": "مكرر — لن يُنشأ حدث جديد"})
            continue
        counts["would_be_saved"] += 1
        report.append({"title": title[:240], "url": url[:1000], "quality_issues": issues,
                       "would_be_saved": True, "dedup_status": "new_event",
                       "decision": "مؤهل للحفظ — لم يتم الحفظ"})
    return {"mode": "dry_run_read_only", "read_only": True, "source": source_name,
            "feed_url": feed_url, "parsed_count": counts["parsed"], "counts": counts,
            "items": report, "feed_parse_warning": type(feed.bozo_exception).__name__ if feed.bozo else None,
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "database_isolation": "separate_select_only_postgresql_role",
            "notice": "محاكاة قراءة فقط عبر اتصال PostgreSQL مستقل بصلاحية SELECT فقط ومعاملة READ ONLY: لم تُنشأ أحداث أو مصادر، ولم تُحفظ بصمات أو سجلات تدقيق، ولم تُستخدم ترويسات ETag أو Last-Modified."}


@app.post("/api/ingest/usgs")
async def ingest_usgs(s: Session = Depends(get_db), u=Depends(admin)):
    start_time = datetime.fromtimestamp(time.time() - 7*24*60*60, timezone.utc).isoformat()
    end_time = datetime.now(timezone.utc).isoformat()
    params = {"format": "geojson", "starttime": start_time, "endtime": end_time,
              "minlatitude": 12, "maxlatitude": 32, "minlongitude": 34, "maxlongitude": 60,
              "minmagnitude": 2.5, "orderby": "time", "limit": 200}
    count_params = {k: v for k, v in params.items() if k not in ("format", "orderby", "limit")}
    provider_count = None
    count_check_status = "not_checked"
    count_check_error = ""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            # USGS provides a dedicated count endpoint; keep it independent from GeoJSON metadata.
            try:
                count_response = await client.get(
                    "https://earthquake.usgs.gov/fdsnws/event/1/count", params=count_params
                )
                count_response.raise_for_status()
                count_text = count_response.text.strip()
                if count_text.isdigit():
                    provider_count = int(count_text)
                    count_check_status = "success"
                else:
                    count_check_status = "invalid_response"
                    count_check_error = "استجابة count ليست رقماً صحيحاً"
            except Exception as count_error:
                count_check_status = "failed"
                count_check_error = f"{type(count_error).__name__}: {str(count_error)[:180]}"
                print("USGS COUNT ERROR:", repr(count_error))

            # Non-importing comparison counts: test lower thresholds and a wider regional box.
            diagnostic_counts = {}
            comparisons = {
                "same_area_mag_2_0": {**count_params, "minmagnitude": 2.0},
                "same_area_mag_1_5": {**count_params, "minmagnitude": 1.5},
                "same_area_mag_1_0": {**count_params, "minmagnitude": 1.0},
                "wider_area_mag_2_5": {**count_params, "minlatitude": 5, "maxlatitude": 35,
                                      "minlongitude": 30, "maxlongitude": 65},
                # Control query: same time window and magnitude, without regional bounds.
                "global_area_mag_2_5": {k: v for k, v in count_params.items()
                                        if k not in ("minlatitude", "maxlatitude", "minlongitude", "maxlongitude")},
            }
            for label, comparison_params in comparisons.items():
                try:
                    comparison_response = await client.get(
                        "https://earthquake.usgs.gov/fdsnws/event/1/count",
                        params=comparison_params
                    )
                    comparison_response.raise_for_status()
                    comparison_text = comparison_response.text.strip()
                    diagnostic_counts[label] = int(comparison_text) if comparison_text.isdigit() else None
                except Exception as comparison_error:
                    diagnostic_counts[label] = None
                    print("USGS COMPARISON COUNT ERROR:", label, repr(comparison_error))

            r = await client.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params=params)
            r.raise_for_status()
            data = r.json()
    except Exception as e:
        print("USGS ERROR:", repr(e)); raise HTTPException(502, "تعذر الاتصال بخدمة USGS")
    added = 0
    duplicates = 0
    blocked = 0
    invalid = 0
    samples = {"added": [], "duplicates": []}
    scanned = data.get("features", [])
    for feature in scanned:
        event_id = feature.get("id",""); props = feature.get("properties", {})
        coords = feature.get("geometry", {}).get("coordinates", [])
        if not event_id or len(coords) < 3:
            invalid += 1
            continue
        source_url = props.get("url") or f"https://earthquake.usgs.gov/earthquakes/eventpage/{event_id}"
        if source_is_blocked(s, source_url, "USGS"):
            blocked += 1
            continue
        existing = s.scalar(select(Event).where(Event.source_url == source_url))
        if existing:
            duplicates += 1
            if len(samples["duplicates"]) < 5:
                samples["duplicates"].append({"title": props.get("title") or "حدث زلزالي",
                    "source": "USGS", "url": source_url, "related_event_id": existing.id,
                    "related_event_title": (existing.title or "")[:240]})
            continue
        event_time = props.get("time")
        event_time_iso = datetime.fromtimestamp(event_time/1000, timezone.utc).isoformat() if event_time else ""
        published = datetime.fromtimestamp(props.get("updated", event_time)/1000, timezone.utc).isoformat() if props.get("updated", event_time) else ""
        title = props.get("title") or "حدث زلزالي"
        summary = f"المصدر: USGS | القوة: {props.get('mag')} | العمق: {coords[2]} كم | الموقع: {props.get('place') or 'غير محدد'}"
        s.add(Event(title=title[:500], summary=summary, category="زلازل", country="",
                    location=(props.get("place") or "موقع غير محدد")[:250],
                    latitude=str(coords[1]), longitude=str(coords[0]), source_url=source_url,
                    source_name="USGS", published_at=published, event_at=event_time_iso, ingested_at=utc_stamp(), confidence="مصدر علمي", status="قيد المراجعة",
                    workflow_status="review", ticker_status="hidden", ticker_published_at=""))
        added += 1
        if len(samples["added"]) < 5:
            samples["added"].append({"title": title[:240], "source": "USGS",
                "published_at": published, "url": source_url,
                "location": props.get("place") or "موقع غير محدد", "magnitude": props.get("mag")})
    s.commit()
    provider_meta = data.get("metadata") or {}
    geojson_metadata_count = provider_meta.get("count")
    provider_generated = provider_meta.get("generated")
    query_window = {"starttime": start_time, "endtime": end_time,
                    "minlatitude": params["minlatitude"], "maxlatitude": params["maxlatitude"],
                    "minlongitude": params["minlongitude"], "maxlongitude": params["maxlongitude"],
                    "minmagnitude": params["minmagnitude"], "limit": params["limit"]}
    if provider_count == 0 and len(scanned) == 0:
        result_state = "provider_returned_zero"
    elif provider_count is not None and provider_count > 0 and len(scanned) == 0:
        result_state = "count_positive_geojson_empty"
    elif len(scanned) > 0:
        result_state = "records_received"
    else:
        result_state = "geojson_empty_count_unavailable"
    audit_details = {
        "summary": f"أضيف {added}؛ فُحص {len(scanned)}؛ مكرر {duplicates}؛ محظور {blocked}؛ بيانات غير مكتملة {invalid}",
        "result_state": result_state, "provider_count": provider_count,
        "count_check_status": count_check_status, "count_check_error": count_check_error,
        "diagnostic_counts": diagnostic_counts,
        "geojson_metadata_count": geojson_metadata_count,
        "provider_generated": provider_generated, "query_window": query_window,
        "scanned": len(scanned), "added": added, "duplicates": duplicates,
        "blocked": blocked, "invalid": invalid, "diagnostics": samples,
    }
    log(s, "استيراد زلازل USGS", json.dumps(audit_details, ensure_ascii=False, default=str))
    return {"added": added, "scanned": len(scanned), "duplicates": duplicates,
            "blocked": blocked, "invalid": invalid, "result_state": result_state,
            "provider_count": provider_count, "count_check_status": count_check_status,
            "count_check_error": count_check_error, "diagnostic_counts": diagnostic_counts,
            "geojson_metadata_count": geojson_metadata_count,
            "provider_generated": provider_generated, "query_window": query_window}

@app.post("/api/cron/ingest")
async def cron_ingest(key: str = Header(default="", alias="X-Cron-Key")):
    """نقطة استيراد آمنة لوظائف Render Cron — مرّر CRON_KEY في ترويسة X-Cron-Key."""
    ck = os.getenv("CRON_KEY", "").strip()
    if not ck:
        raise HTTPException(503, "خدمة الاستيراد المجدول غير مفعلة؛ اضبط CRON_KEY أولاً")
    if not secrets.compare_digest(key, ck):
        raise HTTPException(403, "مفتاح غير صالح")
    results = {}
    for fn, name in ((ingest_rss, "RSS"), (ingest_usgs, "USGS"), (ingest_gdelt, "GDELT")):
        db = SessionLocal()
        try:
            results[name] = await fn(s=db, u="cron")
        except Exception as e:
            results[name] = {"error": str(e)[:200]}
        finally:
            db.close()
    return results

@app.get("/health")
@app.get("/healthz")
def health(): return {"ok": True, "status": "ok", "service": "Yemen Radar", "version": "2.0"}

# ===== البذر الأولي + الاستيراد التلقائي =====
SEED_EVENTS = [
    ("اشتباكات في جبهات محافظة مأرب", "أمن", "اليمن", "مأرب", 15.4625, 45.3258),
    ("هجوم بمسيّرة مفخخة في محافظة الحديدة", "أمن", "اليمن", "الحديدة", 14.7979, 42.9545),
    ("انفجار عبوة ناسفة في مدينة تعز", "أمن", "اليمن", "تعز", 13.5795, 44.0209),
    ("غارة جوية تستهدف موقعاً عسكرياً في صنعاء", "أمن", "اليمن", "صنعاء", 15.3694, 44.1910),
    ("تصعيد بحري قرب مضيق باب المندب", "أمن", "البحر الأحمر", "باب المندب", 12.6500, 43.3500),
    ("هزة أرضية بقوة 4.2 قبالة أرخبيل سقطرى", "زلازل", "اليمن", "سقطرى", 12.5100, 53.9000),
    ("لقاءات سياسية لبحث الوضع الإنساني في عدن", "سياسة", "اليمن", "عدن", 12.7855, 45.0187),
    ("مناشدة إنسانية لسكان محافظة صعدة", "إنساني", "اليمن", "صعدة", 16.9400, 43.7600),
    ("تطورات الملف النووي في طهران", "سياسة", "إيران", "طهران", 35.6892, 51.3890),
    ("توترات في مضيق تايوان", "أمن", "تايوان", "مضيق تايوان", 23.6978, 120.9605),
    ("قتال مستمر في الساحل الأفريقي", "أمن", "الساحل", "الساحل الأفريقي", 15.0, 1.0),
    ("تصعيد عسكري في شرق أوكرانيا", "أمن", "أوكرانيا", "شرق أوكرانيا", 49.0, 32.0),
    ("نشاط بحري مكثف في شرق المتوسط", "أمن", "شرق المتوسط", "شرق المتوسط", 34.5, 34.5),
]

def seed_if_empty():
    # Synthetic starter incidents are for explicit local demos only; never seed public deployments.
    if os.getenv("ENABLE_DEMO_SEED", "false").strip().lower() not in ("1", "true", "yes", "on"):
        print("SEED: skipped (ENABLE_DEMO_SEED is not explicitly enabled)")
        return
    s = SessionLocal()
    try:
        if s.scalar(select(func.count(Event.id))): return
        for title, cat, country, loc, lat, lng in SEED_EVENTS:
            s.add(Event(title=title, summary="سجل أولي من قاعدة بيانات المرصد.", category=cat,
                        country=country, location=loc, latitude=str(lat), longitude=str(lng),
                        source_name="مرصد اليمن", source_url="",
                        published_at=datetime.now(timezone.utc).isoformat(),
                        confidence="متوسطة", status="قيد المراجعة"))
        s.add(Source(name="GDELT Project", url="https://www.gdeltproject.org", source_type="بيانات مفتوحة", reliability="مرتفع", notes="قاعدة أخبار عالمية مفتوحة."))
        s.add(Source(name="USGS Earthquakes", url="https://earthquake.usgs.gov", source_type="حكومي", reliability="مرتفع", notes="بيانات الزلازل الرسمية."))
        s.add(Source(name="Google News RSS", url="https://news.google.com", source_type="إعلام", reliability="متوسط", notes="تجميع أخبار آلية."))
        s.add(Verification(claim="انتشار مقطع يزعم سقوط قذيفة في الحديدة", verdict="غير محسوم",
                           evidence="يحتاج تقاطعاً مع مصدر ميداني أو صور قمر صناعي.", analyst="system"))
        s.add(Alert(title="تفعيل منصة مرصد اليمن", details="اكتمل تشغيل المنصة وبدء التغذية التلقائية بالمصادر المفتوحة.", severity="منخفضة"))
        s.commit(); log(s, "تهيئة أولية للبيانات", "seed")
        print("SEED: تم إدخال البيانات الأولية")
    except Exception as e:
        print("SEED ERROR:", repr(e))
    finally:
        s.close()

def seed_monitor_sources():
    """Add a curated, idempotent directory of public news and open-data sources."""
    defaults = [
        ("Google News - Yemen Arabic", "news", "https://news.google.com/rss/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86&hl=ar&gl=YE&ceid=YE:ar", "خلاصة بحث إخبارية عن اليمن باللغة العربية؛ مجمّع وليست جهة صحفية مستقلة."),
        ("BBC News - World", "news", "https://feeds.bbci.co.uk/news/world/rss.xml", "خلاصة RSS للأخبار الدولية من BBC؛ افتح رابط المصدر للتحقق من المادة الأصلية."),
        ("Al Jazeera English", "news", "https://www.aljazeera.com/xml/rss/all.xml", "خلاصة RSS للأخبار الدولية من الجزيرة الإنجليزية."),
        ("Deutsche Welle - English", "news", "https://rss.dw.com/xml/rss-en-all", "خلاصة RSS من دويتشه فيله باللغة الإنجليزية."),
        ("The Guardian - World", "news", "https://www.theguardian.com/world/rss", "خلاصة RSS لقسم العالم في صحيفة The Guardian."),
        ("Google News - Yemen and Red Sea", "news", "https://news.google.com/rss/search?q=Yemen+OR+Red+Sea&hl=en-US&gl=US&ceid=US:en", "خلاصة بحث مجمّعة عن اليمن والبحر الأحمر؛ يلزم الرجوع إلى الناشر الأصلي."),
        ("USGS Earthquake Data", "data", "https://earthquake.usgs.gov/fdsnws/event/1/", "واجهة USGS الرسمية لبيانات الزلازل؛ تُستخدم بياناتها في طبقة الزلازل."),
        ("NASA EONET", "data", "https://eonet.gsfc.nasa.gov/docs/v3", "توثيق واجهة NASA للأحداث البيئية."),
        ("ADSB.lol Open Data", "data", "https://www.adsb.lol/docs/open-data/api", "توثيق واجهة بيانات الطيران المفتوحة ADS-B؛ التغطية والتوافر متغيران."),
        ("NOAA RSS Feeds", "data", "https://www.noaa.gov/rss-feeds", "دليل خلاصات RSS الرسمية للطقس والمحيطات والمناخ."),
        ("Bloomberg Television Live", "stream", "https://www.bloomberg.com/live", "صفحة البث التلفزيوني الرسمية من Bloomberg؛ قد يختلف توفر البث حسب المنطقة."),
        ("Sky News Live", "stream", "https://news.sky.com/watch-live", "صفحة المشاهدة المباشرة الرسمية من Sky News؛ قد تتغير الإتاحة حسب البلد."),
        ("Euronews Live", "stream", "https://www.euronews.com/live", "البث المباشر الرسمي لقناة Euronews."),
        ("DW News Live", "stream", "https://www.dw.com/en/live-tv/s-100825", "صفحة البث التلفزيوني الرسمية لدويتشه فيله؛ توفر اللغات حسب الخدمة."),
        ("CNN Live", "stream", "https://www.cnn.com/videos/live", "صفحة CNN الرسمية للمشاهدة؛ البث الكامل يتطلب اشتراكاً أو تسجيل دخول عبر مزود تلفزيوني في بعض المناطق."),
        ("France 24 Live", "stream", "https://www.france24.com/en/live", "صفحة البث المباشر الرسمية لقناة France 24؛ تتوفر قنوات ولغات متعددة."),
        ("Al Arabiya Live", "stream", "https://live.alarabiya.net/", "صفحة البث المباشر الرسمية لقناة العربية."),
        ("Al Jazeera Live", "stream", "https://www.aljazeera.com/video/live", "صفحة البث المباشر الرسمية لقناة الجزيرة الإنجليزية."),
        ("LiveNOW from FOX", "stream", "https://www.livenowfox.com/live", "البث المباشر الرسمي من LiveNOW from FOX؛ التغطية والإتاحة تختلف حسب المنطقة."),
    ]
    db = SessionLocal()
    try:
        existing = set(db.scalars(select(MonitorSource.url)).all())
        added = 0
        for name, kind, url, description in defaults:
            if url in existing:
                continue
            db.add(MonitorSource(name=name, kind=kind, url=url, description=description, active=True))
            existing.add(url)
            added += 1
        if added:
            db.commit()
            log(db, "إضافة دليل مصادر الرصد الأولي", str(added))
        print(f"MONITOR SOURCES: {added} source(s) added")
    except Exception as e:
        db.rollback()
        print("MONITOR SOURCES SEED ERROR:", repr(e))
    finally:
        db.close()


async def auto_ingest_loop():
    await asyncio.sleep(15)
    while True:
        for fn, name in ((ingest_rss, "RSS"), (ingest_usgs, "USGS"), (ingest_gdelt, "GDELT")):
            db = SessionLocal()
            try:
                await fn(s=db, u="auto-ingest")
            except Exception as e:
                print(f"AUTO-INGEST {name} ERROR:", repr(e))
            finally:
                db.close()
        # A five-minute cycle reduces upstream pressure; per-feed 429 cooldowns remain active.
        await asyncio.sleep(300)

@app.on_event("startup")
async def on_startup():
    # Fail closed if the locked 48-layer baseline is missing or malformed.
    # This validates configuration only; it does not connect or activate providers.
    _load_yosin_layer_manifest()
    if os.getenv("ENABLE_DEMO_SEED", "false").strip().lower() in ("1", "true", "yes", "on"):
        seed_if_empty()
        seed_monitor_sources()
    else:
        print("DEMO SEED: disabled by configuration")

    # External polling is opt-in per deployment. Preview environments stay quiet
    # until their database, credentials, and provider quotas have been configured.
    if os.getenv("ENABLE_AUTO_INGEST", "false").strip().lower() in ("1", "true", "yes", "on"):
        asyncio.create_task(auto_ingest_loop())
    else:
        print("AUTO-INGEST: disabled by configuration")

    if os.getenv("ENABLE_OPENWATERS_AIS", "false").strip().lower() in ("1", "true", "yes", "on"):
        asyncio.create_task(openwaters_ais_loop())
    else:
        print("OPENWATERS AIS: disabled by configuration")

    if os.getenv("ENABLE_AUTO_MARKET_TICKER", "false").strip().lower() in ("1", "true", "yes", "on"):
        asyncio.create_task(auto_market_ticker_loop())
    else:
        print("AUTO MARKET TICKER: disabled by configuration")


# ===== YOSIN Ar API v1 compatibility layer =====
# Additive compatibility endpoints. Legacy routes and existing UI remain unchanged.
# These adapters deliberately reuse the established publication and session rules.

@app.get("/api/v1/dashboard/summary")
def api_v1_dashboard_summary(s: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    total_events = s.scalar(
        select(func.count(Event.id)).where(*_public_event_conditions())
    ) or 0
    published_news = s.scalar(select(func.count(Event.id)).where(
        Event.workflow_status == "approved",
        Event.ticker_status == "published"
    )) or 0
    active_alerts = s.scalar(select(func.count(Alert.id)).where(
        Alert.acknowledged.is_(False)
    )) or 0
    registered_sources = s.scalar(select(func.count(Source.id))) or 0
    return {
        "generated_at": now.isoformat(),
        "timezone": "UTC",
        "events": {"total": int(total_events)},
        "news": {"published": int(published_news)},
        "alerts": {"active": int(active_alerts)},
        "sources": {"registered": int(registered_sources)},
        "status": "available"
    }


@app.get("/api/v1/events")
def api_v1_events(
    q: str = "",
    category: str = "",
    region: str = "",
    limit: int = 100,
    s: Session = Depends(get_db)
):
    # Preserve the established visibility rules for custom/admin-created events.
    rows = events(q=q, s=s)
    if category:
        rows = [row for row in rows if str(row.get("category") or "") == category]
    if region:
        region_key = region.strip().casefold()
        if region_key in ("yemen", "اليمن"):
            rows = [row for row in rows if is_yemen_regionally_relevant(
                str(row.get("title") or ""), str(row.get("summary") or "")
            )]
        elif region_key in ("redsea", "red_sea", "البحر الأحمر"):
            terms = ("البحر الأحمر", "باب المندب", "خليج عدن", "الحديدة",
                     "red sea", "bab el-mandeb", "bab al-mandab",
                     "gulf of aden", "hodeidah")
            rows = [row for row in rows if any(
                term in " ".join(str(row.get(key) or "") for key in
                                 ("title", "summary", "location")).casefold()
                for term in terms
            )]
    safe_limit = max(1, min(int(limit), 200))
    return {"items": rows[:safe_limit], "count": min(len(rows), safe_limit),
            "generated_at": datetime.now(timezone.utc).isoformat(), "timezone": "UTC"}


@app.get("/api/v1/news")
def api_v1_news(
    limit: int = 30,
    category: str = "",
    region: str = "",
    lang: str = "ar",
    s: Session = Depends(get_db)
):
    # The legacy publisher is the source of truth: only approved + published news.
    safe_limit = max(1, min(int(limit), 100))
    language = lang if lang in ("ar", "en", "all") else "ar"
    items = public_news(limit=safe_limit, category=category, region=region,
                        lang=language, s=s)
    return {"items": items, "count": len(items),
            "generated_at": datetime.now(timezone.utc).isoformat(), "language": language}


# ===== YOSIN Ar locked map-layer read contract and session preferences =====
# The manifest is configuration, not evidence of live provider connectivity.
LAYER_MANIFEST_PATH = Path("config/map_layers_48.json")


def _load_yosin_layer_manifest():
    try:
        from app.maps.layer_guard import load_layer_manifest
        return load_layer_manifest(LAYER_MANIFEST_PATH)
    except FileNotFoundError:
        raise HTTPException(503, "تعذر تحميل سجل الطبقات المعتمد")
    except Exception as exc:
        raise HTTPException(503, f"سجل الطبقات غير سليم: {str(exc)[:180]}")


def _read_layer_preferences(request: Request):
    token = request.cookies.get("yr_layer_state", "")
    if not token:
        return {}
    try:
        payload = signer.loads(token)
        if payload.get("exp", 0) < datetime.now(timezone.utc).timestamp():
            return {}
        values = payload.get("layers", {})
        return values if isinstance(values, dict) else {}
    except Exception:
        return {}


@app.get("/api/v1/maps/layers")
def api_v1_map_layers(request: Request):
    manifest = _load_yosin_layer_manifest()
    preferences = _read_layer_preferences(request)
    items = []
    for layer in manifest["layers"]:
        item = dict(layer)
        requested = preferences.get(layer["key"])
        item["requested_enabled"] = bool(requested) if isinstance(requested, bool) else bool(layer["default_enabled"])
        # Provider identity and adapter capability are explicit metadata only.
        # They do not certify reachability, freshness, or live records.
        from app.maps.provider_bindings import get_layer_provider_binding
        binding = get_layer_provider_binding(layer)
        item["provider_binding"] = binding
        item["provider_state"] = binding["state"]
        item["health"] = "unconfigured"
        item["enabled"] = False
        item["activation"] = (
            "adapter_available_not_activated"
            if binding["map_adapter_available"] else "not_connected"
        )
        items.append(item)
    return {
        "schema_version": manifest["schema_version"],
        "locked_count": manifest["locked_count"],
        "count": len(items),
        "categories": manifest["categories"],
        "items": items,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/api/v1/maps/layers/{layer_key}/toggle")
async def api_v1_toggle_map_layer(layer_key: str, request: Request,
                                 response: Response, s: Session = Depends(get_db),
                                 u=Depends(admin)):
    # Same-origin + SameSite cookie checks reduce cross-site preference changes.
    origin = request.headers.get("origin")
    expected_origin = f"{request.url.scheme}://{request.url.netloc}"
    if origin and origin.rstrip("/") != expected_origin.rstrip("/"):
        raise HTTPException(403, "مصدر الطلب غير مسموح")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "صيغة الطلب غير صالحة")
    if not isinstance(body, dict) or not isinstance(body.get("enabled"), bool):
        raise HTTPException(422, "الحقل enabled مطلوب ويجب أن يكون منطقياً")

    manifest = _load_yosin_layer_manifest()
    layer = next((x for x in manifest["layers"] if x["key"] == layer_key), None)
    if layer is None:
        raise HTTPException(404, "الطبقة غير موجودة في السجل المعتمد")
    if body["enabled"]:
        if layer.get("provider") is None:
            raise HTTPException(409, "مزود هذه الطبقة لم يُعتمد بعد؛ لن يتم تفعيل مصدر غير موثق")
        if layer.get("requires_key") and not (os.getenv("YOSIN_LAYER_KEY_" + layer_key.upper()) or "").strip():
            raise HTTPException(409, "مفتاح مزود الطبقة غير مضبوط؛ لم يتم تفعيلها")

    preferences = _read_layer_preferences(request)
    preferences[layer_key] = body["enabled"]
    expires = datetime.now(timezone.utc) + timedelta(hours=12)
    token = signer.dumps({"exp": expires.timestamp(), "layers": preferences})
    response.set_cookie(
        "yr_layer_state", token, httponly=True, secure=request.url.scheme == "https",
        samesite="lax", max_age=43200, path="/"
    )
    log(s, "تغيير تفضيل طبقة خريطة", json.dumps({
        "layer_key": layer_key, "requested_enabled": body["enabled"],
        "actor": str(u)[:80], "activation": "not_connected"
    }, ensure_ascii=False))
    return {
        "ok": True, "layer_key": layer_key,
        "requested_enabled": body["enabled"],
        "enabled": False, "health": "unconfigured",
        "activation": "not_connected",
        "message": "حُفظ التفضيل فقط؛ لا توجد إشارة اتصال أو بيانات مباشرة مؤكدة لهذه الطبقة."
    }


# ===== YOSIN Ar API v1 live-data adapters =====
# These adapters expose existing, provider-backed legacy services without
# introducing a second fetcher, synthetic positions, or new persistence.

@app.get("/api/v1/tracks/aviation")
async def api_v1_aviation_tracks(lat: float = 15.5, lon: float = 47.5, radius: int = 150):
    payload = await live_aircraft(lat=lat, lon=lon, radius=radius)
    return {
        "items": payload.get("states", []),
        "count": int(payload.get("count") or 0),
        "source": payload.get("source"),
        "source_url": payload.get("source_url"),
        "status": payload.get("status", "unknown"),
        "updated_at": payload.get("updated_at"),
        "cached": bool(payload.get("cached", False)),
        "notice": payload.get("notice"),
    }


@app.get("/api/v1/tracks/maritime")
async def api_v1_maritime_tracks(area: str = "all"):
    payload = await live_ais_openwaters_regions(area=area)
    return {
        "items": payload.get("vessels", []),
        "count": int(payload.get("count") or 0),
        "source": payload.get("source", "Open Waters AIS"),
        "status": payload.get("status", "unknown"),
        "updated_at": payload.get("fetched_at") or payload.get("observed_at"),
        "cached": bool(payload.get("cached", False)),
        "regions": payload.get("regions", []),
        "errors": payload.get("errors", []),
    }


@app.get("/api/v1/cameras")
async def api_v1_cameras(
    west: float = -180, south: float = -85, east: float = 180,
    north: float = 85, zoom: int = 4,
):
    payload = await live_public_cameras(
        west=west, south=south, east=east, north=north, zoom=zoom
    )
    return {
        "items": payload.get("items", []),
        "count": int(payload.get("total") or len(payload.get("items") or [])),
        "source": payload.get("source"),
        "source_url": payload.get("source_url"),
        "status": "stale" if payload.get("stale") else ("online" if payload.get("available") else "unknown"),
        "updated_at": payload.get("updated_at"),
        "cached": bool(payload.get("cached", False)),
    }


@app.get("/api/v1/markets")
def api_v1_markets(s: Session = Depends(get_db)):
    payload = public_market_ticker(s=s)
    items = [item for channel in ("energy", "prediction") for item in payload.get(channel, [])]
    return {
        "items": items,
        "count": len(items),
        "channels": payload,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "timezone": "UTC",
    }


@app.post("/api/v1/maps/layers/reset")
def api_v1_reset_map_layers(
    request: Request, response: Response, s: Session = Depends(get_db),
    u=Depends(admin),
):
    origin = request.headers.get("origin")
    expected_origin = f"{request.url.scheme}://{request.url.netloc}"
    if origin and origin.rstrip("/") != expected_origin.rstrip("/"):
        raise HTTPException(403, "مصدر الطلب غير مسموح")
    response.delete_cookie(
        "yr_layer_state", path="/", httponly=True,
        secure=request.url.scheme == "https", samesite="lax",
    )
    log(s, "إعادة ضبط تفضيلات طبقات الخريطة", json.dumps(
        {"actor": str(u)[:80], "activation": "not_connected"}, ensure_ascii=False
    ))
    return {
        "ok": True, "reset": True,
        "message": "أُعيدت تفضيلات الطبقات إلى الإعدادات الافتراضية؛ لم يتم تفعيل أي مصدر بيانات.",
    }


@app.post("/api/v1/admin/news/{event_id}/transition")
def api_v1_news_transition(
    event_id: int, body: dict, s: Session = Depends(get_db), u=Depends(admin)
):
    # Delegate to the established editorial workflow so channel validation,
    # coordinate checks, publication gates and audit logging stay identical.
    return review_event(event_id=event_id, d=body, s=s, u=u)


@app.post("/api/v1/ingest/run")
async def api_v1_ingest_run(
    source: str = "rss", s: Session = Depends(get_db), u=Depends(admin)
):
    source_key = str(source or "").strip().lower()
    runners = {
        "rss": ingest_rss,
        "gdelt": ingest_gdelt,
        "usgs": ingest_usgs,
    }
    runner = runners.get(source_key)
    if runner is None:
        raise HTTPException(400, "مصدر الاستيعاب غير مدعوم؛ الخيارات: rss أو gdelt أو usgs")
    # Existing ingestion handlers own rate limits, source blocking, dedup,
    # publication workflow, and error handling.
    return await runner(s=s, u=u)
