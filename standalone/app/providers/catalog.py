from __future__ import annotations

import threading
import math
from typing import Any
from datetime import datetime, timezone
import os

from app.providers.adapters import ADAPTERS, has_valid_geodata


PROVIDERS: list[dict[str, Any]] = [
    {"id": "usgs", "name": "USGS Earthquake Hazards", "domain": "seismic", "access": "public", "state": "not_connected"},
    {"id": "nasa_eonet", "name": "NASA EONET", "domain": "environment", "access": "public", "state": "not_connected"},
    {"id": "nasa_eonet_wildfires", "name": "NASA EONET · wildfires", "domain": "wildfires", "access": "public", "state": "not_connected"},
    {"id": "nasa_gibs", "name": "NASA GIBS", "domain": "satellite_imagery", "access": "public", "state": "not_connected"},
    {"id": "adsb_lol", "name": "ADSB.lol", "domain": "aviation", "access": "public", "state": "not_connected"},
    {"id": "opensky", "name": "OpenSky Network", "domain": "aviation", "access": "account_or_limited", "state": "not_configured"},
    {"id": "ais", "name": "AIS provider", "domain": "maritime", "access": "provider_dependent", "state": "not_configured"},
    {"id": "cisa_kev", "name": "CISA Known Exploited Vulnerabilities", "domain": "cyber", "access": "public", "state": "not_connected"},
    {"id": "open_meteo", "name": "Open-Meteo", "domain": "weather", "access": "public", "state": "not_connected"},
    {"id": "gdelt", "name": "GDELT", "domain": "news_context", "access": "public", "state": "not_connected"},
    {"id": "rss", "name": "RSS feeds", "domain": "news", "access": "source_dependent", "state": "not_connected"},
    {"id": "celestrak_tle", "name": "CelesTrak public TLE", "domain": "satellite_orbits", "access": "public", "state": "not_connected"},
    {"id": "copernicus", "name": "Copernicus Data Space", "domain": "satellite_imagery", "access": "account_or_quota", "state": "not_configured"},
]

# Only these catalog entries have a tested adapter-to-layer mapping today.
LAYER_PROVIDER_BINDINGS: dict[str, str] = {
    "usgs_earthquakes": "usgs",
    "civil_adsb": "adsb_lol",
    "wildfires_thermal": "nasa_eonet_wildfires",
}

# Freshness applies to the last successful provider check, not to the age of
# individual source records. A map layer is live only while its latest checked
# response is inside this window and the current process has validated points.
PROVIDER_FRESHNESS_SECONDS: dict[str, int] = {
    "usgs": 600,
    "nasa_eonet": 1800,
    "nasa_eonet_wildfires": 1800,
    "adsb_lol": 180,
    "open_meteo": 900,
    "cisa_kev": 21600,
    "gdelt": 900,
    "iss": 120,
    "celestrak_tle": 21600,
    "rss": 1800,
}

_STATUS_LOCK = threading.Lock()
_LAST_STATUS: dict[str, dict[str, Any]] = {}


def record_provider_result(result: dict[str, Any]) -> None:
    """Keep the latest explicit request result in process memory only."""
    provider_id = result.get("provider")
    if not isinstance(provider_id, str) or provider_id not in ADAPTERS:
        return
    state = str(result.get("state") or "error")
    response_valid = state in {"online", "connected_empty"}
    usable_records = int(result.get("valid_count", result.get("count", 0)) or 0) > 0
    live = state == "online" and usable_records and bool(result.get("is_live"))
    now = datetime.now(timezone.utc).isoformat()
    checked_at = result.get("last_checked_at") or now
    records = result.get("records") if isinstance(result.get("records"), list) else []
    geographic_count = sum(1 for record in records if has_valid_geodata(record))
    with _STATUS_LOCK:
        current = dict(_LAST_STATUS.get(provider_id, {}))
        current.update({
            "state": state,
            "is_live": bool(live),
            "record_count": int(result.get("count") or 0),
            "received_count": int(result.get("received_count", result.get("count", 0)) or 0),
            "valid_count": int(result.get("valid_count", result.get("count", 0)) or 0),
            "invalid_count": int(result.get("invalid_count") or 0),
            "duplicate_count": int(result.get("duplicate_count") or 0),
            "geographic_record_count": geographic_count,
            "latency_ms": result.get("latency_ms"),
            "last_checked_at": checked_at,
            "message": result.get("detail") or ("استجابة صالحة من المصدر." if response_valid else "تعذر التحقق من المصدر."),
        })
        if response_valid:
            current["last_success_at"] = result.get("fetched_at") or now
        else:
            current["last_failure_at"] = now
        _LAST_STATUS[provider_id] = current


