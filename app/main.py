import os, io, csv, secrets, asyncio, socket, ssl, re
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, Depends, HTTPException, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, select, func
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from itsdangerous import URLSafeSerializer
from dotenv import load_dotenv
import httpx
import time
import feedparser
from html import unescape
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

def event_priority(text, source_name=""):
    # Priority order: Yemen, Gulf, wider Middle East/Iran, then the rest of the world.
    text = clean_html(text or "").casefold()
    source = clean_html(source_name or "").casefold().strip()
    if source:
        text = text.replace(source, " ")
    yemen_terms = (
        "اليمن", "اليمنية", "اليمنيون", "اليمنيين", "يمني", "يمينية",
        "صنعاء", "عدن", "الحديدة", "تعز", "مأرب", "حضرموت", "شبوة",
        "أبين", "لحج", "الضالع", "صعدة", "الجوف", "المهرة", "سقطرى",
        "الحكومة اليمنية", "مجلس القيادة", "باب المندب", "خليج عدن",
        "الساحل الغربي", "yemen", "yemeni", "sanaa", "sana'a", "aden",
        "hodeidah", "hudaydah", "taiz", "marib", "hadramout", "shabwa",
        "saada", "bab el-mandeb", "gulf of aden"
    )
    if any(term in text for term in yemen_terms):
        return 0
    houthi_terms = ("الحوثي", "الحوثيين", "أنصار الله", "houthi", "houthis")
    red_sea_terms = ("البحر الأحمر", "red sea")
    if any(term in text for term in houthi_terms) and any(term in text for term in red_sea_terms):
        return 0
    gulf_terms = (
        "الخليج", "السعودية", "السعودي", "الإمارات", "الامارات", "الإماراتي",
        "قطر", "القطري", "الكويت", "الكويتي", "البحرين", "البحريني",
        "عمان", "العماني", "مسقط", "الرياض", "جدة", "أبوظبي", "دبي",
        "saudi arabia", "saudi", "united arab emirates", "uae", "qatar",
        "kuwait", "bahrain", "oman", "riyadh", "abu dhabi", "dubai", "muscat"
    )
    if any(term in text for term in gulf_terms):
        return 1
    middle_east_terms = (
        "إيران", "ايران", "الإيراني", "الإيرانية", "طهران", "إسرائيل", "اسرائيل",
        "فلسطين", "الفلسطيني", "غزة", "الضفة الغربية", "لبنان", "اللبناني",
        "بيروت", "سوريا", "السوري", "دمشق", "العراق", "العراقي", "بغداد",
        "الأردن", "الاردن", "الأردني", "مصر", "المصري", "القاهرة",
        "iran", "iranian", "tehran", "israel", "palestine", "palestinian",
        "gaza", "west bank", "lebanon", "beirut", "syria", "damascus",
        "iraq", "baghdad", "jordan", "egypt", "cairo"
    )
    if any(term in text for term in middle_east_terms):
        return 2
    return 3

def is_yemen_relevant(text, source_name=""):
    return event_priority(text, source_name) == 0

def event_sort_key(event):
    text = " ".join((event.title or "", event.summary or "", event.country or "", event.location or ""))
    return (event_priority(text, event.source_name or ""), -event.id)

ADMIN_USER = os.getenv("ADMIN_USERNAME", "admin").strip()
ADMIN_PASS = os.getenv("ADMIN_PASSWORD", "CHANGE-ME").strip()
SECRET = os.getenv("SECRET_KEY", "replace-this-secret")
DB = os.getenv("DATABASE_URL", "sqlite:///./data/yemen_radar.db")
if DB.startswith("postgres://"):
    DB = DB.replace("postgres://", "postgresql://", 1)
if DB.startswith("sqlite"):
    Path("data").mkdir(exist_ok=True)
engine = create_engine(DB, connect_args={"check_same_thread": False} if DB.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()
signer = URLSafeSerializer(SECRET, salt="yr-session")

class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    title = Column(String(500), nullable=False); summary = Column(Text, default="")
    category = Column(String(80), default="عام"); country = Column(String(120), default="")
    location = Column(String(250), default=""); latitude = Column(String(40), default=""); longitude = Column(String(40), default="")
    source_url = Column(Text, default=""); source_name = Column(String(250), default="")
    published_at = Column(String(80), default=""); confidence = Column(String(40), default="غير محدد")
    status = Column(String(60), default="قيد المراجعة"); created_at = Column(DateTime, default=datetime.utcnow)

class Source(Base):
    __tablename__ = "sources"
    id = Column(Integer, primary_key=True); name = Column(String(250), nullable=False); url = Column(Text, default="")
    source_type = Column(String(80), default="إعلام"); reliability = Column(String(40), default="غير مصنف")
    notes = Column(Text, default=""); created_at = Column(DateTime, default=datetime.utcnow)

class Verification(Base):
    __tablename__ = "verifications"
    id = Column(Integer, primary_key=True); claim = Column(Text, nullable=False); verdict = Column(String(80), default="غير محسوم")
    evidence = Column(Text, default=""); analyst = Column(String(120), default="admin"); created_at = Column(DateTime, default=datetime.utcnow)

class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True); title = Column(String(300), nullable=False); details = Column(Text, default="")
    severity = Column(String(40), default="متوسطة"); acknowledged = Column(Boolean, default=False); created_at = Column(DateTime, default=datetime.utcnow)

class Audit(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True); action = Column(String(120)); details = Column(Text, default=""); created_at = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(engine)

def get_db():
    s = SessionLocal()
    try: yield s
    finally: s.close()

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

EVENT_KEYS = ["id","title","summary","category","country","location","latitude","longitude","source_url","source_name","published_at","confidence","status"]

app = FastAPI(title="Yemen Radar API", version="2.0")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# ===== طبقة الطيران الحي: ADSB.lol المجاني مع تخزين مؤقت =====
AIRCRAFT_CACHE = {"data": None, "at": 0}
AIRCRAFT_CACHE_TTL = 60  # تحديث كل دقيقة لتقليل التأخير دون إغراق المصدر
AIRCRAFT_VIEW_CACHE = {}

# تغطية حسب مركز نافذة الخريطة؛ ADSB.lol يحد نصف القطر إلى 250 ميلاً بحرياً.
AIRCRAFT_DEFAULT_CENTER = (15.37, 44.19)

def _adsb_altitude_m(value):
    # ADS-B Exchange-compatible API returns barometric altitude in feet or "ground".
    if isinstance(value, (int, float)):
        return round(value * 0.3048, 1)
    return None

def _adsb_aircraft_state(ac):
    try:
        lat, lon = float(ac.get("lat")), float(ac.get("lon"))
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    # Ignore old position reports; never manufacture or interpolate aircraft positions.
    try:
        seen = float(ac.get("seen_pos", ac.get("seen", 9999)))
    except (TypeError, ValueError):
        seen = 9999
    if seen > 120:
        return None
    try:
        speed_ms = float(ac.get("gs")) * 0.514444 if ac.get("gs") is not None else None
    except (TypeError, ValueError):
        speed_ms = None
    try:
        heading = float(ac.get("track")) if ac.get("track") is not None else None
    except (TypeError, ValueError):
        heading = None
    # Keep the OpenSky-compatible array shape consumed by the existing map layer.
    return [
        str(ac.get("hex") or ""), str(ac.get("flight") or "").strip(),
        str(ac.get("r") or ""), None, None, lon, lat,
        _adsb_altitude_m(ac.get("alt_baro")), None, speed_ms, heading
    ]

