from __future__ import annotations

import threading
from typing import Any
from datetime import datetime, timezone
import os

from app.providers.adapters import ADAPTERS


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

_STATUS_LOCK = threading.Lock()
_LAST_STATUS: dict[str, dict[str, Any]] = {}


def record_provider_result(result: dict[str, Any]) -> None:
    """Keep the latest explicit request result in process memory only."""
    provider_id = result.get("provider")
    if not isinstance(provider_id, str) or provider_id not in ADAPTERS:
        return
    state = str(result.get("state") or "error")
    success = state in {"online", "connected_empty"}
    now = datetime.now(timezone.utc).isoformat()
    with _STATUS_LOCK:
        current = dict(_LAST_STATUS.get(provider_id, {}))
        current.update({
            "state": state,
            "is_live": success,
            "record_count": int(result.get("count") or 0),
            "message": result.get("detail") or ("اتصال ناجح." if success else "تعذر التحقق من المصدر."),
        })
        if success:
            current["last_success_at"] = result.get("fetched_at") or now
        else:
            current["last_failure_at"] = now
        _LAST_STATUS[provider_id] = current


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
        rss_not_configured = provider_id == "rss" and not os.getenv("RSS_FEED_URLS", "").strip()
        rows.append({
            **provider,
            "adapter_available": adapter_available,
            "state": status["state"] if status else "not_configured" if rss_not_configured else provider["state"],
            "is_live": bool(status and status.get("is_live")),
            "last_success_at": status.get("last_success_at") if status else None,
            "last_failure_at": status.get("last_failure_at") if status else None,
            "record_count": status.get("record_count") if status else None,
            "message": status.get("message") if status else ("RSS_FEED_URLS غير مهيأ؛ لن يرسل الموصل أي طلب." if rss_not_configured else
                "الموصل متاح؛ لم يُطلب المصدر منذ بدء الخدمة."
                if adapter_available else "يتطلب إعدادًا أو موصلًا مستقلًا ولم يُختبر."
            ),
        })
    return rows
