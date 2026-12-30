from __future__ import annotations

import ipaddress
import json
import math
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx


_TIMEOUT = httpx.Timeout(10.0, connect=4.0)
_CACHE_SECONDS = 45
_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_HEADERS = {"User-Agent": "YOSIN-Ar-Independent-Platform/0.1 (public-data client)"}


def _cache_key(provider: str, url: str, params: dict[str, Any] | None = None) -> tuple[str, str]:
    return provider, repr((url, sorted((params or {}).items())))


def clear_provider_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _result(provider: str, state: str, records: list[dict[str, Any]] | None = None,
            detail: str | None = None, source_url: str | None = None, *,
            received_count: int | None = None, invalid_count: int = 0,
            duplicate_count: int = 0, latency_ms: int | None = None) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    rows = records or []
    geographic_count = sum(1 for row in rows if has_valid_geodata(row))
    return {"provider": provider, "state": state, "is_live": state == "online" and bool(rows),
            "fetched_at": fetched_at if state == "online" and rows else None,
            "count": len(rows), "valid_count": len(rows),
            "received_count": len(rows) if received_count is None else max(0, int(received_count)),
            "invalid_count": max(0, int(invalid_count)), "duplicate_count": max(0, int(duplicate_count)),
            "geographic_count": geographic_count,
            "latency_ms": latency_ms, "records": rows, "detail": detail,
            "source_url": source_url, "cached": False}


def _valid_position(value: Any) -> bool:
    return (
        isinstance(value, list) and len(value) >= 2
        and isinstance(value[0], (int, float)) and not isinstance(value[0], bool)
        and isinstance(value[1], (int, float)) and not isinstance(value[1], bool)
        and math.isfinite(value[0]) and math.isfinite(value[1])
        and -180 <= value[0] <= 180 and -90 <= value[1] <= 90
    )


def _valid_geojson_geometry(geometry: Any) -> bool:
    if not isinstance(geometry, dict) or not isinstance(geometry.get("coordinates"), list):
        return False
    kind, coords = geometry.get("type"), geometry["coordinates"]
    if kind == "Point":
        return _valid_position(coords)
    if kind == "MultiPoint":
        return bool(coords) and all(_valid_position(point) for point in coords)
    if kind == "LineString":
        return len(coords) >= 2 and all(_valid_position(point) for point in coords)
    if kind == "MultiLineString":
        return bool(coords) and all(isinstance(line, list) and len(line) >= 2 and all(_valid_position(point) for point in line) for line in coords)
    if kind == "Polygon":
        return bool(coords) and all(
            isinstance(ring, list) and len(ring) >= 4 and all(_valid_position(point) for point in ring)
            and ring[0][:2] == ring[-1][:2] for ring in coords
        )
    if kind == "MultiPolygon":
        return bool(coords) and all(
            isinstance(polygon, list) and bool(polygon) and all(
                isinstance(ring, list) and len(ring) >= 4 and all(_valid_position(point) for point in ring)
                and ring[0][:2] == ring[-1][:2] for ring in polygon
            ) for polygon in coords
        )
    return False