@app.get("/api/live/aircraft")
async def live_aircraft(lat: float = 15.37, lon: float = 44.19, radius: int = 250):
    """Civil ADS-B observations near the requested map center; no generated positions."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, "إحداثيات مركز الخريطة غير صالحة")
    if not (25 <= radius <= 250):
        raise HTTPException(400, "نصف قطر الرصد يجب أن يكون بين 25 و250 ميلاً بحرياً")
    key = (round(lat, 1), round(lon, 1), radius)
    now = time.time()
    is_default = key == (round(AIRCRAFT_DEFAULT_CENTER[0], 1), round(AIRCRAFT_DEFAULT_CENTER[1], 1), 250)
    cache = AIRCRAFT_CACHE if is_default else AIRCRAFT_VIEW_CACHE.setdefault(key, {"data": None, "at": 0})
    cached = cache["data"]
    if cached and now - cache["at"] < AIRCRAFT_CACHE_TTL:
        return {**cached, "cached": True, "status": "ok"}
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            response = await client.get(f"https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}")
            response.raise_for_status()
            payload = response.json()
        aircraft = payload.get("ac", [])
        if not isinstance(aircraft, list):
            raise ValueError("صيغة بيانات ADSB.lol غير متوقعة")
        states_by_hex = {}
        for ac in aircraft:
            state = _adsb_aircraft_state(ac)
            if state and state[0]:
                states_by_hex[state[0]] = state
        result = {
            "time": int(time.time()), "states": list(states_by_hex.values()),
            "source": "ADSB.lol", "source_url": "https://www.adsb.lol/docs/open-data/api",
            "license": "ODbL 1.0", "coverage": {"center_lat": lat, "center_lon": lon, "radius_nm": radius},
            "fetched_at": datetime.now(timezone.utc).isoformat()
        }
        cache["data"] = result
        cache["at"] = time.time()
        return {**result, "cached": False, "status": "ok"}
    except Exception as exc:
        print("ADSB.LOL PROXY ERROR:", repr(exc))
        if cached:
            return {**cached, "cached": True, "status": "stale"}
        raise HTTPException(503, "مصدر الطيران غير متاح في هذه المنطقة حالياً؛ لم تُعرض بيانات غير مؤكدة")


# ===== USGS public earthquake feed for the live map =====
USGS_LIVE_CACHE = {"data": None, "at": 0}
USGS_LIVE_CACHE_TTL = 300

@app.get("/api/live/earthquakes")
async def live_earthquakes():
    """Public USGS earthquake observations for the wider Middle East; source locations only."""
    now = time.time()
    cached = USGS_LIVE_CACHE["data"]
    if cached and now - USGS_LIVE_CACHE["at"] < USGS_LIVE_CACHE_TTL:
        return {**cached, "cached": True}
    end = datetime.now(timezone.utc)
    start = datetime.fromtimestamp(now - 7 * 86400, timezone.utc)
    params = {
        "format": "geojson", "starttime": start.isoformat(), "endtime": end.isoformat(),
        "minlatitude": 5, "maxlatitude": 40, "minlongitude": 30, "maxlongitude": 65,
        "minmagnitude": 2.5, "orderby": "time", "limit": 300
    }
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            response = await client.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params=params)
            response.raise_for_status()
            payload = response.json()
        events = []
        for feature in payload.get("features", []):
            props = feature.get("properties") or {}
            geometry = feature.get("geometry") or {}
            coords = geometry.get("coordinates") or []
            if len(coords) < 3:
                continue
            try:
                lon, lat, depth = float(coords[0]), float(coords[1]), float(coords[2])
                magnitude = float(props.get("mag"))
            except (TypeError, ValueError):
                continue
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                continue
            events.append({
                "id": feature.get("id", ""),
                "title": props.get("title") or "حدث زلزالي",
                "place": props.get("place") or "موقع غير محدد",
                "magnitude": magnitude, "depth_km": depth,
                "latitude": lat, "longitude": lon,
                "time": datetime.fromtimestamp(props["time"] / 1000, timezone.utc).isoformat()
                        if props.get("time") else "",
                "url": props.get("url") or ""
            })
        result = {
            "source": "USGS Earthquake Hazards Program",
            "source_url": "https://earthquake.usgs.gov/earthquakes/feed/",
            "fetched_at": end.isoformat(), "count": len(events), "events": events,
            "window": "7 days", "minimum_magnitude": 2.5,
            "notice": "رصد زلزالي منشور من USGS؛ لا يشمل كل الهزات ولا يمثل تنبؤاً."
        }
        USGS_LIVE_CACHE["data"] = result
        USGS_LIVE_CACHE["at"] = time.time()
        return {**result, "cached": False}
    except Exception as exc:
        print("USGS LIVE ERROR:", repr(exc))
        if cached:
            return {**cached, "cached": True, "stale": True}
        raise HTTPException(503, "بيانات الزلازل من USGS غير متاحة حالياً")


# ===== Read-only source status: reports cache age, never fabricates an uptime check =====
@app.get("/api/live/source-status")
def live_source_status():
    now = time.time()
    def cached_source(name, cache, ttl, count_key=None, count_label="سجلات"):
        data = cache.get("data")
        at = cache.get("at") or 0
        if not data or not at:
            state, label, age, count = "unknown", "لم يُجلب بعد", None, None
        else:
            age = max(0, int(now - at))
            stale = age >= ttl
            state = "stale" if stale else "cached"
            label = "نسخة مخزنة قديمة" if stale else "بيانات مخزنة حديثاً"
            count = data.get(count_key) if count_key else None
        return {"name": name, "state": state, "label": label, "age_seconds": age,
                "count": count, "count_label": count_label}
    sources = [
        cached_source("ADSB.lol · الطيران المدني", AIRCRAFT_CACHE, AIRCRAFT_CACHE_TTL),
        cached_source("NASA EONET · الكوارث الطبيعية", EONET_CACHE, EONET_CACHE_TTL, "count", "أحداث"),
        cached_source("USGS · الزلازل", USGS_LIVE_CACHE, USGS_LIVE_CACHE_TTL, "count", "زلازل"),
        {"name": "Copernicus Sentinel-2 · فهرس الصور", "state": "on_demand",
         "label": "يُفحص عند طلب البحث", "age_seconds": None, "count": None},
        {"name": "NASA GIBS · الصور المؤرخة", "state": "on_demand",
         "label": "طبقة صور تُحمّل عند تشغيلها", "age_seconds": None, "count": None}
    ]
    return {"checked_at": datetime.now(timezone.utc).isoformat(),
            "mode": "cache_observation", "sources": sources,
            "notice": "هذه حالة ذاكرة الخادم فقط؛ لا تنفذ فحص اتصال مباشر بالمصادر الخارجية."}

# ===== NASA EONET: كوارث طبيعية منشورة علناً =====
EONET_CACHE = {"data": None, "at": 0}
EONET_CACHE_TTL = 900

@app.get("/api/live/earth-events")
async def live_earth_events():
    """Return open NASA EONET natural-hazard events; only source-provided point locations are mapped."""
    now = time.time()
    cached = EONET_CACHE["data"]
    if cached and now - EONET_CACHE["at"] < EONET_CACHE_TTL:
        return {**cached, "cached": True}
    url = "https://eonet.gsfc.nasa.gov/api/v3/events"
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(url, params={"status": "open", "limit": 100})
            response.raise_for_status()
            payload = response.json()
        events = []
        for item in payload.get("events", []):
            geometries = item.get("geometry") or []
            point = next((g for g in reversed(geometries)
                          if g.get("type") == "Point"
                          and isinstance(g.get("coordinates"), list)
                          and len(g["coordinates"]) >= 2), None)
            coords = point.get("coordinates") if point else None
            if not coords:
                continue
            try:
                lon, lat = float(coords[0]), float(coords[1])
            except (TypeError, ValueError):
                continue
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                continue
            categories = item.get("categories") or []
            links = item.get("sources") or []
            events.append({
                "id": item.get("id"),
                "title": item.get("title") or "حدث طبيعي",
                "category": (categories[0].get("title") if categories else "حدث طبيعي"),
                "date": point.get("date") or "",
                "latitude": lat,
                "longitude": lon,
                "url": item.get("link") or "",
                "source_url": (links[0].get("url") if links else ""),
                "location_type": "NASA EONET point"
            })
        result = {
            "source": "NASA EONET",
            "source_url": "https://eonet.gsfc.nasa.gov/",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "count": len(events),
            "events": events
        }
        EONET_CACHE["data"] = result
        EONET_CACHE["at"] = time.time()
        return {**result, "cached": False}
    except Exception as exc:
        print("NASA EONET ERROR:", repr(exc))
        if cached:
            return {**cached, "cached": True, "stale": True}
        raise HTTPException(503, "مصدر NASA EONET غير متاح حالياً")

@app.get("/api/admin/diagnostics/adsb")
async def diagnose_adsb_connection(user: str = Depends(admin)):
    """Admin-only DNS/TLS connectivity check; does not request or display aircraft data."""
    started = time.monotonic()
    writer = None
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(
                "api.adsb.lol",
                443,
                ssl=True,
                server_hostname="api.adsb.lol"
            ),
            timeout=8
        )
        writer.close()
        await writer.wait_closed()
        return {
            "status": "ok",
            "stage": "dns_tcp_tls",
            "host": "api.adsb.lol",
            "latency_ms": round((time.monotonic() - started) * 1000),
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "message": "تم حل اسم النطاق وإنشاء اتصال TLS بنجاح"
        }
    except socket.gaierror as exc:
        error_type = "dns_error"
        message = "فشل حل اسم النطاق (DNS)"
        detail = str(exc)[:160]
    except asyncio.TimeoutError:
        error_type = "connection_timeout"
        message = "انتهت مهلة الاتصال قبل اكتمال DNS/TCP/TLS"
        detail = "timeout after 8 seconds"
    except ssl.SSLError as exc:
        error_type = "tls_error"
        message = "تم الوصول إلى الخادم لكن تعذّر إكمال مصافحة TLS"
        detail = str(exc)[:160]
    except OSError as exc:
        error_type = "network_error"
        message = "تعذّر إنشاء اتصال الشبكة بالخادم"
        detail = str(exc)[:160]
    except Exception as exc:
        error_type = "unexpected_error"
        message = "حدث خطأ غير متوقع أثناء فحص الاتصال"
        detail = type(exc).__name__
    finally:
        if writer is not None:
            writer.close()
    return {
        "status": "error",
        "stage": error_type,
        "host": "api.adsb.lol",
        "latency_ms": round((time.monotonic() - started) * 1000),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "message": message,
        "detail": detail
    }


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    # One responsive interface for desktop and mobile. Keep the old mobile file
    # in the repository as a rollback reference; do not route users to a second UI.
    return Path("app/static/index.html").read_text(encoding="utf8")

@app.get("/admin", response_class=HTMLResponse)
def admin_page(): return Path("app/static/admin.html").read_text(encoding="utf8")

@app.post("/api/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    username = username.strip()
    password = password.strip()
    if not secrets.compare_digest(username, ADMIN_USER) or not secrets.compare_digest(password, ADMIN_PASS):
        raise HTTPException(401, "بيانات الدخول غير صحيحة")
    tok = signer.dumps({"user": username, "exp": datetime.now(timezone.utc).timestamp() + 43200})
    r = RedirectResponse("/admin", 303)
    r.set_cookie("yr_session", tok, httponly=True, secure=True, samesite="lax", path="/", max_age=43200)
    return r

@app.post("/api/logout")
def logout():
    r = RedirectResponse("/admin", 303); r.delete_cookie("yr_session"); return r

@app.get("/api/me")
def me(u=Depends(admin)): return {"user": u}

# ===== قراءة عامة (تغذي واجهة YOSIN Ar) =====
@app.get("/api/dashboard")
def dashboard(s: Session = Depends(get_db)):
    return {"events": s.scalar(select(func.count(Event.id))) or 0,
            "sources": s.scalar(select(func.count(Source.id))) or 0,
            "verifications": s.scalar(select(func.count(Verification.id))) or 0,
            "alerts": s.scalar(select(func.count(Alert.id)).where(Alert.acknowledged == False)) or 0,
            "latest": [obj(x, EVENT_KEYS) for x in sorted(
                s.scalars(select(Event).order_by(Event.id.desc()).limit(1000)).all(),
                key=event_sort_key)[:10]]}

@app.get("/api/events")
def events(q: str = "", s: Session = Depends(get_db)):
    rows = s.scalars(select(Event).order_by(Event.id.desc()).limit(1000)).all()
    if q:
        needle = q.casefold()
        rows = [x for x in rows if needle in " ".join(
            (x.title or "", x.summary or "", x.country or "", x.location or "")).casefold()]
    rows.sort(key=event_sort_key)
    output = []
    for x in rows:
        item = obj(x, EVENT_KEYS)
        content = " ".join((x.title or "", x.summary or "", x.country or "", x.location or ""))
        if (x.category or "") in ("أخبار", "عام", ""):
            item["category"] = classify_event(content)
        # Re-evaluate only coordinates previously inferred from text; preserve sourced coordinates.
        if "مستنتج" in (x.location or "") or "تقريبي" in (x.location or ""):
            coords = detect_city(" ".join((x.title or "", x.summary or "")))
            if coords:
                item["latitude"], item["longitude"] = str(coords[0]), str(coords[1])
                item["location"] = "موقع مدينة تقريبي مستنتج من نص الخبر - يحتاج تأكيد"
                item["confidence"] = "منخفضة - موقع تقريبي"
            else:
                item["latitude"], item["longitude"] = "", ""
                item["location"] = "لم يحدد موقع دقيق في النص"
                item["confidence"] = "غير محدد - بلا إحداثيات"
        output.append(item)
    return output

@app.get("/api/geojson")
def geojson(s: Session = Depends(get_db)):
    rows = s.scalars(select(Event).order_by(Event.id.desc()).limit(1000)).all()
    feats = []
    for x in rows:
        try:
            lat = float(x.latitude); lng = float(x.longitude)
        except (TypeError, ValueError):
            continue
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            feats.append({"type": "Feature",
                          "geometry": {"type": "Point", "coordinates": [lng, lat]},
                          "properties": {"title": x.title, "category": x.category, "location": x.location,
                                         "confidence": x.confidence, "status": x.status,
                                         "source_name": x.source_name, "published_at": x.published_at}})
    return {"type": "FeatureCollection", "features": feats}

@app.get("/api/sources")
def sources(s: Session = Depends(get_db)):
    return [obj(x, ["id","name","url","source_type","reliability","notes"]) for x in s.scalars(select(Source).order_by(Source.id.desc())).all()]

@app.get("/api/verifications")
def verifications(s: Session = Depends(get_db)):
    return [obj(x, ["id","claim","verdict","evidence","analyst","created_at"]) for x in s.scalars(select(Verification).order_by(Verification.id.desc())).all()]

@app.get("/api/alerts")
def alerts(s: Session = Depends(get_db)):
    return [obj(x, ["id","title","details","severity","acknowledged","created_at"]) for x in s.scalars(select(Alert).order_by(Alert.id.desc())).all()]



# ===== Public intelligence feeds: source-backed, cached and timestamped =====
PUBLIC_FEED_CACHE = {}
PUBLIC_FEED_TTL = 300

async def _read_rss_feed(client, name, url, limit=12):
    response = await client.get(url)
    response.raise_for_status()
    parsed = feedparser.parse(response.text)
    items = []
    for entry in parsed.entries[:limit]:
        link = entry.get("link", "")
        title = clean_html(entry.get("title", "")).strip()
        if not title or not link.startswith("http"):
            continue
        items.append({
            "title": title[:500],
            "summary": clean_html(entry.get("summary", ""))[:900],
            "url": link,
            "published": entry.get("published", entry.get("updated", "")),
            "source": name
        })
    return items

async def _cached_public_feeds(cache_key, feeds, limit=12):
    now = time.time()
    cached = PUBLIC_FEED_CACHE.get(cache_key)
    if cached and now - cached["at"] < PUBLIC_FEED_TTL:
        return {**cached["data"], "cached": True}
    errors = []
    items = []
    async with httpx.AsyncClient(timeout=18, follow_redirects=True,
                                 headers={"User-Agent": "YemenRadar/1.0 (public RSS reader)"}) as client:
        for name, url in feeds:
            try:
                items.extend(await _read_rss_feed(client, name, url, limit))
            except Exception as exc:
                print("PUBLIC RSS ERROR:", name, repr(exc))
                errors.append(name)
    items.sort(key=lambda item: item.get("published", ""), reverse=True)
    if not items and cached:
        return {**cached["data"], "cached": True, "stale": True, "errors": errors}
    result = {
        "items": items[:limit * max(1, len(feeds))],
        "count": min(len(items), limit * max(1, len(feeds))),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sources": [{"name": name, "url": url} for name, url in feeds],
        "failed_sources": errors
    }
    if items:
        PUBLIC_FEED_CACHE[cache_key] = {"data": result, "at": time.time()}
    return {**result, "cached": False}

@app.get("/api/live/news")
async def live_news():
    feeds = [
        ("UN News · الشرق الأوسط", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml"),
        ("UN News · السلام والأمن", "https://news.un.org/feed/subscribe/en/news/topic/peace-and-security/feed/rss.xml"),
        ("Google News · اليمن بالعربية", "https://news.google.com/rss/search?q=Yemen+OR+%D8%A7%D9%84%D9%8A%D9%85%D9%86&hl=ar&gl=YE&ceid=YE:ar")
    ]
    return await _cached_public_feeds("news", feeds, 15)

@app.get("/api/live/diplomacy")
async def live_diplomacy():
    feeds = [
        ("UN News · الشرق الأوسط", "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml"),
        ("UN News · السلام والأمن", "https://news.un.org/feed/subscribe/en/news/topic/peace-and-security/feed/rss.xml"),
        ("UN Geneva · البيانات والإحاطات", "https://www.ungeneva.org/en/news-media/rss")
    ]
    return await _cached_public_feeds("diplomacy", feeds, 10)

@app.get("/api/live/markets")
async def live_markets():
    cache = PUBLIC_FEED_CACHE.get("markets")
    now = time.time()
    if cache and now - cache["at"] < 3600:
        return {**cache["data"], "cached": True}
    url = "https://api.frankfurter.dev/v1/latest?base=USD&symbols=EUR,GBP,JPY,CHF,SAR,AED"
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            payload = response.json()
        result = {
            "base": payload.get("base", "USD"),
            "date": payload.get("date", ""),
            "rates": payload.get("rates", {}),
            "source": "Frankfurter API · ECB reference rates",
            "source_url": "https://www.frankfurter.dev/",
            "notice": "أسعار مرجعية يومية مشتقة من بيانات البنك المركزي الأوروبي؛ ليست أسعار تداول لحظية."
        }
        PUBLIC_FEED_CACHE["markets"] = {"data": result, "at": time.time()}
        return {**result, "cached": False, "fetched_at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        print("MARKETS API ERROR:", repr(exc))
        if cache:
            return {**cache["data"], "cached": True, "stale": True}
        raise HTTPException(503, "تعذر جلب أسعار الصرف المرجعية حالياً")

@app.get("/api/live/energy")
async def live_energy():
    cache = PUBLIC_FEED_CACHE.get("energy")
    now = time.time()
    if cache and now - cache["at"] < 3600:
        return {**cache["data"], "cached": True}
    # FRED's public graph CSV exports the EIA-sourced daily Brent/WTI spot-price series.
    series = {"Brent": "DCOILBRENTEU", "WTI": "DCOILWTICO"}
    values = {}
    async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
        for label, series_id in series.items():
            try:
                response = await client.get(
                    "https://fred.stlouisfed.org/graph/fredgraph.csv",
                    params={"id": series_id, "cosd": (datetime.now(timezone.utc).date().replace(day=1)).isoformat()}
                )
                response.raise_for_status()
                rows = [line.strip().split(",") for line in response.text.splitlines() if "," in line]
                valid = [(row[0], row[1]) for row in rows[1:] if len(row) > 1 and row[1] not in (".", "")]
                if valid:
                    date, value = valid[-1]
                    values[label] = {"value": float(value), "date": date, "unit": "USD/barrel", "series": series_id}
            except Exception as exc:
                print("ENERGY SERIES ERROR:", series_id, repr(exc))
    if not values:
        if cache:
            return {**cache["data"], "cached": True, "stale": True}
        raise HTTPException(503, "بيانات أسعار النفط غير متاحة حالياً من FRED")
    result = {
        "prices": values,
        "source": "FRED · U.S. Federal Reserve Bank; series sourced from EIA",
        "source_url": "https://fred.stlouisfed.org/categories/32255",
        "notice": "أسعار فورية مرجعية يومية (Spot) وليست أسعار عقود لحظية. تاريخ كل قيمة ظاهر بجانبها."
    }
    PUBLIC_FEED_CACHE["energy"] = {"data": result, "at": time.time()}
    return {**result, "cached": False, "fetched_at": datetime.now(timezone.utc).isoformat()}

@app.get("/api/live/forecast")
async def live_forecast():
    cache = PUBLIC_FEED_CACHE.get("forecast")
    now = time.time()
    if cache and now - cache["at"] < 1800:
        return {**cache["data"], "cached": True}
    # Aden city forecast; Open-Meteo provides model output, not a geopolitical prediction.
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": 12.7855, "longitude": 45.0187,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m",
        "hourly": "temperature_2m,precipitation_probability,precipitation,wind_speed_10m",
        "forecast_days": 3, "timezone": "Asia/Aden"
    }
    try:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
        result = {
            "location": "عدن، اليمن",
            "coordinates": {"latitude": 12.7855, "longitude": 45.0187},
            "current": payload.get("current", {}),
            "hourly": payload.get("hourly", {}),
            "timezone": payload.get("timezone", "Asia/Aden"),
            "source": "Open-Meteo",
            "source_url": "https://open-meteo.com/",
            "notice": "توقع جوي آلي لثلاثة أيام؛ ليس تنبؤاً سياسياً أو أمنياً، وقد يتغير مع تحديث النماذج."
        }
        PUBLIC_FEED_CACHE["forecast"] = {"data": result, "at": time.time()}
        return {**result, "cached": False, "fetched_at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        print("FORECAST API ERROR:", repr(exc))
        if cache:
            return {**cache["data"], "cached": True, "stale": True}
        raise HTTPException(503, "خدمة التوقعات الجوية غير متاحة حالياً")

# ===== كتابة — تتطلب صلاحية =====
@app.post("/api/events")
def add_event(d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    if len(str(d.get("title","")).strip()) < 3: raise HTTPException(400, "العنوان مطلوب")
    x = Event(**{k: d.get(k,"") for k in EVENT_KEYS if k != "id"}); s.add(x); s.commit(); s.refresh(x)
    log(s, "إضافة حدث", x.title); return obj(x, EVENT_KEYS)

@app.put("/api/events/{i}")
def edit_event(i: int, d: dict, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, i)
    if not x: raise HTTPException(404, "غير موجود")
    for k in EVENT_KEYS:
        if k != "id" and k in d: setattr(x, k, d[k])
    s.commit(); log(s, "تعديل حدث", str(i)); return obj(x, EVENT_KEYS)

@app.delete("/api/events/{i}")
def del_event(i: int, s: Session = Depends(get_db), u=Depends(admin)):
    x = s.get(Event, i)
    if not x: raise HTTPException(404, "غير موجود")
    s.delete(x); s.commit(); log(s, "حذف حدث", str(i)); return {"ok": True}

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
    x = Verification(claim=d["claim"], verdict=d.get("verdict","غير محسوم"), evidence=d.get("evidence",""), analyst=u)
    s.add(x); s.commit(); s.refresh(x); log(s, "تسجيل تحقق", x.verdict)
    return obj(x, ["id","claim","verdict","evidence","analyst","created_at"])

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
# City-centre coordinates are approximate context only, never exact incident locations.
CITY_COORDS = {
 "Sana'a": (15.3694, 44.1910), "Sanaa": (15.3694, 44.1910), "صنعاء": (15.3694, 44.1910),
 "Aden": (12.7855, 45.0187), "عدن": (12.7855, 45.0187),
 "Taiz": (13.5795, 44.0209), "تعز": (13.5795, 44.0209),
 "Hodeidah": (14.7979, 42.9545), "Hodeida": (14.7979, 42.9545), "الحديدة": (14.7979, 42.9545),
 "Marib": (15.4625, 45.3258), "مأرب": (15.4625, 45.3258),
 "Mukalla": (14.5425, 49.1242), "المكلا": (14.5425, 49.1242),
 "Riyadh": (24.7136, 46.6753), "الرياض": (24.7136, 46.6753),
 "Jeddah": (21.4858, 39.1925), "جدة": (21.4858, 39.1925),
 "Dubai": (25.2048, 55.2708), "دبي": (25.2048, 55.2708),
 "Abu Dhabi": (24.4539, 54.3773), "أبوظبي": (24.4539, 54.3773),
 "Doha": (25.2854, 51.5310), "الدوحة": (25.2854, 51.5310),
 "Tehran": (35.6892, 51.3890), "طهران": (35.6892, 51.3890),
 "Tel Aviv": (32.0853, 34.7818), "تل أبيب": (32.0853, 34.7818),
 "Jerusalem": (31.7683, 35.2137), "القدس": (31.7683, 35.2137),
 "Baghdad": (33.3152, 44.3661), "بغداد": (33.3152, 44.3661),
 "Cairo": (30.0444, 31.2357), "القاهرة": (30.0444, 31.2357),
 "Khartoum": (15.5007, 32.5599), "الخرطوم": (15.5007, 32.5599),
 "Kyiv": (50.4501, 30.5234), "كييف": (50.4501, 30.5234),
}
def detect_city(text):
    text = clean_html(text or "").casefold()
    for city, coords in CITY_COORDS.items():
        term = city.casefold()
        # Whole-token matching prevents accidental hits inside unrelated words.
        pattern = r"(?<!\\w)" + re.escape(term) + r"(?!\\w)"
        if re.search(pattern, text, flags=re.IGNORECASE):
            return coords
    return None

def classify_event(text):
    """Conservative keyword classification for display; ambiguous material stays News."""
    t = clean_html(text or "").casefold()
    groups = [
        ("زلازل", ("زلزال", "هزة أرضية", "earthquake", "seismic", "magnitude")),
        ("إنساني", ("مساعدات", "نازح", "نزوح", "إغاثة", "مجاعة", "مستشفى", "مدنيين", "humanitarian", "aid convoy", "displaced", "famine", "hospital")),
        ("اقتصاد", ("نفط", "أسعار", "اقتصاد", "تجارة", "ميناء", "شحن", "عملة", "تضخم", "oil price", "economy", "trade", "shipping", "inflation", "stock market")),
        ("سياسة", ("رئيس", "وزير", "حكومة", "برلمان", "انتخابات", "مفاوضات", "دبلوماسي", "اتفاق", "ceasefire talks", "president", "minister", "government", "parliament", "election", "diplomacy", "negotiation")),
        ("أمن", ("هجوم", "غارة", "قصف", "اشتباك", "انفجار", "صاروخ", "مسيرة", "مسيّرة", "اعتراض", "قتلى", "جرحى", "attack", "airstrike", "strike", "clash", "explosion", "missile", "drone", "intercepted", "killed", "wounded")),
    ]
    for category, terms in groups:
        if any(term in t for term in terms):
            return category
    return "أخبار"

@app.post("/api/ingest/gdelt")
async def ingest_gdelt(s: Session = Depends(get_db), u=Depends(admin)):
    global GDELT_LAST_REQUEST
    now = time.time()
    if now - GDELT_LAST_REQUEST < 60:
        raise HTTPException(429, "يرجى الانتظار دقيقة قبل إعادة المحاولة")
    GDELT_LAST_REQUEST = now
    try:
        async with httpx.AsyncClient(timeout=25) as c:
            r = await c.get("https://api.gdeltproject.org/api/v2/doc/doc",
                            params={"query": "Yemen OR Saudi Arabia OR UAE OR Qatar OR Kuwait OR Bahrain OR Oman OR Iran OR Iraq OR Syria OR Lebanon OR Israel OR Palestine OR Gaza OR Red Sea OR Gulf of Aden",
                                    "mode": "ArtList", "format": "json", "maxrecords": 50, "sort": "DateDesc"})
            r.raise_for_status(); data = r.json()
    except Exception as e:
        print("GDELT ERROR:", repr(e)); raise HTTPException(502, "تعذر الاتصال بخدمة GDELT")
    n = 0
    for a in data.get("articles", []):
        url = a.get("url", ""); title = clean_html(a.get("title", "")).strip()
        if not url or not title: continue
        if s.scalar(select(Event.id).where(Event.source_url == url)): continue
        coords = detect_city(title)
        category = classify_event(title)
        s.add(Event(title=title[:500], summary="", category=category, country=a.get("sourceCountry",""),
                    location="موقع مدينة تقريبي مستنتج من عنوان الخبر - يحتاج تأكيد" if coords else "",
                    latitude=str(coords[0]) if coords else "", longitude=str(coords[1]) if coords else "",
                    source_url=url, source_name=a.get("domain","GDELT"),
                    published_at=a.get("seendate",""),
                    confidence="منخفضة - موقع تقريبي" if coords else "غير متحقق", status="قيد المراجعة"))
        n += 1
    s.commit(); log(s, "استيراد GDELT", str(n))
    return {"added": n}

@app.post("/api/ingest/rss")
async def ingest_rss(s: Session = Depends(get_db), u=Depends(admin)):
    feeds = [
        ("Google News - Yemen Arabic", "https://news.google.com/rss/search?q=%D8%A7%D9%84%D9%8A%D9%85%D9%86+OR+%D8%B5%D9%86%D8%B9%D8%A7%D8%A1+OR+%D8%B9%D8%AF%D9%86+OR+%D8%A7%D9%84%D8%AD%D9%88%D8%AB%D9%8A%D9%8A%D9%86+OR+%D8%A7%D9%84%D8%A8%D8%AD%D8%B1+%D8%A7%D9%84%D8%A3%D8%AD%D9%85%D8%B1&hl=ar&gl=YE&ceid=YE:ar"),
        ("Google News - Yemen English", "https://news.google.com/rss/search?q=Yemen+OR+Yemeni+OR+Houthi+OR+%22Gulf+of+Aden%22+OR+%22Bab+el-Mandeb%22&hl=en-US&gl=US&ceid=US:en"),
        ("Google News - Gulf", "https://news.google.com/rss/search?q=Saudi+Arabia+OR+UAE+OR+Qatar+OR+Kuwait+OR+Bahrain+OR+Oman+OR+Gulf&hl=en-US&gl=US&ceid=US:en"),
        ("Google News - Iran and Middle East", "https://news.google.com/rss/search?q=Iran+OR+Tehran+OR+Iraq+OR+Syria+OR+Lebanon+OR+Palestine+OR+Israel+OR+Gaza&hl=en-US&gl=US&ceid=US:en"),
        ("Google News - World", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"),
    ]
    added = 0; errors = []
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as c:
        for source_name, feed_url in feeds:
            try:
                r = await c.get(feed_url); r.raise_for_status()
                feed = feedparser.parse(r.text)
                for a in feed.entries:
                    url = a.get("link", ""); title = clean_html(a.get("title", "")).strip()
                    if not url or not title: continue
                    summary = clean_html(a.get("summary", ""))[:5000]
                    source_title = a.get("source", {}).get("title", source_name)
                    existing_event = s.scalar(select(Event).where(Event.source_url == url))
                    coords = detect_city(title + " " + summary)
                    category = classify_event(title + " " + summary)
                    if existing_event:
                        existing_event.title = title[:500]; existing_event.summary = summary
                        existing_event.source_name = a.get("source", {}).get("title", source_name)
                        existing_event.published_at = a.get("published", a.get("updated", ""))
                        existing_event.category = category
                        if coords:
                            existing_event.latitude = str(coords[0]); existing_event.longitude = str(coords[1])
                            existing_event.location = "موقع مدينة تقريبي مستنتج من نص الخبر - يحتاج تأكيد"
                            existing_event.confidence = "منخفضة - موقع تقريبي"
                        elif "مستنتج" in (existing_event.location or "") or "تقريبي" in (existing_event.location or ""):
                            existing_event.latitude = ""; existing_event.longitude = ""
                            existing_event.location = "لم يحدد موقع دقيق في النص"
                            existing_event.confidence = "غير محدد - بلا إحداثيات"
                        continue
                    s.add(Event(title=title[:500], summary=summary, category=category,
                                country=a.get("source", {}).get("country",""),
                                location="موقع مدينة تقريبي مستنتج من نص الخبر - يحتاج تأكيد" if coords else "",
                                latitude=str(coords[0]) if coords else "", longitude=str(coords[1]) if coords else "",
                                source_url=url, source_name=source_title,
                                published_at=a.get("published", a.get("updated","")),
                                confidence="منخفضة - موقع تقريبي" if coords else "غير متحقق", status="قيد المراجعة"))
                    added += 1
            except Exception as e:
                print("RSS ERROR:", source_name, repr(e)); errors.append(source_name)
    s.commit(); log(s, "استيراد RSS", str(added))
    return {"added": added, "failed_sources": errors}

@app.post("/api/ingest/usgs")
async def ingest_usgs(s: Session = Depends(get_db), u=Depends(admin)):
    start_time = datetime.fromtimestamp(time.time() - 7*24*60*60, timezone.utc).isoformat()
    end_time = datetime.now(timezone.utc).isoformat()
    params = {"format": "geojson", "starttime": start_time, "endtime": end_time,
              "minlatitude": 12, "maxlatitude": 32, "minlongitude": 34, "maxlongitude": 60,
              "minmagnitude": 2.5, "orderby": "time", "limit": 200}
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.get("https://earthquake.usgs.gov/fdsnws/event/1/query", params=params)
            r.raise_for_status(); data = r.json()
    except Exception as e:
        print("USGS ERROR:", repr(e)); raise HTTPException(502, "تعذر الاتصال بخدمة USGS")
    added = 0
    for feature in data.get("features", []):
        event_id = feature.get("id",""); props = feature.get("properties", {})
        coords = feature.get("geometry", {}).get("coordinates", [])
        if not event_id or len(coords) < 3: continue
        source_url = props.get("url") or f"https://earthquake.usgs.gov/earthquakes/eventpage/{event_id}"
        if s.scalar(select(Event.id).where(Event.source_url == source_url)): continue
        event_time = props.get("time")
        published = datetime.fromtimestamp(event_time/1000, timezone.utc).isoformat() if event_time else ""
        title = props.get("title") or "حدث زلزالي"
        summary = f"المصدر: USGS | القوة: {props.get('mag')} | العمق: {coords[2]} كم | الموقع: {props.get('place') or 'غير محدد'}"
        s.add(Event(title=title[:500], summary=summary, category="زلازل", country="",
                    location=(props.get("place") or "موقع غير محدد")[:250],
                    latitude=str(coords[1]), longitude=str(coords[0]), source_url=source_url,
                    source_name="USGS", published_at=published, confidence="مصدر علمي", status="قيد المراجعة"))
        added += 1
    s.commit(); log(s, "استيراد زلازل USGS", str(added))
    return {"added": added}

@app.get("/api/cron/ingest")
async def cron_ingest(key: str = ""):
    """نقطة استيراد آمنة لوظائف Render Cron — أبقِ CRON_KEY في متغيرات البيئة."""
    ck = os.getenv("CRON_KEY", "")
    if ck and key != ck: raise HTTPException(403, "مفتاح غير صالح")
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


# ===== Sentinel-2 public catalogue discovery (Copernicus CDSE STAC) =====
S2_SEARCH_LAST = 0

@app.get("/api/satellite/sentinel2/search")
async def search_sentinel2(bbox: str = "", start: str = "", end: str = "", max_cloud: str = "30"):
    """Search public Sentinel-2 L2A catalogue metadata for the map's current extent."""
    global S2_SEARCH_LAST
    now = time.time()
    if now - S2_SEARCH_LAST < 8:
        raise HTTPException(429, "انتظر قليلاً قبل البحث التالي")
    try:
        coords = [float(v.strip()) for v in bbox.split(",")]
        cloud = float(max_cloud)
        if len(coords) != 4 or not (-180 <= coords[0] < coords[2] <= 180 and -90 <= coords[1] < coords[3] <= 90):
            raise ValueError("bbox")
        if not (0 <= cloud <= 100):
            raise ValueError("cloud")
        from datetime import date
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
        if start_date > end_date or (end_date - start_date).days > 365:
            raise ValueError("date range")
    except Exception:
        raise HTTPException(400, "تحقق من حدود الخريطة والتاريخ ونسبة الغيوم")
    S2_SEARCH_LAST = now
    payload = {
        "collections": ["sentinel-2-l2a"],
        "bbox": coords,
        "datetime": f"{start_date.isoformat()}T00:00:00Z/{end_date.isoformat()}T23:59:59Z",
        "limit": 20,
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        "query": {"eo:cloud_cover": {"lte": cloud}}
    }
    try:
        async with httpx.AsyncClient(timeout=35, follow_redirects=True) as client:
            response = await client.post("https://stac.dataspace.copernicus.eu/v1/search", json=payload,
                                         headers={"Accept": "application/geo+json"})
            response.raise_for_status()
            data = response.json()
        items = []
        for feature in data.get("features", []):
            props = feature.get("properties") or {}
            assets = feature.get("assets") or {}
            def asset_url(*keys):
                for key in keys:
                    value = assets.get(key) or {}
                    href = value.get("href")
                    if href and href.startswith("https://"):
                        return href
                return ""
            items.append({
                "id": feature.get("id", ""),
                "datetime": props.get("datetime", ""),
                "cloud_cover": props.get("eo:cloud_cover"),
                "platform": props.get("platform", ""),
                "geometry": feature.get("geometry"),
                "thumbnail": asset_url("thumbnail", "rendered_preview", "preview"),
                "visual": asset_url("visual", "rendered_preview"),
                "item_url": next((link.get("href", "") for link in feature.get("links", [])
                                  if link.get("rel") == "self"), "")
            })
        return {"source": "Copernicus Data Space Ecosystem STAC", "collection": "Sentinel-2 Level-2A",
                "resolution_m": 10, "bbox": coords, "count": len(items), "items": items,
                "note": "نتائج فهرس الصور؛ توفر الصورة وجودتها يتأثران بالغيوم. المعاينة والمعالجة الكاملة تحتاجان خدمة عرض مناسبة."}
    except httpx.HTTPStatusError as e:
        print("SENTINEL-2 STAC HTTP ERROR:", e.response.status_code, e.response.text[:500])
        raise HTTPException(502, "تعذر جلب فهرس Sentinel-2 من كوبرنيكوس حالياً")
    except Exception as e:
        print("SENTINEL-2 STAC ERROR:", repr(e))
        raise HTTPException(502, "تعذر الاتصال بفهرس صور Sentinel-2")
    