def _has_valid_coordinates(record: Any) -> bool:
    if not isinstance(record, dict):
        return False
    point = record.get("point") if isinstance(record.get("point"), dict) else record
    latitude = point.get("latitude", point.get("lat"))
    longitude = point.get("longitude", point.get("lon"))
    return (
        isinstance(latitude, (int, float)) and not isinstance(latitude, bool)
        and isinstance(longitude, (int, float)) and not isinstance(longitude, bool)
        and math.isfinite(latitude) and math.isfinite(longitude)
        and -90 <= latitude <= 90 and -180 <= longitude <= 180
    )


def freshness_seconds(provider_id: str) -> int:
    return PROVIDER_FRESHNESS_SECONDS.get(provider_id, 300)


def checked_at_datetime(value: Any) -> datetime | None:
    try:
        checked_at = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if checked_at.tzinfo is None:
        checked_at = checked_at.replace(tzinfo=timezone.utc)
    return checked_at.astimezone(timezone.utc)


def result_is_fresh(provider_id: str, checked_at: Any, now: datetime | None = None) -> bool:
    parsed = checked_at_datetime(checked_at)
    if parsed is None:
        return False
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    age = (current - parsed).total_seconds()
    return -30 <= age <= freshness_seconds(provider_id)


def clear_provider_status() -> None:
    """Reset volatile status; useful for deterministic tests and process restarts."""
    with _STATUS_LOCK:
        _LAST_STATUS.clear()


def provider_snapshot() -> list[dict[str, Any]]:
    with _STATUS_LOCK:
        status_copy = {key: dict(value) for key, value in _LAST_STATUS.items()}
    rows = []
    for provider in PROVIDERS:
        provider_id = provider["id"]
        adapter_available = provider_id in ADAPTERS
        status = status_copy.get(provider_id)
        checked_at = status.get("last_checked_at") if status else None
        fresh = bool(status and result_is_fresh(provider_id, checked_at))
        rss_not_configured = provider_id == "rss" and not os.getenv("RSS_FEED_URLS", "").strip()
        rows.append({
            **provider,
            "adapter_available": adapter_available,
            "state": status["state"] if status else "not_configured" if rss_not_configured else provider["state"],
            "health": status["state"] if status else "not_configured" if rss_not_configured else provider["state"],
            "is_live": bool(status and status.get("is_live") and fresh),
            "last_success_at": status.get("last_success_at") if status else None,
            "last_failure_at": status.get("last_failure_at") if status else None,
            "record_count": status.get("record_count") if status else None,
            "received_count": status.get("received_count") if status else None,
            "valid_count": status.get("valid_count") if status else None,
            "invalid_count": status.get("invalid_count") if status else None,
            "duplicate_count": status.get("duplicate_count") if status else None,
            "geographic_record_count": status.get("geographic_record_count") if status else None,
            "latency_ms": status.get("latency_ms") if status else None,
            "last_checked_at": checked_at,
            "age_seconds": max(0, int((datetime.now(timezone.utc) - checked_at_datetime(checked_at)).total_seconds()))
            if checked_at_datetime(checked_at) else None,
            "freshness_seconds": freshness_seconds(provider_id),
            "connection_state": "stale" if status and not fresh else status["state"] if status else "not_checked",
            "message": status.get("message") if status else ("RSS_FEED_URLS غير مهيأ؛ لن يرسل الموصل أي طلب." if rss_not_configured else
                "الموصل متاح؛ لم يُطلب المصدر منذ بدء الخدمة."
                if adapter_available else "يتطلب إعدادًا أو موصلًا مستقلًا ولم يُختبر."
            ),
        })
    return rows
