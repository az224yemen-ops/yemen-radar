from __future__ import annotations

import math
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx


_TIMEOUT = httpx.Timeout(10.0, connect=4.0)
_CACHE_SECONDS = 45
_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_HEADERS = {"User-Agent": "YOSIN-Ar-Independent-Platform/0.1 (public-data client)"}


def _cache_key(provider: str, params: dict[str, Any] | None = None) -> tuple[str, str]:
    return provider, repr(sorted((params or {}).items()))


def clear_provider_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _result(provider: str, state: str, records: list[dict[str, Any]] | None = None,
            detail: str | None = None, source_url: str | None = None) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    rows = records or []
    return {"provider": provider, "state": state, "is_live": state in {"online", "connected_empty"},
            "fetched_at": fetched_at if state in {"online", "connected_empty"} else None,
            "count": len(rows), "records": rows, "detail": detail, "source_url": source_url, "cached": False}


def _get_json(provider: str, url: str, params: dict[str, Any] | None = None,
              transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    cache_key = _cache_key(provider, params)
    if use_cache and transport is None:
        with _CACHE_LOCK:
            item = _CACHE.get(cache_key)
            if item and item[0] > time.monotonic():
                cached = dict(item[1])
                cached["cached"] = True
                return None, cached
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=False, trust_env=False,
                          headers=_HEADERS, transport=transport) as client:
            response = client.get(url, params=params)
        if response.status_code == 429:
            return None, _result(provider, "limited", detail="The provider rate limit was reached.", source_url=url)
        if not response.is_success:
            return None, _result(provider, "error", detail=f"Provider returned HTTP {response.status_code}.", source_url=url)
        try:
            data = response.json()
        except ValueError:
            return None, _result(provider, "invalid_response", detail="Provider response was not valid JSON.", source_url=url)
        if not isinstance(data, dict):
            return None, _result(provider, "invalid_response", detail="Provider response had an unexpected JSON shape.", source_url=url)
        return data, None
    except httpx.TimeoutException:
        return None, _result(provider, "timeout", detail="Provider request timed out.", source_url=url)
    except httpx.HTTPError:
        return None, _result(provider, "unavailable", detail="Provider connection failed.", source_url=url)