# ===== YR Map Intelligence Assistant =====
YR_ASSISTANT_PLACES = [
    (("مضيق هرمز", "هرمز", "strait of hormuz"), "مضيق هرمز", 26.5667, 56.2500, 7),
    (("البحر الاحمر", "البحر الأحمر", "red sea"), "البحر الأحمر", 20.0, 38.5, 5),
    (("خليج عدن", "gulf of aden"), "خليج عدن", 12.0, 48.0, 6),
    (("باب المندب", "باب المندب", "bab el mandeb", "bab al-mandab"), "مضيق باب المندب", 12.5833, 43.3333, 8),
    (("عدن", "aden"), "عدن", 12.7855, 45.0187, 9),
    (("صنعاء", "صنعاء", "sanaa", "sana'a"), "صنعاء", 15.3694, 44.1910, 8),
    (("الحديدة", "hodeidah", "hudaydah"), "الحديدة", 14.7979, 42.9545, 8),
    (("مأرب", "marib"), "مأرب", 15.4625, 45.3258, 8),
    (("تعز", "taiz"), "تعز", 13.5795, 44.0209, 8),
    (("الرياض", "riyadh"), "الرياض", 24.7136, 46.6753, 7),
    (("طهران", "tehran"), "طهران", 35.6892, 51.3890, 7),
    (("الدوحة", "doha"), "الدوحة", 25.2854, 51.5310, 8),
]
def _yr_find_place(question):
    q = (question or "").casefold()
    for aliases, label, lat, lon, zoom in YR_ASSISTANT_PLACES:
        if any(alias.casefold() in q for alias in aliases):
            return {"type": "flyTo", "label": label, "lat": lat, "lon": lon, "zoom": zoom}
    return None

