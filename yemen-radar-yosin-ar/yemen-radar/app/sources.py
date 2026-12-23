"""سجل المصادر الحقيقية + دوال الجلب — رادار اليمن | YOSIN Ar

كل مصدر هنا حقيقي ومفتوح. لا توجد بيانات وهمية ولا مفاتيح مختلقة.
المصادر التي تتطلب اشتراكاً تُسجَّل بحالة صريحة (requires_key) ولا تُختلق لها بيانات.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional

import httpx

from .config import (
    AISSTREAM_API_KEY, COPERNICUS_CLIENT_ID, COPERNICUS_CLIENT_SECRET,
    EIA_API_KEY, FETCH_TIMEOUT, WINDY_WEBCAMS_API_KEY,
)

UA = "YOSIN-Ar-Radar/3.0 (+https://yemen-radar.onrender.com)"

# ---------------------------------------------------------------------------
# سجل المصادر (وصفي)
# ---------------------------------------------------------------------------
SOURCE_REGISTRY: List[Dict[str, Any]] = [
    {
        "key": "usgs", "name": "USGS Earthquakes", "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson",
        "data_type": "زلازل", "category": "البيئة", "refresh_seconds": 300,
        "rate_limit_note": "مجاني، بدون مفتاح، تحديث كل دقيقة",
    },
    {
        "key": "eonet", "name": "NASA EONET", "url": "https://eonet.gsfc.nasa.gov/api/v3/events",
        "data_type": "أحداث طبيعية", "category": "البيئة", "refresh_seconds": 600,
        "rate_limit_note": "مجاني، بدون مفتاح",
    },
    {
        "key": "gibs", "name": "NASA GIBS", "url": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/",
        "data_type": "صور أقمار صناعية (طبقات)", "category": "الفضاء", "refresh_seconds": 3600,
        "rate_limit_note": "مجاني، بدون مفتاح، WMTS",
    },
    {
        "key": "adsb", "name": "ADSB.lol", "url": "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}",
        "data_type": "تتبع طيران", "category": "الطيران", "refresh_seconds": 60,
        "rate_limit_note": "مجاني، حد طلبات صارم (429 عند التجاوز)",
    },
    {
        "key": "opensky", "name": "OpenSky Network", "url": "https://opensky-network.org/api/states/all",
        "data_type": "تتبع طيران", "category": "الطيران", "refresh_seconds": 120,
        "rate_limit_note": "مجاني للاستخدام غير التجاري، حد يومي",
    },
    {
        "key": "digitraffic", "name": "Digitraffic AIS (Fintraffic)", "url": "https://meri.digitraffic.fi/api/ais/v1/locations",
        "data_type": "AIS سفن", "category": "الملاحة", "refresh_seconds": 120,
        "rate_limit_note": "CC BY 4.0 — تغطية فنلندا والمياه المجاورة فقط",
    },
    {
        "key": "openwaters", "name": "Open Waters AIS", "url": "https://openwaters.io/ais/",
        "data_type": "AIS سفن (بحر الأحمر/عدن)", "category": "الملاحة", "refresh_seconds": 300,
        "rate_limit_note": "لقطات إقليمية عامة؛ التغطية متغيرة",
    },
    {
        "key": "aisstream", "name": "AISStream", "url": "wss://stream.aisstream.io/v0/stream",
        "data_type": "AIS سفن (بث)", "category": "الملاحة", "refresh_seconds": 60,
        "requires_key": True, "key_env": "AISSTREAM_API_KEY",
        "rate_limit_note": "بث WebSocket؛ الخدمة معلن إيقافها في 31-12-2026",
    },
    {
        "key": "eia", "name": "U.S. Energy Information Administration", "url": "https://api.eia.gov/v2/",
        "data_type": "أسعار مرجعية يومية للنفط", "category": "الطاقة", "refresh_seconds": 3600,
        "requires_key": True, "key_env": "EIA_API_KEY",
        "rate_limit_note": "يتطلب مفتاح EIA مجاني؛ أسعار يومية وليست تداولاً لحظياً",
    },
    {
        "key": "cisa_kev", "name": "CISA KEV", "url": "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
        "data_type": "ثغرات مستغلة فعلياً", "category": "الأمن السيبراني", "refresh_seconds": 3600,
        "rate_limit_note": "مجاني، بدون مفتاح",
    },
    {
        "key": "open_meteo", "name": "Open-Meteo", "url": "https://api.open-meteo.com/v1/forecast",
        "data_type": "طقس", "category": "البيئة", "refresh_seconds": 600,
        "rate_limit_note": "مجاني للاستخدام غير التجاري، حد يومي",
    },
    {
        "key": "gdelt", "name": "GDELT DOC 2.0", "url": "https://api.gdeltproject.org/api/v2/doc/doc",
        "data_type": "أخبار/أحداث", "category": "الأخبار", "refresh_seconds": 900,
        "rate_limit_note": "مجاني، حد طلبات (429 عند التجاوز)",
    },
    {
        "key": "rss", "name": "RSS إخبارية", "url": "https://news.google.com/rss/search",
        "data_type": "أخبار", "category": "الأخبار", "refresh_seconds": 600,
        "rate_limit_note": "مجاني، حدود مزود الخبر",
    },
    {
        "key": "iss", "name": "Where the ISS at?", "url": "https://api.wheretheiss.at/v1/satellites/25544",
        "data_type": "موقع ISS", "category": "الفضاء", "refresh_seconds": 30,
        "rate_limit_note": "مجاني، حد لطيف",
    },
    {
        "key": "celestrak", "name": "CelesTrak TLE", "url": "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=tle",
        "data_type": "عناصر مدارية TLE", "category": "الفضاء", "refresh_seconds": 3600,
        "rate_limit_note": "مجاني، بدون مفتاح",
    },
    {
        "key": "copernicus", "name": "Copernicus / Sentinel-2", "url": "https://catalogue.dataspace.copernicus.eu/",
        "data_type": "صور أقمار صناعية", "category": "الفضاء", "refresh_seconds": 3600,
        "requires_key": True, "key_env": "COPERNICUS_CLIENT_ID",
        "rate_limit_note": "يتطلب حساب Copernicus Data Space (OAuth)",
    },
    {
        "key": "windy_webcams", "name": "Windy Webcams", "url": "https://api.windy.com/webcams/api/v3/webcams",
        "data_type": "كاميرات", "category": "الكاميرات", "refresh_seconds": 1800,
        "requires_key": True, "key_env": "WINDY_WEBCAMS_API_KEY",
        "rate_limit_note": "يتطلب مفتاح WINDY_WEBCAMS_API_KEY",
    },
    {
        "key": "youtube_live", "name": "بث إخباري (YouTube)", "url": "https://www.youtube.com/",
        "data_type": "بث إخباري", "category": "الكاميرات", "refresh_seconds": 1800,
        "rate_limit_note": "روابط عامة؛ الحالة تُتحقق دورياً",
    },
]

REGISTRY_BY_KEY = {s["key"]: s for s in SOURCE_REGISTRY}


def source_requires_key(key: str) -> bool:
    return bool(REGISTRY_BY_KEY.get(key, {}).get("requires_key"))


def key_available(key: str) -> bool:
    env = REGISTRY_BY_KEY.get(key, {}).get("key_env", "")
    if not env:
        return True
    return bool({
        "AISSTREAM_API_KEY": AISSTREAM_API_KEY,
        "EIA_API_KEY": EIA_API_KEY,
        "WINDY_WEBCAMS_API_KEY": WINDY_WEBCAMS_API_KEY,
        "COPERNICUS_CLIENT_ID": COPERNICUS_CLIENT_ID,
    }.get(env))


# ---------------------------------------------------------------------------
# أدوات
# ---------------------------------------------------------------------------
def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=FETCH_TIMEOUT,
        headers={"User-Agent": UA, "Accept": "*/*"},
        follow_redirects=True,
    )


def _parse_dt(value: Any) -> Optional[dt.datetime]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(float(value) / (1000 if value > 1e11 else 1), dt.timezone.utc)
        except Exception:
            return None
    s = str(value).strip()
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        pass
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = dt.datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        except Exception:
            continue
    return None


def _valid_coords(lat: Any, lon: Any) -> bool:
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if not (-90 <= la <= 90 and -180 <= lo <= 180):
        return False
    if la == 0 and lo == 0:
        return False
    return True


def region_of(lat: float, lon: float) -> str:
    """تصنيف المنطقة وفق الأولوية الجغرافية للمنصة."""
    if 12.0 <= lat <= 19.5 and 41.5 <= lon <= 54.5:
        if 12.0 <= lat <= 13.5 and 42.5 <= lon <= 44.5:
            return "باب المندب"
        if 12.0 <= lat <= 15.5 and 44.5 <= lon <= 52.0:
            return "خليج عدن"
        if 15.0 <= lat <= 19.5 and 38.0 <= lon <= 44.0:
            return "البحر الأحمر"
        if 12.0 <= lat <= 22.0 and 52.0 <= lon <= 60.0:
            return "بحر العرب"
        return "اليمن"
    if 22.0 <= lat <= 30.5 and 48.0 <= lon <= 57.0:
        return "الخليج العربي"
    if 22.0 <= lat <= 26.5 and 56.0 <= lon <= 60.0:
        return "خليج عُمان"
    if 12.0 <= lat <= 42.0 and 25.0 <= lon <= 63.0:
        return "الشرق الأوسط"
    return "عالمي"


# ---------------------------------------------------------------------------
# الجالبات — كل واحدة تُعيد قائمة سجلات موحّدة
# ---------------------------------------------------------------------------
async def fetch_usgs() -> List[Dict[str, Any]]:
    url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    out = []
    for f in data.get("features", []):
        p = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2 or not _valid_coords(coords[1], coords[0]):
            continue
        mag = p.get("mag")
        out.append({
            "title": f"زلزال بقوة {mag} — {p.get('place') or 'غير محدد'}",
            "summary": f"العمق {coords[2] if len(coords) > 2 else '?'} كم · الحالة: {p.get('status')} · التنبيه: {p.get('alert') or '—'}",
            "category": "زلازل", "severity": "critical" if (mag or 0) >= 6 else "high" if (mag or 0) >= 5 else "notable",
            "lat": float(coords[1]), "lon": float(coords[0]),
            "source": "USGS", "source_url": url, "url": p.get("url") or url,
            "published_at": _parse_dt(p.get("time")),
        })
    return out


async def fetch_eonet() -> List[Dict[str, Any]]:
    url = "https://eonet.gsfc.nasa.gov/api/v3/events?limit=200"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    out = []
    for ev in data.get("events", []):
        geoms = ev.get("geometry") or []
        if not geoms:
            continue
        g = geoms[-1]
        coords = g.get("coordinates")
        if not coords:
            continue
        if isinstance(coords[0], list):
            coords = coords[0]
        if len(coords) < 2 or not _valid_coords(coords[1], coords[0]):
            continue
        cats = ", ".join(c.get("title", "") for c in ev.get("categories", []))
        out.append({
            "title": ev.get("title") or "حدث طبيعي",
            "summary": f"التصنيف: {cats} · المصدر: NASA EONET",
            "category": "أحداث طبيعية", "severity": "notable",
            "lat": float(coords[1]), "lon": float(coords[0]),
            "source": "NASA EONET", "source_url": url,
            "url": ev.get("link") or url,
            "published_at": _parse_dt(g.get("date")),
        })
    return out


async def fetch_cisa_kev() -> List[Dict[str, Any]]:
    url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    out = []
    for v in data.get("vulnerabilities", [])[:400]:
        out.append({
            "title": f"{v.get('cveID')} — {v.get('vendorProject')} {v.get('product')}",
            "summary": (v.get("shortDescription") or "")[:400],
            "category": "أمن سيبراني", "severity": "high",
            "source": "CISA KEV", "source_url": url,
            "url": f"https://nvd.nist.gov/vuln/detail/{v.get('cveID')}",
            "published_at": _parse_dt(v.get("dateAdded")),
            "meta": {"cve": v.get("cveID"), "ransomware": v.get("knownRansomwareCampaignUse")},
        })
    return out


async def fetch_open_meteo(lat: float = 15.35, lon: float = 44.2) -> List[Dict[str, Any]]:
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,weather_code"
        "&timezone=UTC"
    )
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    cur = data.get("current") or {}
    return [{
        "title": f"طقس صنعاء — {cur.get('temperature_2m')}°C",
        "summary": f"الرطوبة {cur.get('relative_humidity_2m')}% · الرياح {cur.get('wind_speed_10m')} كم/س باتجاه {cur.get('wind_direction_10m')}°",
        "category": "طقس", "severity": "info",
        "lat": lat, "lon": lon,
        "source": "Open-Meteo", "source_url": "https://open-meteo.com",
        "url": "https://open-meteo.com", "published_at": _parse_dt(cur.get("time")),
        "meta": cur,
    }]


async def fetch_adsb(lat: float = 15.35, lon: float = 44.2, radius: int = 150) -> List[Dict[str, Any]]:
    url = f"https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}"
    async with _client() as c:
        r = await c.get(url)
        if r.status_code == 429:
            raise RuntimeError("HTTP 429 — حد طلبات ADSB.lol")
        r.raise_for_status()
        data = r.json()
    out = []
    for a in data.get("ac", []) or []:
        if not _valid_coords(a.get("lat"), a.get("lon")):
            continue
        out.append({
            "icao24": a.get("hex"), "callsign": (a.get("flight") or "").strip(),
            "registration": a.get("r"), "type": a.get("t"),
            "altitude": a.get("alt_baro") if isinstance(a.get("alt_baro"), (int, float)) else None,
            "speed": a.get("gs"), "heading": a.get("track"),
            "lat": float(a["lat"]), "lon": float(a["lon"]),
            "last_seen": _parse_dt(a.get("seen_pos")),
            "military": bool(a.get("dbFlags", 0) & 1),
            "source": "ADSB.lol",
        })
    return out


async def fetch_opensky() -> List[Dict[str, Any]]:
    url = "https://opensky-network.org/api/states/all?lamin=10&lomin=40&lamax=22&lomax=60"
    async with _client() as c:
        r = await c.get(url)
        if r.status_code == 429:
            raise RuntimeError("HTTP 429 — حد طلبات OpenSky")
        r.raise_for_status()
        data = r.json()
    out = []
    for s in data.get("states", []) or []:
        if len(s) < 11 or not _valid_coords(s[6], s[5]):
            continue
        out.append({
            "icao24": s[0], "callsign": (s[1] or "").strip(),
            "registration": None, "type": None,
            "altitude": s[7] if s[7] is not None else s[13],
            "speed": s[9], "heading": s[10],
            "lat": float(s[6]), "lon": float(s[5]),
            "last_seen": _parse_dt(s[4]),
            "military": False, "source": "OpenSky",
        })
    return out


async def fetch_digitraffic_ais() -> List[Dict[str, Any]]:
    url = "https://meri.digitraffic.fi/api/ais/v1/locations"
    async with _client() as c:
        r = await c.get(url, headers={"Accept-Encoding": "gzip"})
        r.raise_for_status()
        data = r.json()
    out = []
    for f in data.get("features", []) or []:
        coords = (f.get("geometry") or {}).get("coordinates") or []
        props = f.get("properties") or {}
        if len(coords) < 2 or not _valid_coords(coords[1], coords[0]):
            continue
        out.append({
            "mmsi": props.get("mmsi"), "name": None, "imo": None,
            "ship_type": None, "speed": props.get("sog"), "heading": props.get("cog"),
            "lat": float(coords[1]), "lon": float(coords[0]),
            "last_seen": _parse_dt(props.get("timestampExternal")),
            "source": "Digitraffic AIS",
        })
    return out


async def fetch_openwaters_ais() -> List[Dict[str, Any]]:
    """لقطات إقليمية عامة من Open Waters (بحر الأحمر/عدن)."""
    url = "https://api.openwaters.io/v1/ais/snapshot"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    out = []
    for v in data.get("vessels", []) or []:
        if not _valid_coords(v.get("lat"), v.get("lon")):
            continue
        out.append({
            "mmsi": v.get("mmsi"), "name": v.get("name"), "imo": v.get("imo"),
            "ship_type": v.get("type"), "speed": v.get("speed"), "heading": v.get("course"),
            "lat": float(v["lat"]), "lon": float(v["lon"]),
            "last_seen": _parse_dt(v.get("last_seen")),
            "source": "Open Waters AIS",
        })
    return out


async def fetch_aisstream_ais(read_seconds: float = 10.0) -> List[Dict[str, Any]]:
    """لقطة محدودة من بث AISStream ضمن مناطق اليمن والبحر الأحمر والمحيط الهندي."""
    if not AISSTREAM_API_KEY:
        raise RuntimeError("مفتاح AISSTREAM_API_KEY غير مضبوط")
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("حزمة websockets غير مثبتة") from exc

    boxes = [
        [[12.0, 32.0], [30.0, 44.0]],   # البحر الأحمر
        [[10.0, 42.0], [17.0, 56.0]],   # باب المندب وخليج عدن
        [[4.0, 48.0], [25.0, 72.0]],    # بحر العرب والمحيط الهندي
        [[21.0, 54.0], [28.0, 62.0]],   # خليج عمان
    ]
    out: Dict[str, Dict[str, Any]] = {}
    async with websockets.connect(
        "wss://stream.aisstream.io/v0/stream",
        open_timeout=8, close_timeout=2, ping_interval=20, ping_timeout=20,
        compression="deflate", max_size=2**20,
    ) as ws:
        await ws.send(json.dumps({
            "APIKey": AISSTREAM_API_KEY,
            "BoundingBoxes": boxes,
            "FilterMessageTypes": [
                "PositionReport", "StandardClassBPositionReport",
                "ExtendedClassBPositionReport", "LongRangeAISBroadcastMessage",
            ],
        }))
        deadline = asyncio.get_running_loop().time() + max(3.0, min(read_seconds, 20.0))
        while asyncio.get_running_loop().time() < deadline:
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
            except asyncio.TimeoutError:
                break
            except Exception as exc:
                # انقطاع البث بعد استقبال بعض الرسائل لا يلغي اللقطة الجزئية.
                if out:
                    break
                raise RuntimeError(f"AISStream WebSocket: {str(exc)[:120]}") from exc
            try:
                packet = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
            except (ValueError, UnicodeDecodeError):
                continue
            message_type = packet.get("MessageType", "")
            message = packet.get("Message") or {}
            position = message.get(message_type) or {}
            if message_type not in (
                "PositionReport", "StandardClassBPositionReport",
                "ExtendedClassBPositionReport", "LongRangeAISBroadcastMessage",
            ):
                continue
            lat, lon = position.get("Latitude"), position.get("Longitude")
            if not _valid_coords(lat, lon):
                continue
            meta = packet.get("MetaData") or {}
            mmsi = position.get("UserID") or meta.get("MMSI")
            if not mmsi:
                continue
            out[str(mmsi)] = {
                "mmsi": str(mmsi),
                "name": (meta.get("ShipName") or "").strip() or None,
                "imo": meta.get("IMO") or None,
                "ship_type": meta.get("ShipType") or None,
                "speed": position.get("Sog"),
                "heading": position.get("TrueHeading") or position.get("Cog"),
                "lat": float(lat), "lon": float(lon),
                "last_seen": _parse_dt(position.get("Timestamp")),
                "source": "AISStream",
                "message_type": message_type,
            }
    return list(out.values())


async def fetch_eia_energy() -> List[Dict[str, Any]]:
    """أحدث أسعار EIA اليومية المعلنة لسعر برنت وWTI؛ لا تُحوّل إلى أسعار لحظية."""
    if not EIA_API_KEY:
        raise RuntimeError("مفتاح EIA_API_KEY غير مضبوط")
    series = [
        ("PET.RBRTE.D", "خام برنت", "USD/برميل"),
        ("PET.RWTC.D", "غرب تكساس WTI", "USD/برميل"),
    ]
    out: List[Dict[str, Any]] = []
    async with _client() as client:
        for series_id, name, unit in series:
            response = await client.get(
                f"https://api.eia.gov/v2/seriesid/{series_id}",
                params={"api_key": EIA_API_KEY, "length": 1},
            )
            response.raise_for_status()
            payload = response.json()
            rows = ((payload.get("response") or {}).get("data") or [])
            if not rows:
                continue
            row = rows[0]
            value = row.get("value")
            out.append({
                "series_id": series_id, "name": name, "unit": unit,
                "value": float(value) if value is not None else None,
                "period": row.get("period"), "status": "online" if value is not None else "no_data",
                "source": "U.S. Energy Information Administration (EIA)",
                "source_url": f"https://www.eia.gov/opendata/",
            })
    return out


async def fetch_iss() -> List[Dict[str, Any]]:
    url = "https://api.wheretheiss.at/v1/satellites/25544"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        d = r.json()
    return [{
        "name": "ISS (ZARYA)", "norad_id": 25544,
        "lat": d.get("latitude"), "lon": d.get("longitude"),
        "altitude_km": d.get("altitude"), "velocity_kmh": d.get("velocity"),
        "visibility": d.get("visibility"),
        "source": "Where the ISS at?", "source_url": url,
        "timestamp": _parse_dt(d.get("timestamp")),
    }]


async def fetch_celestrak_tle() -> List[Dict[str, Any]]:
    url = "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=tle"
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        text = r.text
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out = []
    for i in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[i], lines[i + 1], lines[i + 2]
        if not l1.startswith("1 ") or not l2.startswith("2 "):
            continue
        try:
            norad = int(l1[2:7])
            inc = float(l2[8:16])
            raan = float(l2[17:25])
            ecc = float("0." + l2[26:33].strip())
            mean_motion = float(l2[52:63])
        except Exception:
            continue
        out.append({
            "name": name, "norad_id": norad, "tle1": l1, "tle2": l2,
            "inclination": inc, "raan": raan, "eccentricity": ecc,
            "mean_motion": mean_motion,
            "source": "CelesTrak", "source_url": url,
        })
    return out


async def fetch_gdelt(query: str = "yemen", maxrecords: int = 50) -> List[Dict[str, Any]]:
    url = (
        "https://api.gdeltproject.org/api/v2/doc/doc"
        f"?query={query}&mode=artlist&maxrecords={maxrecords}&format=json&sort=datedesc"
    )
    async with _client() as c:
        r = await c.get(url)
        if r.status_code == 429:
            raise RuntimeError("HTTP 429 — حد طلبات GDELT")
        r.raise_for_status()
        data = r.json()
    out = []
    for a in data.get("articles", []) or []:
        out.append({
            "title": a.get("title") or "",
            "summary": "",
            "url": a.get("url") or "",
            "source": a.get("domain") or "GDELT",
            "source_url": "https://www.gdeltproject.org",
            "published_at": _parse_dt(a.get("seendate")),
            "category": "جيوسياسي",
        })
    return out


RSS_FEEDS = [
    ("الجزيرة", "https://www.aljazeera.net/aljazeerarss/a7c186be-1baa-4bd4-9d80-a84db769f779/73d0e1b4-532f-45ef-b135-bfdff8b8cab9"),
    ("BBC عربي", "https://feeds.bbci.co.uk/arabic/rss.xml"),
    ("رويترز", "https://feeds.reuters.com/reuters/worldNews"),
    ("الشرق الأوسط", "https://aawsat.com/feed"),
    ("العربية", "https://www.alarabiya.net/feed/rss2/ar.xml"),
]


async def fetch_rss() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    async with _client() as c:
        for name, url in RSS_FEEDS:
            try:
                r = await c.get(url)
                if r.status_code != 200:
                    continue
                root = ET.fromstring(r.content)
                for item in root.iter("item"):
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    if not title or not link:
                        continue
                    out.append({
                        "title": title,
                        "summary": re.sub(r"<[^>]+>", "", item.findtext("description") or "")[:400],
                        "url": link, "source": name, "source_url": url,
                        "published_at": _parse_dt(item.findtext("pubDate")),
                        "category": "أخبار",
                    })
            except Exception:
                continue
    return out


# ---------------------------------------------------------------------------
# خرائط الجلب
# ---------------------------------------------------------------------------
FETCHERS: Dict[str, Callable[..., Any]] = {
    "usgs": fetch_usgs,
    "eonet": fetch_eonet,
    "cisa_kev": fetch_cisa_kev,
    "open_meteo": fetch_open_meteo,
    "adsb": fetch_adsb,
    "opensky": fetch_opensky,
    "digitraffic": fetch_digitraffic_ais,
    "openwaters": fetch_openwaters_ais,
    "iss": fetch_iss,
    "celestrak": fetch_celestrak_tle,
    "gdelt": fetch_gdelt,
    "rss": fetch_rss,
}


async def run_fetcher(key: str) -> List[Dict[str, Any]]:
    fn = FETCHERS.get(key)
    if not fn:
        raise RuntimeError(f"لا يوجد جالب للمصدر: {key}")
    return await fn()