def _finish(provider: str, url: str, records: list[dict[str, Any]], transport: httpx.BaseTransport | None,
            use_cache: bool, detail: str | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    state = "online" if records else "connected_empty"
    result = _result(provider, state, records, detail, url)
    if use_cache and transport is None:
        key = _cache_key(provider, params)
        with _CACHE_LOCK:
            _CACHE[key] = (time.monotonic() + _CACHE_SECONDS, result)
    return result


def check_usgs(transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider, url = "usgs", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
    data, failure = _get_json(provider, url, transport=transport, use_cache=use_cache)
    if failure:
        return failure
    features = data.get("features")
    if not isinstance(features, list):
        return _result(provider, "invalid_response", detail="USGS response has no feature list.", source_url=url)
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    generated = metadata.get("generated")
    if isinstance(generated, (int, float)) and generated > now_ms + 5 * 60 * 1000:
        return _result(provider, "invalid_response", detail="USGS feed generation time is in the future.", source_url=url)
    records = []
    for item in features[:100]:
        if not isinstance(item, dict):
            continue
        props = item.get("properties")
        geometry = item.get("geometry")
        props = props if isinstance(props, dict) else {}
        geometry = geometry if isinstance(geometry, dict) else {}
        event_time = props.get("time")
        if isinstance(event_time, (int, float)) and event_time > now_ms + 5 * 60 * 1000:
            return _result(provider, "invalid_response", detail="USGS event timestamp is in the future.", source_url=url)
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        point = None
        if isinstance(coords, list) and len(coords) >= 2 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in coords[:2]):
            point = {"longitude": float(coords[0]), "latitude": float(coords[1])}
        records.append({"id": item.get("id"), "title": props.get("title"), "magnitude": props.get("mag"),
                        "place": props.get("place"), "time": props.get("time"), "url": props.get("url"), "point": point})
    return _finish(provider, url, records, transport, use_cache)


def check_eonet(transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider, url = "nasa_eonet", "https://eonet.gsfc.nasa.gov/api/v3/events"
    params = {"status": "open", "limit": 100}
    data, failure = _get_json(provider, url, params, transport, use_cache)
    if failure:
        return failure
    events = data.get("events")
    if not isinstance(events, list):
        return _result(provider, "invalid_response", detail="NASA EONET response has no event list.", source_url=url)
    records = []
    for item in events:
        if not isinstance(item, dict):
            continue
        geoms = item.get("geometry") if isinstance(item.get("geometry"), list) else []
        point = None
        if geoms:
            last = geoms[-1]
            coords = last.get("coordinates") if isinstance(last, dict) else None
            if isinstance(coords, list) and len(coords) >= 2 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in coords[:2]):
                point = {"longitude": float(coords[0]), "latitude": float(coords[1])}
        last_geometry = geoms[-1] if geoms and isinstance(geoms[-1], dict) else {}
        records.append({"id": item.get("id"), "title": item.get("title"), "categories": item.get("categories", []),
                        "updated": last_geometry.get("date"),
                        "source_url": item.get("link"), "point": point})
    return _finish(provider, url, records, transport, use_cache, params=params)


def check_adsb(lat: float = 15.5, lon: float = 47.5, distance_nm: int = 150,
               transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider = "adsb_lol"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 10 <= distance_nm <= 250):
        return _result(provider, "invalid_request", detail="Coordinates or radius are outside accepted bounds.")
    url = f"https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{distance_nm}"
    data, failure = _get_json(provider, url, transport=transport, use_cache=use_cache)
    if failure:
        return failure
    aircraft = data.get("ac")
    if not isinstance(aircraft, list):
        return _result(provider, "invalid_response", detail="ADSB.lol response has no aircraft list.", source_url=url)
    records = []
    for item in aircraft[:500]:
        if not isinstance(item, dict):
            continue
        latitude, longitude = item.get("lat"), item.get("lon")
        point = None
        if isinstance(latitude, (int, float)) and isinstance(longitude, (int, float)) and math.isfinite(latitude) and math.isfinite(longitude):
            point = {"latitude": float(latitude), "longitude": float(longitude)}
        flight = item.get("flight")
        records.append({"icao24": item.get("hex"), "callsign": flight.strip() if isinstance(flight, str) else "",
                        "registration": item.get("r"), "type": item.get("t"), "barometric_altitude": item.get("alt_baro"),
                        "ground_speed": item.get("gs"), "track": item.get("track"), "last_position_seconds": item.get("seen_pos"),
                        "point": point, "classification": "unknown"})
    return _finish(provider, url, records, transport, use_cache,
                   "Aircraft category is not inferred; military status is unknown unless separately sourced.")


def check_open_meteo(lat: float = 15.5, lon: float = 47.5,
                     transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider, url = "open_meteo", "https://api.open-meteo.com/v1/forecast"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return _result(provider, "invalid_request", detail="Coordinates are outside accepted bounds.")
    params = {"latitude": lat, "longitude": lon, "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m", "timezone": "UTC"}
    data, failure = _get_json(provider, url, params, transport, use_cache)
    if failure:
        return failure
    current = data.get("current")
    if not isinstance(current, dict):
        return _result(provider, "invalid_response", detail="Open-Meteo response has no current observation.", source_url=url)
    return _finish(provider, url, [{"latitude": data.get("latitude"), "longitude": data.get("longitude"), "current": current}], transport, use_cache, params=params)


def check_cisa(transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider, url = "cisa_kev", "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
    data, failure = _get_json(provider, url, transport=transport, use_cache=use_cache)
    if failure:
        return failure
    vulnerabilities = data.get("vulnerabilities")
    if not isinstance(vulnerabilities, list):
        return _result(provider, "invalid_response", detail="CISA KEV response has no vulnerability list.", source_url=url)
    records = [{"title": row.get("vulnerabilityName"), **{key: row.get(key) for key in ("cveID", "vendorProject", "product", "vulnerabilityName", "dateAdded", "dueDate", "knownRansomwareCampaignUse")}}
               for row in vulnerabilities[-100:] if isinstance(row, dict)]
    return _finish(provider, url, records, transport, use_cache, "CISA catalog entries are vulnerability advisories, not geolocated incidents.")


def check_gdelt(query: str = "Yemen", transport: httpx.BaseTransport | None = None,
                use_cache: bool = True) -> dict[str, Any]:
    provider, url = "gdelt", "https://api.gdeltproject.org/api/v2/doc/doc"
    query = query.strip()[:100]
    params = {"query": query or "Yemen", "mode": "artlist", "format": "json", "maxrecords": 25, "sort": "datedesc"}
    data, failure = _get_json(provider, url, params, transport, use_cache)
    if failure:
        return failure
    articles = data.get("articles")
    if not isinstance(articles, list):
        return _result(provider, "invalid_response", detail="GDELT response has no article list.", source_url=url)
    records = []
    future_items = 0
    for row in articles[:25]:
        if not isinstance(row, dict):
            continue
        published_at = row.get("seendate")
        if isinstance(published_at, str):
            try:
                source_time = datetime.strptime(published_at, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                if source_time > datetime.now(timezone.utc) + timedelta(minutes=5):
                    future_items += 1
                    continue
            except ValueError:
                published_at = None
        records.append({"title": row.get("title"), "url": row.get("url"), "domain": row.get("domain"),
                        "language": row.get("language"), "source_country": row.get("sourcecountry"),
                        "published_at": published_at, "coordinates": None})
    if future_items and not records:
        return _result(provider, "invalid_response", detail="GDELT returned only future-dated articles.", source_url=url)
    return _finish(provider, url, records, transport, use_cache,
                   "News context only; article text is not converted to coordinates or verified claims."
                   + (f" Omitted {future_items} future-dated article(s)." if future_items else ""), params=params)


def check_iss(transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> dict[str, Any]:
    provider, url = "iss", "https://api.wheretheiss.at/v1/satellites/25544"
    data, failure = _get_json(provider, url, transport=transport, use_cache=use_cache)
    if failure:
        return failure
    lat, lon = data.get("latitude"), data.get("longitude")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not math.isfinite(lat) or not math.isfinite(lon):
        return _result(provider, "invalid_response", detail="ISS provider response has no valid position.", source_url=url)
    record = {"norad_id": 25544, "name": data.get("name"), "latitude": float(lat), "longitude": float(lon),
              "altitude_km": data.get("altitude"), "velocity_kmh": data.get("velocity"), "observed_at": data.get("timestamp")}
    return _finish(provider, url, [record], transport, use_cache)


ADAPTERS = {
    "usgs": check_usgs,
    "nasa_eonet": check_eonet,
    "adsb_lol": check_adsb,
    "open_meteo": check_open_meteo,
    "cisa_kev": check_cisa,
    "gdelt": check_gdelt,
    "iss": check_iss,
}