def _yr_event_match(question, rows):
    q = clean_html(question or "").casefold()
    stop = {"ما","ماذا","هل","اين","أين","عن","في","من","الى","إلى","على","آخر","اخر","اليوم","الامس","الأمس","حدث","اخبار","أخبار","اريد","أرني","اعرض","ابحث","خذني","هناك","هذه","هذا","خريطة","المرصد","خلال","اليوم"}
    terms = [w for w in re.findall(r"[\w\u0600-\u06ff]+", q) if len(w) > 2 and w not in stop]
    if not terms:
        return []
    found = []
    for event in rows:
        hay = " ".join((event.title or "", event.summary or "", event.country or "", event.location or "", event.category or "")).casefold()
        if any(term in hay for term in terms):
            found.append(obj(event, EVENT_KEYS))
        if len(found) >= 12:
            break
    return found

@app.post("/api/assistant/ask")
async def yr_assistant_ask(payload: dict, s: Session = Depends(get_db)):
    question = clean_html(str(payload.get("question") or "")).strip()[:1200]
    if len(question) < 2:
        raise HTTPException(400, "اكتب سؤالك أولاً.")
    q = question.casefold()
    place_action = _yr_find_place(q)
    rows = s.scalars(select(Event).order_by(Event.id.desc()).limit(1000)).all()
    items = _yr_event_match(question, rows)
    earthquake_points = []

    if any(term in q for term in ("زلزال", "زلازل", "earthquake", "هزة أرضية")) and any(term in q for term in ("5", "خمسة", "خمس")):
        end = datetime.now(timezone.utc)
        start = end - __import__("datetime").timedelta(hours=24)
        try:
            async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
                response = await client.get(
                    "https://earthquake.usgs.gov/fdsnws/event/1/query",
                    params={"format":"geojson","starttime":start.isoformat(),"endtime":end.isoformat(),
                            "minmagnitude":5,"orderby":"time","limit":100}
                )
                response.raise_for_status()
                data = response.json()
            for feature in data.get("features", []):
                props = feature.get("properties") or {}
                coords = (feature.get("geometry") or {}).get("coordinates") or []
                if len(coords) < 3:
                    continue
                earthquake_points.append({
                    "title": props.get("title") or "حدث زلزالي",
                    "lat": coords[1], "lon": coords[0], "magnitude": props.get("mag"),
                    "place": props.get("place") or "موقع غير محدد",
                    "time": datetime.fromtimestamp(props.get("time", 0)/1000, timezone.utc).isoformat(),
                    "url": props.get("url") or ""
                })
            items = []
            action = {"type":"showPoints","label":"زلازل بقوة 5 فأكثر خلال آخر 24 ساعة","points":earthquake_points}
            answer = ("وجدت " + str(len(earthquake_points)) + " حدثاً زلزالياً في بيانات USGS خلال آخر 24 ساعة بقوة 5 فأكثر. "
                      "هذه رصدات منشورة وليست توقعات؛ افتح المصدر لكل حدث للتحقق من التفاصيل.")
            return {"answer":answer,"action":action,"items":[],"source":"USGS","mode":"data"}
        except Exception as exc:
            print("YR ASSISTANT USGS ERROR:", repr(exc))
            return {"answer":"تعذر الاتصال بخدمة USGS الآن؛ لم أستبدل البيانات بأرقام تقديرية. حاول التحديث لاحقاً.",
                    "action":None,"items":[],"source":"USGS","mode":"data"}

    if place_action:
        return {"answer":"انتقلت إلى " + place_action["label"] + " على الخريطة. يمكنك الآن فحص الطبقات والبيانات المتاحة لهذه المنطقة.",
                "action":place_action,"items":[],"source":"قاعدة المواقع الجغرافية","mode":"map"}

    if any(term in q for term in ("سفن","السفن","ملاحة بحرية","ais","ships","vessels")):
        return {"answer":"لا توجد حالياً وصلة AIS بحرية موثوقة متصلة بمرصد اليمن، لذلك لا أستطيع عرض مواقع السفن أو الادعاء بأنني أراها مباشرة. أستطيع نقلك إلى البحر الأحمر أو مضيق هرمز، ويمكن إضافة بيانات بحرية لاحقاً عند توفير مصدر مرخّص وموثوق.",
                "action":None,"items":[],"source":"حالة تكامل المصادر","mode":"data"}
    if any(term in q for term in ("طائرات عسكرية","طائرة عسكرية","military aircraft","مقاتلات","مسيرات عسكرية")):
        return {"answer":"لا أوفر تتبعاً عملياتياً للطائرات العسكرية أو المسيّرات. يمكن للمرصد عرض بيانات الطيران المدني العامة ADS-B ضمن حدود تغطية المصدر، من دون استنتاج أن غياب الإشارة يعني خلو المجال الجوي.",
                "action":None,"items":[],"source":"سياسة عرض البيانات","mode":"data"}
    if any(term in q for term in ("كاميرا","كاميرات","بث مباشر","live camera","webcam")):
        return {"answer":"لا يوجد حالياً تكامل بث كاميرات موثّق داخل المرصد. لن أُظهر بثاً مجهول المصدر أو غير مرخّص. يمكنك استخدام قسم «كاميرات مراقبة» لمعرفة حالة المصادر العامة المتاحة.",
                "action":None,"items":[],"source":"حالة تكامل المصادر","mode":"data"}
    if any(term in q for term in ("السوق","الأسواق","النفط","الذهب","البيتكوين","bitcoin","gold","oil","سعر")):
        return {"answer":"أستطيع قراءة المؤشرات المرتبطة حالياً بالمرصد، لكن أسعار العملات المرجعية اليومية وأسعار النفط المنشورة ليست أسعار تداول لحظية، ولا توجد حالياً وصلة موثقة لأسعار الذهب والبيتكوين. افتح قسمي «الأسواق» و«أسواق الطاقة» لمراجعة المصدر وتاريخ آخر ملاحظة.",
                "action":{"type":"openTab","tab":"markets"},"items":[],"source":"مصادر الأسواق المتصلة","mode":"data"}
    if any(term in q for term in ("طقس","الطقس","توقعات جوية","weather")):
        return {"answer":"سأفتح قسم التنبؤات الجوية المرتبط حالياً بنموذج Open-Meteo لمدينة عدن. هذه توقعات طقس وليست تنبؤات سياسية أو أمنية.",
                "action":{"type":"openTab","tab":"forecast"},"items":[],"source":"Open-Meteo","mode":"data"}

    context = []
    for event in (items[:10] if items else rows[:10]):
        context.append({
            "title": event.title, "summary": event.summary, "category": event.category,
            "location": event.location, "country": event.country,
            "source": event.source_name, "published_at": event.published_at,
            "url": event.source_url, "confidence": event.confidence, "status": event.status
        })
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if api_key:
        model = os.getenv("OPENAI_MODEL", "gpt-6.3-astra").strip()
        instructions = (
            "أنت مساعد مرصد اليمن YR، مساعد جغرافي وتحليلي عربي. أجب بالعربية الواضحة وباختصار. "
            "اعتمد على سياق السجلات المرفق فقط عند وصف أحداث المرصد، واذكر المصدر والتاريخ ودرجة الثقة إن وجدت. "
            "لا تخترع أحداثاً أو أسعاراً أو بثاً أو مواقع. إذا لم تكف البيانات فقل ذلك صراحة. "
            "ميّز بين الخبر والادعاء والتحقق. لا تقدم تتبعاً عملياتياً للطائرات العسكرية أو المسيّرات أو أهدافاً تكتيكية. "
            "لا تدّعِ وجود AIS أو كاميرات أو أسعار لحظية غير متصلة. التوقعات المستقبلية احتمالية وليست حقائق."
        )
        try:
            async with httpx.AsyncClient(timeout=35) as client:
                response = await client.post(
                    "https://api.openai.com/v1/responses",
                    headers={"Authorization":"Bearer " + api_key,"Content-Type":"application/json"},
                    json={"model":model,"instructions":instructions,
                          "input":"سؤال المستخدم: "+question+"\n\nسجلات مرصد اليمن المتاحة (قد تكون غير مكتملة أو قديمة):\n"+__import__("json").dumps(context,ensure_ascii=False),
                          "max_output_tokens":500,"store":False}
                )
                response.raise_for_status()
                result = response.json()
            answer_parts = []
            for output in result.get("output", []):
                if output.get("type") == "message":
                    for part in output.get("content", []):
                        if part.get("type") == "output_text" and part.get("text"):
                            answer_parts.append(part["text"])
            answer = "\n".join(answer_parts).strip()
            if answer:
                return {"answer":answer,"action":None,"items":items[:10],"source":"OpenAI Responses API + سجلات المرصد","mode":"ai"}
        except Exception as exc:
            print("YR ASSISTANT AI ERROR:", repr(exc))

    if items:
        return {"answer":"وجدت مواد مرتبطة بسؤالك في قاعدة المرصد. راجع النتائج أدناه؛ وهي سجلات أولية قيد المراجعة وليست حكماً بصحة الادعاءات.",
                "action":{"type":"showEvents"},"items":items[:10],"source":"قاعدة بيانات مرصد اليمن","mode":"data"}
    return {"answer":"لم أجد سجلات كافية للإجابة من قاعدة المرصد. يمكن تفعيل الإجابات الذكية بإضافة OPENAI_API_KEY كمتغير سري في Render؛ سيبقى المفتاح على الخادم ولن يظهر في المتصفح. وحتى ذلك الحين أستطيع تنفيذ أوامر المواقع والبيانات المتصلة فقط.",
            "action":None,"items":[],"source":"قاعدة بيانات مرصد اليمن","mode":"data"}


@app.get("/health")
def health(): return {"status": "ok", "service": "Yemen Radar", "version": "2.0"}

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
        await asyncio.sleep(1200)

@app.on_event("startup")
async def on_startup():
    seed_if_empty()
    asyncio.create_task(auto_ingest_loop())


# ===== PWA: service worker at root scope for both desktop and mobile =====
from fastapi.responses import Response

@app.get("/sw.js")
def pwa_service_worker():
    worker = Path("app/static/sw.js").read_text(encoding="utf8")
    return Response(
        content=worker,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"}
    )
