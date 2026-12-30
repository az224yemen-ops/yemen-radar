from __future__ import annotations

from typing import Any

from app.providers.adapters import ADAPTERS


PROVIDERS: list[dict[str, Any]] = [
    {"id": "usgs", "name": "USGS Earthquake Hazards", "domain": "seismic", "access": "public", "state": "not_connected"},
    {"id": "nasa_eonet", "name": "NASA EONET", "domain": "environment", "access": "public", "state": "not_connected"},
    {"id": "nasa_gibs", "name": "NASA GIBS", "domain": "satellite_imagery", "access": "public", "state": "not_connected"},
    {"id": "adsb_lol", "name": "ADSB.lol", "domain": "aviation", "access": "public", "state": "not_connected"},
    {"id": "opensky", "name": "OpenSky Network", "domain": "aviation", "access": "account_or_limited", "state": "not_configured"},
    {"id": "ais", "name": "AIS provider", "domain": "maritime", "access": "provider_dependent", "state": "not_configured"},
    {"id": "cisa_kev", "name": "CISA Known Exploited Vulnerabilities", "domain": "cyber", "access": "public", "state": "not_connected"},
    {"id": "open_meteo", "name": "Open-Meteo", "domain": "weather", "access": "public", "state": "not_connected"},
    {"id": "gdelt", "name": "GDELT", "domain": "news_context", "access": "public", "state": "not_connected"},
    {"id": "rss", "name": "RSS feeds", "domain": "news", "access": "source_dependent", "state": "not_connected"},
    {"id": "copernicus", "name": "Copernicus Data Space", "domain": "satellite_imagery", "access": "account_or_quota", "state": "not_configured"},
]


def provider_snapshot() -> list[dict[str, Any]]:
    return [
        {**provider, "adapter_available": provider["id"] in ADAPTERS,
         "is_live": False, "last_success_at": None, "record_count": None,
         "message": ("الموصل البرمجي متاح؛ لم يُطلب المصدر بعد." if provider["id"] in ADAPTERS
                     else "يتطلب إعدادًا أو موصلًا مستقلًا ولم يُختبر.")}
        for provider in PROVIDERS
    ]
