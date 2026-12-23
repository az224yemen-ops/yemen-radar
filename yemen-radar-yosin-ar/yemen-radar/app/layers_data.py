"""جالب بيانات الطبقات — كل طبقة تُربط بمصدر حقيقي أو تُعلن كمرجعية بصدق"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any, Dict, List, Optional

import httpx

from . import sources as src
from .config import FETCH_TIMEOUT

UA = "YOSIN-Ar-Radar/3.0"


def _c() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=FETCH_TIMEOUT, headers={"User-Agent": UA}, follow_redirects=True)


def _ok(layer: str, items: List[Dict[str, Any]], source: str, note: str = "") -> Dict[str, Any]:
    return {"layer": layer, "status": "online" if items else "connected_no_data",
            "count": len(items), "items": items, "source": source, "note": note,
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}


def _ref(layer: str, source: str, note: str) -> Dict[str, Any]:
    return {"layer": layer, "status": "reference", "count": 0, "items": [],
            "source": source, "note": note,
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}


# ---------------------------------------------------------------------------
# Overpass (OpenStreetMap) — استعلامات حقيقية
# ---------------------------------------------------------------------------
OVERPASS_QUERIES: Dict[str, str] = {
    "bases": 'node["military"="base"](10,40,22,60);way["military"="base"](10,40,22,60);',
    "nuclear": 'node["power"="nuclear"](10,40,22,60);way["power"="nuclear"](10,40,22,60);',
    "pipelines": 'way["man_made"="pipeline"](10,40,22,60);',
    "storage": 'node["man_made"="storage_tank"](10,40,22,60);way["man_made"="storage_tank"](10,40,22,60);',
    "datacenters": 'node["telecom"="data_center"](10,40,22,60);way["telecom"="data_center"](10,40,22,60);',
    "roads": 'way["highway"~"motorway|trunk|primary"](12,42,19,54);',
    "industry": 'node["industrial"](10,40,22,60);way["industrial"](10,40,22,60);',
    "minerals": 'node["landuse"="quarry"](10,40,22,60);way["landuse"="quarry"](10,40,22,60);',
}


async def fetch_overpass(layer: str) -> Dict[str, Any]:
    q = OVERPASS_QUERIES.get(layer)
    if not q:
        return _ref(layer, "OpenStreetMap Overpass", "لا استعلام معرف لهذه الطبقة")
    query = f"[out:json][timeout:25];({q});out center 300;"
    try:
        async with _c() as c:
            r = await c.post("https://overpass-api.de/api/interpreter", data={"data": query})
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": layer, "status": "error", "count": 0, "items": [],
                "source": "OpenStreetMap Overpass", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for el in data.get("elements", [])[:300]:
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        tags = el.get("tags") or {}
        items.append({
            "lat": float(lat), "lon": float(lon),
            "title": tags.get("name") or tags.get("name:ar") or tags.get("operator") or layer,
            "detail": ", ".join(f"{k}={v}" for k, v in list(tags.items())[:6]),
            "osm_id": el.get("id"), "osm_type": el.get("type"),
        })
    return _ok(layer, items, "OpenStreetMap Overpass", "بيانات OSM حقيقية")


# ---------------------------------------------------------------------------
# World Bank — مؤشرات حقيقية
# ---------------------------------------------------------------------------
WB_INDICATORS = {
    "economy": "NY.GDP.MKTP.CD",
    "fragility": "PV.EST",
    "resilience": "GE.EST",
    "fuel": "EG.ELC.ACCS.ZS",
}


async def fetch_worldbank(layer: str) -> Dict[str, Any]:
    ind = WB_INDICATORS.get(layer)
    if not ind:
        return _ref(layer, "World Bank", "لا مؤشر معرف")
    url = f"https://api.worldbank.org/v2/country/all/indicator/{ind}?format=json&per_page=400&date=2022:2024"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": layer, "status": "error", "count": 0, "items": [],
                "source": "World Bank", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    seen = set()
    for row in (data[1] if len(data) > 1 else []):
        iso = row.get("countryiso3code")
        val = row.get("value")
        if not iso or val is None or iso in seen:
            continue
        seen.add(iso)
        items.append({"iso3": iso, "country": (row.get("country") or {}).get("value"),
                      "value": val, "year": row.get("date"), "indicator": ind})
    return _ok(layer, items, "World Bank", "مؤشرات حقيقية (تُعرض كقائمة/جدول)")


# ---------------------------------------------------------------------------
# مصادر أخرى حقيقية
# ---------------------------------------------------------------------------
async def fetch_safecast() -> Dict[str, Any]:
    try:
        async with _c() as c:
            r = await c.get("https://api.safecast.org/measurements.json?per_page=200")
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "radiation", "status": "error", "count": 0, "items": [],
                "source": "Safecast", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for m in data:
        lat, lon = m.get("latitude"), m.get("longitude")
        if lat is None or lon is None:
            continue
        items.append({"lat": float(lat), "lon": float(lon),
                      "title": f"{m.get('value')} {m.get('unit') or 'cpm'}",
                      "detail": f"قياس إشعاع — {m.get('captured_at') or ''}"})
    return _ok("radiation", items, "Safecast", "محطات قياس إشعاع حقيقية")


async def fetch_cables() -> Dict[str, Any]:
    url = "https://raw.githubusercontent.com/telegeography/www.submarinecablemap.com/master/public/api/v2/cable/cable-geo.json"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "cables", "status": "error", "count": 0, "items": [],
                "source": "TeleGeography", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for f in data.get("features", [])[:200]:
        geom = f.get("geometry") or {}
        coords = geom.get("coordinates") or []
        if geom.get("type") == "LineString" and coords:
            mid = coords[len(coords) // 2]
            items.append({"lat": mid[1], "lon": mid[0],
                          "title": (f.get("properties") or {}).get("name") or "كابل بحري",
                          "detail": "كابل بحري — TeleGeography"})
    return _ok("cables", items, "TeleGeography", "خرائط الكابلات البحرية الحقيقية")


async def fetch_unhcr() -> Dict[str, Any]:
    url = "https://api.unhcr.org/population/v1/refugees/?limit=200&yearFrom=2023&yearTo=2024&coo=YEM"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "displacement", "status": "error", "count": 0, "items": [],
                "source": "UNHCR", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for row in data.get("items", [])[:200]:
        items.append({"title": f"{row.get('coo_name')} → {row.get('coa_name')}",
                      "detail": f"{row.get('refugees')} لاجئ ({row.get('year')})",
                      "value": row.get("refugees")})
    return _ok("displacement", items, "UNHCR", "بيانات لاجئين حقيقية (بدون إحداثيات)")


async def fetch_ioda() -> Dict[str, Any]:
    url = "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events?limit=100"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "netoutages", "status": "error", "count": 0, "items": [],
                "source": "IODA", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for ev in (data.get("data") or [])[:100]:
        items.append({"title": f"انقطاع إنترنت — {ev.get('entity', {}).get('name') or ev.get('entityCode')}",
                      "detail": f"{ev.get('start')} → {ev.get('end') or 'مستمر'}",
                      "lat": ev.get("lat"), "lon": ev.get("lon")})
    return _ok("netoutages", items, "IODA", "أحداث انقطاع إنترنت حقيقية")


async def fetch_nvd() -> Dict[str, Any]:
    url = "https://services.nvd.nist.gov/rest/json/cves/2.0?resultsPerPage=100"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "cyberincidents", "status": "error", "count": 0, "items": [],
                "source": "NVD", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for v in data.get("vulnerabilities", [])[:100]:
        cve = v.get("cve") or {}
        desc = ""
        for d in cve.get("descriptions", []):
            if d.get("lang") == "en":
                desc = d.get("value", "")
                break
        items.append({"title": cve.get("id"), "detail": desc[:200],
                      "published": cve.get("published")})
    return _ok("cyberincidents", items, "NVD", "ثغرات NVD حقيقية")


async def fetch_disease() -> Dict[str, Any]:
    url = "https://disease.sh/v3/covid-19/countries?yesterday=false"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "disease", "status": "error", "count": 0, "items": [],
                "source": "disease.sh", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for row in data[:200]:
        info = row.get("countryInfo") or {}
        if info.get("lat") and info.get("long"):
            items.append({"lat": info["lat"], "lon": info["long"],
                          "title": row.get("country"),
                          "detail": f"إصابات: {row.get('cases')} · وفيات: {row.get('deaths')}"})
    return _ok("disease", items, "disease.sh", "بيانات وبائية حقيقية")


async def fetch_sanctions() -> Dict[str, Any]:
    url = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            text = r.text
    except Exception as exc:  # noqa: BLE001
        return {"layer": "sanctions", "status": "error", "count": 0, "items": [],
                "source": "OFAC SDN", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    lines = text.splitlines()
    items = []
    for line in lines[1:201]:
        parts = line.split(",")
        if len(parts) > 3:
            p1 = parts[1].strip('"') if len(parts) > 1 else "—"
            p2 = parts[2].strip('"') if len(parts) > 2 else ""
            items.append({"title": p1, "detail": "OFAC SDN — " + p2})
    return _ok("sanctions", items, "OFAC SDN", "قائمة العقوبات الحقيقية")


async def fetch_spaceflight() -> Dict[str, Any]:
    url = "https://api.spaceflightnewsapi.net/v4/articles/?limit=50"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "spaceports", "status": "error", "count": 0, "items": [],
                "source": "Spaceflight News", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = [{"title": a.get("title"), "detail": a.get("newsSite"),
              "url": a.get("url"), "published": a.get("publishedAt")}
             for a in data.get("results", [])[:50]]
    return _ok("spaceports", items, "Spaceflight News", "أخبار إطلاق فضائي حقيقية")


async def fetch_metar() -> Dict[str, Any]:
    url = "https://aviationweather.gov/api/data/metar?bbox=10,40,22,60&format=json"
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "flightdelays", "status": "error", "count": 0, "items": [],
                "source": "Aviation Weather", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = []
    for m in data[:200]:
        if m.get("lat") and m.get("lon"):
            items.append({"lat": m["lat"], "lon": m["lon"],
                          "title": m.get("icaoId") or "محطة",
                          "detail": f"{m.get('temp')}°C · {m.get('rawOb', '')[:80]}"})
    return _ok("flightdelays", items, "Aviation Weather", "تقارير METAR حقيقية")


async def fetch_gdelt_layer(layer: str, query: str) -> Dict[str, Any]:
    try:
        recs = await src.fetch_gdelt(query, 50)
    except Exception as exc:  # noqa: BLE001
        return {"layer": layer, "status": "error", "count": 0, "items": [],
                "source": "GDELT", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    items = [{"title": r["title"], "detail": r["source"], "url": r["url"],
              "published": r["published_at"].isoformat() if r.get("published_at") else None}
             for r in recs]
    return _ok(layer, items, "GDELT", "أخبار GDELT حقيقية (بدون إحداثيات مختلقة)")


async def fetch_climate() -> Dict[str, Any]:
    url = ("https://archive-api.open-meteo.com/v1/archive?latitude=15.35&longitude=44.2"
           "&start_date=2024-01-01&end_date=2024-12-31&daily=temperature_2m_max&timezone=UTC")
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "climate", "status": "error", "count": 0, "items": [],
                "source": "Open-Meteo Archive", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    daily = data.get("daily") or {}
    items = [{"title": f"درجة الحرارة القصوى {t}°C", "detail": d}
             for d, t in zip(daily.get("time", [])[:60], daily.get("temperature_2m_max", [])[:60])]
    return _ok("climate", items, "Open-Meteo Archive", "بيانات مناخية تاريخية حقيقية")


async def fetch_water() -> Dict[str, Any]:
    url = ("https://marine-api.open-meteo.com/v1/marine?latitude=15.0&longitude=45.0"
           "&current=wave_height,wave_direction,wave_period&timezone=UTC")
    try:
        async with _c() as c:
            r = await c.get(url)
            r.raise_for_status()
            data = r.json()
    except Exception as exc:  # noqa: BLE001
        return {"layer": "water", "status": "error", "count": 0, "items": [],
                "source": "Open-Meteo Marine", "note": str(exc)[:200],
                "updated_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    cur = data.get("current") or {}
    return _ok("water", [{"title": f"ارتفاع الموج {cur.get('wave_height')} م",
                          "detail": f"الاتجاه {cur.get('wave_direction')}° · الدورة {cur.get('wave_period')} ث"}],
               "Open-Meteo Marine", "بيانات بحرية حقيقية")


# ---------------------------------------------------------------------------
# الموزّع
# ---------------------------------------------------------------------------
async def fetch_layer(layer_id: str) -> Dict[str, Any]:
    if layer_id in ("natural", "usgs"):
        recs = await src.fetch_usgs()
        return _ok(layer_id, [{"lat": r["lat"], "lon": r["lon"], "title": r["title"],
                               "detail": r["summary"], "url": r["url"]} for r in recs], "USGS")
    if layer_id in ("fires", "eonet"):
        recs = await src.fetch_eonet()
        return _ok(layer_id, [{"lat": r["lat"], "lon": r["lon"], "title": r["title"],
                               "detail": r["summary"], "url": r["url"]} for r in recs], "NASA EONET")
    if layer_id in ("flights", "milactivity"):
        try:
            recs = await src.fetch_adsb()
        except Exception:
            recs = await src.fetch_opensky()
        return _ok(layer_id, [{"lat": r["lat"], "lon": r["lon"],
                               "title": r.get("callsign") or r.get("icao24") or "طائرة",
                               "detail": f"{r.get('type') or '—'} · {r.get('altitude') or '—'} ft · {r.get('speed') or '—'} kt",
                               "military": r.get("military")} for r in recs], "ADSB.lol / OpenSky")
    if layer_id == "ships":
        recs = await src.fetch_digitraffic_ais()
        return _ok(layer_id, [{"lat": r["lat"], "lon": r["lon"],
                               "title": r.get("name") or f"MMSI {r.get('mmsi')}",
                               "detail": f"{r.get('speed') or '—'} kt · {r.get('heading') or '—'}°"} for r in recs],
                   "Digitraffic AIS")
    if layer_id == "orbital":
        iss = await src.fetch_iss()
        return _ok(layer_id, [{"lat": i["lat"], "lon": i["lon"], "title": i["name"],
                               "detail": f"{i.get('altitude_km')} كم · {i.get('velocity_kmh')} كم/س"} for i in iss],
                   "Where the ISS at?")
    if layer_id == "cyberthreats":
        recs = await src.fetch_cisa_kev()
        return _ok(layer_id, [{"title": r["title"], "detail": r["summary"], "url": r["url"]} for r in recs[:200]],
                   "CISA KEV")
    if layer_id == "weather":
        recs = await src.fetch_open_meteo()
        return _ok(layer_id, [{"lat": r["lat"], "lon": r["lon"], "title": r["title"],
                               "detail": r["summary"]} for r in recs], "Open-Meteo")
    if layer_id in OVERPASS_QUERIES:
        return await fetch_overpass(layer_id)
    if layer_id in WB_INDICATORS:
        return await fetch_worldbank(layer_id)
    if layer_id == "radiation":
        return await fetch_safecast()
    if layer_id == "cables":
        return await fetch_cables()
    if layer_id == "displacement":
        return await fetch_unhcr()
    if layer_id == "netoutages":
        return await fetch_ioda()
    if layer_id == "cyberincidents":
        return await fetch_nvd()
    if layer_id == "disease":
        return await fetch_disease()
    if layer_id == "sanctions":
        return await fetch_sanctions()
    if layer_id == "spaceports":
        return await fetch_spaceflight()
    if layer_id == "flightdelays":
        return await fetch_metar()
    if layer_id == "climate":
        return await fetch_climate()
    if layer_id == "water":
        return await fetch_water()
    if layer_id == "hotspots":
        return await fetch_gdelt_layer(layer_id, "yemen OR red sea")
    if layer_id == "conflict":
        return await fetch_gdelt_layer(layer_id, "conflict OR attack")
    if layer_id == "missiles":
        return await fetch_gdelt_layer(layer_id, "missile launch")
    if layer_id == "drones":
        return await fetch_gdelt_layer(layer_id, "drone attack")
    if layer_id == "protests":
        return await fetch_gdelt_layer(layer_id, "protest")
    if layer_id == "jamming":
        return await fetch_gdelt_layer(layer_id, "GPS jamming")
    if layer_id == "yemenalerts":
        return await fetch_gdelt_layer(layer_id, "yemen")
    if layer_id in ("straits", "shipping"):
        from .main import CHOKEPOINTS
        return _ok(layer_id, [{"lat": c["lat"], "lon": c["lon"], "title": c["name"],
                               "detail": c["desc"]} for c in CHOKEPOINTS], "EIA / UNCTAD")
    if layer_id == "yemen_priority":
        from .main import CHOKEPOINTS
        return _ok(layer_id, [{"lat": c["lat"], "lon": c["lon"], "title": c["name"],
                               "detail": c["desc"]} for c in CHOKEPOINTS], "مناطق الأولوية")
    # طبقات مرجعية بلا مصدر حيّ مفتوح
    return _ref(layer_id, "مرجعي", "طبقة مرجعية — لا يوجد مصدر بيانات حيّ مفتوح لهذه الطبقة حالياً")