def has_valid_geodata(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    point = record.get("point")
    if isinstance(point, dict):
        return _valid_position([point.get("longitude", point.get("lon")), point.get("latitude", point.get("lat"))])
    return _valid_geojson_geometry(record.get("geometry"))


def _get_json(provider: str, url: str, params: dict[str, Any] | None = None,
              transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    cache_key = _cache_key(provider, url, params)
    if use_cache and transport is None:
        with _CACHE_LOCK:
            item = _CACHE.get(cache_key)
            if item and item[0] > time.monotonic():
                cached = dict(item[1])
                cached["cached"] = True
                return None, cached
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=False, trust_env=False,
                          headers=_HEADERS, transport=transport) as client:
            response = client.get(url, params=params)
        if response.status_code == 429:
            return None, _result(provider, "limited", detail="The provider rate limit was reached.", source_url=url,
                                 latency_ms=round((time.perf_counter() - started) * 1000))
        if not response.is_success:
            return None, _result(provider, "error", detail=f"Provider returned HTTP {response.status_code}.", source_url=url,
                                 latency_ms=round((time.perf_counter() - started) * 1000))
        try:
            data = response.json()
        except ValueError:
            return None, _result(provider, "invalid_response", detail="Provider response was not valid JSON.", source_url=url,
                                 latency_ms=round((time.perf_counter() - started) * 1000))
        if not isinstance(data, dict):
            return None, _result(provider, "invalid_response", detail="Provider response had an unexpected JSON shape.", source_url=url,
                                 latency_ms=round((time.perf_counter() - started) * 1000))
        data["_yosin_latency_ms"] = round((time.perf_counter() - started) * 1000)
        return data, None
    except httpx.TimeoutException:
        return None, _result(provider, "timeout", detail="Provider request timed out.", source_url=url,
                             latency_ms=round((time.perf_counter() - started) * 1000))
    except httpx.HTTPError:
        return None, _result(provider, "unavailable", detail="Provider connection failed.", source_url=url,
                             latency_ms=round((time.perf_counter() - started) * 1000))


def _finish(provider: str, url: str, records: list[dict[str, Any]], transport: httpx.BaseTransport | None,
            use_cache: bool, detail: str | None = None, params: dict[str, Any] | None = None,
            received_count: int | None = None, invalid_count: int = 0,
            duplicate_count: int = 0, latency_ms: int | None = None) -> dict[str, Any]:
    received = len(records) if received_count is None else received_count
    state = "online" if records else "connected_empty" if received == 0 else "invalid_response"
    result = _result(provider, state, records, detail, url, received_count=received,
                     invalid_count=invalid_count, duplicate_count=duplicate_count, latency_ms=latency_ms)
    if use_cache and transport is None:
        key = _cache_key(provider, url, params)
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
        return _result(provider, "invalid_response", detail="USGS response has no feature list.", source_url=url,
                       latency_ms=data.get("_yosin_latency_ms"))
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    generated = metadata.get("generated")
    if isinstance(generated, (int, float)) and generated > now_ms + 5 * 60 * 1000:
        return _result(provider, "invalid_response", detail="USGS feed generation time is in the future.", source_url=url,
                       received_count=len(features), latency_ms=data.get("_yosin_latency_ms"))
    records = []
    seen_ids: set[str] = set()
    invalid_count = 0
    duplicate_count = 0
    for item in features[:100]:
        if not isinstance(item, dict):
            invalid_count += 1
            continue
        props = item.get("properties")
        geometry = item.get("geometry")
        identifier = item.get("id")
        if not isinstance(props, dict) or not isinstance(geometry, dict) or not isinstance(identifier, str) or not identifier.strip():
            invalid_count += 1
            continue
        event_time = props.get("time")
        if (not isinstance(event_time, (int, float)) or isinstance(event_time, bool) or not math.isfinite(event_time)
                or event_time <= 0 or event_time > now_ms + 5 * 60 * 1000):
            invalid_count += 1
            continue
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        title, source_url = props.get("title"), props.get("url")
        magnitude = props.get("mag")
        if (geometry.get("type") != "Point" or not _valid_position(coords)
                or not isinstance(title, str) or not title.strip()
                or not isinstance(source_url, str) or urlparse(source_url).scheme != "https"
                or (magnitude is not None and (not isinstance(magnitude, (int, float)) or isinstance(magnitude, bool) or not math.isfinite(magnitude)))):
            invalid_count += 1
            continue
        if identifier in seen_ids:
            duplicate_count += 1
            continue
        seen_ids.add(identifier)
        records.append({"id": identifier, "title": title.strip(), "magnitude": magnitude,
                        "place": props.get("place"), "time": int(event_time), "url": source_url,
                        "point": {"longitude": float(coords[0]), "latitude": float(coords[1])},
                        "depth_km": float(coords[2]) if len(coords) >= 3 and isinstance(coords[2], (int, float)) and math.isfinite(coords[2]) else None})
    skipped = invalid_count + duplicate_count
    detail = f"Skipped {invalid_count} invalid and {duplicate_count} duplicate feature(s)." if skipped else None
    return _finish(provider, url, records, transport, use_cache, detail=detail, received_count=len(features),
                   invalid_count=invalid_count, duplicate_count=duplicate_count,
                   latency_ms=data.get("_yosin_latency_ms"))


def check_eonet(transport: httpx.BaseTransport | None = None, use_cache: bool = True,
                wildfires_only: bool = False) -> dict[str, Any]:
    provider = "nasa_eonet_wildfires" if wildfires_only else "nasa_eonet"
    url = "https://eonet.gsfc.nasa.gov/api/v3/events"
    params = {"status": "open", "limit": 100}
    if wildfires_only:
        params["category"] = "wildfires"
    data, failure = _get_json(provider, url, params, transport, use_cache)
    if failure:
        return failure
    events = data.get("events")
    if not isinstance(events, list):
        return _result(provider, "invalid_response", detail="NASA EONET response has no event list.", source_url=url,
                       latency_ms=data.get("_yosin_latency_ms"))
    records = []
    seen_ids: set[str] = set()
    invalid_count = 0
    duplicate_count = 0
    for item in events:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip() or not isinstance(item.get("title"), str) or not item["title"].strip():
            invalid_count += 1
            continue
        categories = item.get("categories") if isinstance(item.get("categories"), list) else []
        category_ids = {category.get("id") for category in categories if isinstance(category, dict)}
        if wildfires_only and "wildfires" not in category_ids:
            invalid_count += 1
            continue
        if item["id"] in seen_ids:
            duplicate_count += 1
            continue
        geoms = item.get("geometry") if isinstance(item.get("geometry"), list) else []
        valid_geometries = []
        for geometry in geoms:
            if not isinstance(geometry, dict) or not _valid_geojson_geometry(geometry):
                continue
            raw_date = geometry.get("date")
            try:
                geometry_date = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
                if geometry_date.tzinfo is None:
                    geometry_date = geometry_date.replace(tzinfo=timezone.utc)
                geometry_date = geometry_date.astimezone(timezone.utc)
            except (TypeError, ValueError):
                continue
            if geometry_date <= datetime.now(timezone.utc) + timedelta(minutes=5):
                valid_geometries.append((geometry_date, geometry))
        last_geometry = max(valid_geometries, key=lambda row: row[0])[1] if valid_geometries else None
        if (geoms and last_geometry is None) or (wildfires_only and last_geometry is None):
            invalid_count += 1
            continue
        seen_ids.add(item["id"])
        source_link = item.get("link") if isinstance(item.get("link"), str) else None
        sources = [source.get("url") for source in item.get("sources", []) if isinstance(source, dict) and isinstance(source.get("url"), str)] if isinstance(item.get("sources"), list) else []
        record = {"id": item["id"], "title": item["title"].strip(), "categories": categories,
                  "updated": last_geometry.get("date") if last_geometry else None,
                  "source_url": source_link, "source_urls": sources,
                  "geometry": {"type": last_geometry["type"], "coordinates": last_geometry["coordinates"]} if last_geometry else None}
        if last_geometry and last_geometry.get("type") == "Point":
            coords = last_geometry["coordinates"]
            record["point"] = {"longitude": float(coords[0]), "latitude": float(coords[1])}
        records.append(record)
    invalid_or_duplicate = invalid_count + duplicate_count
    detail = f"Skipped {invalid_count} invalid and {duplicate_count} duplicate event(s)." if invalid_or_duplicate else None
    return _finish(provider, url, records, transport, use_cache, detail=detail, params=params,
                   received_count=len(events), invalid_count=invalid_count, duplicate_count=duplicate_count,
                   latency_ms=data.get("_yosin_latency_ms"))


def check_eonet_wildfires(transport: httpx.BaseTransport | None = None,
                          use_cache: bool = True) -> dict[str, Any]:
    """Fetch open NASA EONET wildfire events for the corresponding map layer."""
    return check_eonet(transport=transport, use_cache=use_cache, wildfires_only=True)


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
        return _result(provider, "invalid_response", detail="ADSB.lol response has no aircraft list.", source_url=url,
                       latency_ms=data.get("_yosin_latency_ms"))
    now = datetime.now(timezone.utc)
    by_icao: dict[str, dict[str, Any]] = {}
    invalid_count = 0
    stale_count = 0
    duplicate_count = 0
    for item in aircraft[:500]:
        if not isinstance(item, dict):
            invalid_count += 1
            continue
        latitude, longitude = item.get("lat"), item.get("lon")
        icao = item.get("hex")
        seen = item.get("seen_pos")
        if (not isinstance(icao, str) or not re.fullmatch(r"[0-9a-fA-F]{6}", icao)
                or not isinstance(latitude, (int, float)) or isinstance(latitude, bool)
                or not isinstance(longitude, (int, float)) or isinstance(longitude, bool)
                or not math.isfinite(latitude) or not math.isfinite(longitude)
                or not -90 <= latitude <= 90 or not -180 <= longitude <= 180
                or not isinstance(seen, (int, float)) or isinstance(seen, bool) or not math.isfinite(seen) or seen < 0):
            invalid_count += 1
            continue
        if seen > 120:
            stale_count += 1
            continue
        observed = (now - timedelta(seconds=float(seen))).isoformat()
        flight = item.get("flight")
        record = {"id": icao.lower(), "icao24": icao.lower(), "callsign": flight.strip() if isinstance(flight, str) else "",
                  "registration": item.get("r"), "type": item.get("t"), "barometric_altitude": item.get("alt_baro"),
                  "ground_speed": item.get("gs"), "track": item.get("track"), "last_position_seconds": float(seen),
                  "observed_at": observed, "observed_at_is_approximate": True,
                  "point": {"latitude": float(latitude), "longitude": float(longitude)}, "classification": "unknown"}
        previous = by_icao.get(icao.lower())
        if previous is not None:
            duplicate_count += 1
        if previous is None or float(seen) < previous["last_position_seconds"]:
            by_icao[icao.lower()] = record
    records = list(by_icao.values())
    if aircraft and not records and stale_count and not invalid_count:
        return _result(provider, "stale", detail=f"All {stale_count} aircraft positions are older than 120 seconds.",
                       source_url=url, received_count=len(aircraft), invalid_count=invalid_count,
                       duplicate_count=duplicate_count, latency_ms=data.get("_yosin_latency_ms"))
    parts = ["Aircraft category is not inferred; military status is unknown unless separately sourced."]
    if invalid_count or stale_count or duplicate_count:
        parts.append(f"Skipped {invalid_count} invalid, {stale_count} stale, and {duplicate_count} duplicate aircraft record(s).")
    return _finish(provider, url, records, transport, use_cache, detail=" ".join(parts),
                   received_count=len(aircraft), invalid_count=invalid_count + stale_count,
                   duplicate_count=duplicate_count, latency_ms=data.get("_yosin_latency_ms"))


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


def check_celestrak_tle(transport: httpx.BaseTransport | None = None,
                        use_cache: bool = True) -> dict[str, Any]:
    """Fetch public TLE elements without inferring positions from orbital elements."""
    provider, url = "celestrak_tle", "https://celestrak.org/NORAD/elements/gp.php"
    params = {"GROUP": "stations", "FORMAT": "tle"}
    key = _cache_key(provider, url, params)
    if use_cache and transport is None:
        with _CACHE_LOCK:
            item = _CACHE.get(key)
            if item and item[0] > time.monotonic():
                cached = dict(item[1])
                cached["cached"] = True
                return cached
    try:
        with httpx.Client(timeout=_TIMEOUT, follow_redirects=False, trust_env=False,
                          headers={**_HEADERS, "Accept": "text/plain"}, transport=transport) as client:
            response = client.get(url, params=params)
        if response.status_code == 429:
            return _result(provider, "limited", detail="The provider rate limit was reached.", source_url=url)
        if not response.is_success:
            return _result(provider, "error", detail=f"Provider returned HTTP {response.status_code}.", source_url=url)
        if len(response.content) > 250_000:
            return _result(provider, "invalid_response", detail="TLE response exceeded the size limit.", source_url=url)
        lines = [line.strip() for line in response.text.splitlines() if line.strip()]
        if not lines or len(lines) % 3:
            return _result(provider, "invalid_response", detail="TLE response did not contain complete records.", source_url=url)
        records: list[dict[str, Any]] = []
        for offset in range(0, len(lines), 3):
            name, line1, line2 = lines[offset:offset + 3]
            if not line1.startswith("1 ") or not line2.startswith("2 ") or len(line1) < 69 or len(line2) < 69:
                return _result(provider, "invalid_response", detail="TLE response contained a malformed record.", source_url=url)
            norad1, norad2 = line1[2:7].strip(), line2[2:7].strip()
            if not norad1.isdigit() or norad1 != norad2:
                return _result(provider, "invalid_response", detail="TLE catalog identifiers did not match.", source_url=url)
            for line in (line1, line2):
                if line[68].isdigit():
                    checksum = sum(int(char) for char in line[:68] if char.isdigit()) + line[:68].count("-")
                    if checksum % 10 != int(line[68]):
                        return _result(provider, "invalid_response", detail="TLE checksum validation failed.", source_url=url)
            records.append({"norad_id": int(norad1), "name": name[:120], "tle_line1": line1,
                            "tle_line2": line2, "coordinates": None})
            if len(records) >= 150:
                break
        return _finish(provider, url, records, transport, use_cache,
                       "Public TLE elements only; no satellite position is inferred without propagation.",
                       params=params)
    except httpx.TimeoutException:
        return _result(provider, "timeout", detail="Provider request timed out.", source_url=url)
    except httpx.HTTPError:
        return _result(provider, "unavailable", detail="Provider connection failed.", source_url=url)


def _rss_feed_urls() -> tuple[list[str] | None, str | None]:
    raw = os.getenv("RSS_FEED_URLS", "").strip()
    if not raw:
        return None, "RSS_FEED_URLS is not configured."
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return [], "RSS_FEED_URLS must be a JSON array of HTTPS URLs."
    if not isinstance(value, list) or not value or len(value) > 5 or any(not isinstance(item, str) for item in value):
        return [], "RSS_FEED_URLS must contain between 1 and 5 HTTPS URLs."
    return value, None


def _safe_feed_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        port = parsed.port
    except (TypeError, ValueError):
        return False
    if parsed.scheme != "https" or not hostname or parsed.username or parsed.password:
        return False
    if port not in (None, 443):
        return False
    host = hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return address.is_global


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _rss_items(root: ET.Element) -> list[ET.Element] | None:
    root_name = _xml_local_name(root.tag)
    if root_name == "rss":
        channel = next((child for child in root if _xml_local_name(child.tag) == "channel"), None)
        return [child for child in channel if _xml_local_name(child.tag) == "item"] if channel is not None else None
    if root_name == "feed":
        return [child for child in root if _xml_local_name(child.tag) == "entry"]
    return None


def _rss_text(item: ET.Element, name: str) -> str | None:
    child = next((entry for entry in item if _xml_local_name(entry.tag) == name), None)
    if child is None:
        return None
    if name == "link" and child.attrib.get("href"):
        return child.attrib["href"].strip()
    return (child.text or "").strip() or None


def check_rss(transport: httpx.BaseTransport | None = None, use_cache: bool = True,
              feed_urls: list[str] | None = None) -> dict[str, Any]:
    """Read a bounded, explicitly configured list of public RSS/Atom feeds."""
    provider = "rss"
    if feed_urls is None:
        feed_urls, config_error = _rss_feed_urls()
        if feed_urls is None:
            return _result(provider, "not_configured", detail=config_error)
        if config_error:
            return _result(provider, "invalid_request", detail=config_error)
    if not isinstance(feed_urls, list) or not 1 <= len(feed_urls) <= 5 or any(
        not isinstance(url, str) or not _safe_feed_url(url) for url in feed_urls
    ):
        return _result(provider, "invalid_request", detail="RSS feeds must be a bounded list of public HTTPS URLs.")
    params = {"feeds": tuple(feed_urls)}
    source_url = feed_urls[0]
    key = _cache_key(provider, source_url, params)
    if use_cache and transport is None:
        with _CACHE_LOCK:
            item = _CACHE.get(key)
            if item and item[0] > time.monotonic():
                cached = dict(item[1])
                cached["cached"] = True
                return cached
    records: list[dict[str, Any]] = []
    failures: list[str] = []
    try:
        with httpx.Client(timeout=httpx.Timeout(4.0, connect=2.0), follow_redirects=False, trust_env=False,
                          headers={**_HEADERS, "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml"},
                          transport=transport) as client:
            for feed_url in feed_urls:
                response = client.get(feed_url)
                if response.status_code == 429:
                    if not records:
                        return _result(provider, "limited", detail="An RSS provider rate limit was reached.", source_url=feed_url)
                    failures.append("rate_limited")
                    continue
                if not response.is_success:
                    failures.append(f"http_{response.status_code}")
                    continue
                if len(response.content) > 1_000_000:
                    failures.append("response_too_large")
                    continue
                try:
                    root = ET.fromstring(response.content)
                except ET.ParseError:
                    failures.append("invalid_xml")
                    continue
                items = _rss_items(root)
                if items is None:
                    failures.append("invalid_feed_shape")
                    continue
                hostname = urlparse(feed_url).hostname or "RSS"
                for entry in items[:50]:
                    title = _rss_text(entry, "title")
                    link = _rss_text(entry, "link")
                    if not title or not link or not _safe_feed_url(link):
                        continue
                    raw_date = _rss_text(entry, "pubdate") or _rss_text(entry, "published") or _rss_text(entry, "updated")
                    published_at = None
                    if raw_date:
                        try:
                            parsed_date = parsedate_to_datetime(raw_date)
                            published_at = parsed_date.astimezone(timezone.utc).isoformat() if parsed_date.tzinfo else parsed_date.replace(tzinfo=timezone.utc).isoformat()
                        except (TypeError, ValueError, OverflowError):
                            try:
                                parsed_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                                published_at = parsed_date.astimezone(timezone.utc).isoformat() if parsed_date.tzinfo else parsed_date.replace(tzinfo=timezone.utc).isoformat()
                            except ValueError:
                                published_at = None
                    summary = _rss_text(entry, "description") or _rss_text(entry, "summary") or ""
                    records.append({"title": title[:700], "url": link, "domain": hostname[:240],
                                    "published_at": published_at, "summary": summary[:12000],
                                    "coordinates": None})
                    if len(records) >= 100:
                        break
                if len(records) >= 100:
                    break
    except httpx.TimeoutException:
        if not records:
            return _result(provider, "timeout", detail="RSS request timed out.", source_url=source_url)
        failures.append("timeout")
    except httpx.HTTPError:
        if not records:
            return _result(provider, "unavailable", detail="RSS connection failed.", source_url=source_url)
        failures.append("unavailable")

    # Drop duplicate links across configured feeds without inventing content.
    unique_records = list({row["url"]: row for row in reversed(records)}.values())[::-1]
    if failures and not unique_records:
        state = "invalid_response" if any(value.startswith(("invalid_", "response_too_large")) for value in failures) else "error"
        return _result(provider, state, detail="No configured RSS feed returned a valid feed document.", source_url=source_url)
    result = _finish(provider, source_url, unique_records, transport, use_cache,
                     "Partial feed failures: " + ", ".join(failures) if failures else None, params=params)
    return result


ADAPTERS = {
    "usgs": check_usgs,
    "nasa_eonet": check_eonet,
    "nasa_eonet_wildfires": check_eonet_wildfires,
    "adsb_lol": check_adsb,
    "open_meteo": check_open_meteo,
    "cisa_kev": check_cisa,
    "gdelt": check_gdelt,
    "iss": check_iss,
    "celestrak_tle": check_celestrak_tle,
    "rss": check_rss,
}
