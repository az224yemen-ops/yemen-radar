from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.providers.adapters import (
    check_adsb,
    check_celestrak_tle,
    check_eonet,
    check_eonet_wildfires,
    check_gdelt,
    check_open_meteo,
    check_rss,
    check_usgs,
)
from app.api.v1 import provider_snapshot_live
import app.api.v1 as api_v1
from app.providers.catalog import clear_provider_status, provider_snapshot, record_provider_result
from app.models import Base


def response(payload, status=200):
    return httpx.Response(status, json=payload)


def usgs_feature(identifier="usgs-1", coordinates=None, event_time=None):
    return {
        "id": identifier,
        "properties": {"title": "M 4.2 event", "mag": 4.2,
                       "time": event_time or int(datetime.now(timezone.utc).timestamp() * 1000),
                       "url": f"https://earthquake.usgs.gov/earthquakes/eventpage/{identifier}",
                       "place": "Source-provided place"},
        "geometry": {"type": "Point", "coordinates": coordinates or [44.2, 13.1, 10]},
    }


def test_usgs_normalizes_actual_geojson_coordinates_without_fabrication():
    transport = httpx.MockTransport(lambda request: response({"features": [usgs_feature()]}))
    result = check_usgs(transport=transport, use_cache=False)
    assert result["state"] == "online"
    assert result["records"][0]["point"] == {"longitude": 44.2, "latitude": 13.1}
    assert result["records"][0]["url"].endswith("usgs-1")
    assert result["records"][0]["time"] > 0
    assert (result["received_count"], result["valid_count"], result["geographic_count"]) == (1, 1, 1)


def test_usgs_empty_valid_feed_is_connected_empty():
    result = check_usgs(transport=httpx.MockTransport(lambda request: response({"features": []})), use_cache=False)
    assert result["state"] == "connected_empty"
    assert result["records"] == []
    assert result["is_live"] is False
    assert result["fetched_at"] is None


def test_unexpected_provider_shape_is_not_reported_as_empty_success():
    result = check_usgs(transport=httpx.MockTransport(lambda request: response({"items": []})), use_cache=False)
    assert result["state"] == "invalid_response"
    assert result["is_live"] is False


@pytest.mark.parametrize("adapter,payload,argument", [
    (check_eonet_wildfires, {"events": []}, ()),
    (check_adsb, {"ac": []}, (15.5, 47.5, 150)),
])
def test_priority_provider_valid_empty_response_is_distinct_from_bad_shape(adapter, payload, argument):
    result = adapter(*argument, transport=httpx.MockTransport(lambda request: response(payload)), use_cache=False)
    assert result["state"] == "connected_empty"
    assert result["received_count"] == 0
    assert result["valid_count"] == 0
    assert result["is_live"] is False
    assert result["fetched_at"] is None


@pytest.mark.parametrize("adapter,payload,argument", [
    (check_eonet_wildfires, {"items": []}, ()),
    (check_adsb, {"aircraft": []}, (15.5, 47.5, 150)),
])
def test_priority_provider_missing_record_collection_is_invalid(adapter, payload, argument):
    result = adapter(*argument, transport=httpx.MockTransport(lambda request: response(payload)), use_cache=False)
    assert result["state"] == "invalid_response"
    assert result["is_live"] is False
    assert result["records"] == []


def test_usgs_future_feed_generation_is_rejected():
    result = check_usgs(transport=httpx.MockTransport(lambda request: response({
        "metadata": {"generated": 4_102_444_800_000}, "features": []
    })), use_cache=False)
    assert result["state"] == "invalid_response"
    assert "future" in result["detail"]


def test_provider_http_and_network_failures_are_distinguished():
    status_result = check_usgs(transport=httpx.MockTransport(lambda request: response({}, 503)), use_cache=False)
    assert status_result["state"] == "error"
    def disconnect(request):
        raise httpx.ConnectError("local mock connection failure", request=request)
    network_result = check_usgs(transport=httpx.MockTransport(disconnect), use_cache=False)
    assert network_result["state"] == "unavailable"


@pytest.mark.parametrize("adapter", [check_usgs, check_eonet_wildfires, check_adsb])
def test_priority_adapters_report_http_json_and_timeout_failures(adapter):
    if adapter is check_adsb:
        args = (15.5, 47.5, 150)
    else:
        args = ()
    http_failure = adapter(*args, transport=httpx.MockTransport(lambda request: httpx.Response(503)), use_cache=False)
    assert http_failure["state"] == "error"
    assert http_failure["latency_ms"] is not None
    invalid_json = adapter(*args, transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"not-json")), use_cache=False)
    assert invalid_json["state"] == "invalid_response"
    assert invalid_json["records"] == []
    def timeout(request):
        raise httpx.ReadTimeout("mock timeout", request=request)
    timed_out = adapter(*args, transport=httpx.MockTransport(timeout), use_cache=False)
    assert timed_out["state"] == "timeout"
    assert timed_out["records"] == []


def test_open_meteo_timeout_is_reported_without_records():
    def timeout(request):
        raise httpx.ReadTimeout("mock timeout", request=request)
    result = check_open_meteo(transport=httpx.MockTransport(timeout), use_cache=False)
    assert result["state"] == "timeout"
    assert result["records"] == []


def test_eonet_and_adsb_only_use_coordinates_returned_by_provider():
    eonet = check_eonet(transport=httpx.MockTransport(lambda request: response({"events": [
        {"id": "e1", "title": "Storm", "geometry": [{"date": datetime.now(timezone.utc).isoformat(),
          "type": "Point", "coordinates": [48.1, 15.2]}]}
    ]})), use_cache=False)
    adsb = check_adsb(transport=httpx.MockTransport(lambda request: response({"ac": [
        {"hex": "abc123", "flight": "YOS1", "lat": 14.5, "lon": 45.7, "seen_pos": 3}
    ]})), use_cache=False)
    assert eonet["records"][0]["point"] == {"longitude": 48.1, "latitude": 15.2}
    assert adsb["records"][0]["point"] == {"latitude": 14.5, "longitude": 45.7}
    assert adsb["records"][0]["classification"] == "unknown"


def test_eonet_wildfire_adapter_requests_category_and_returns_provider_point():
    seen = []
    def respond(request):
        seen.append(request)
        return response({"events": [{"id": "fire-1", "title": "Reported wildfire",
            "categories": [{"id": "wildfires", "title": "Wildfires"}], "link": "https://eonet.gsfc.nasa.gov/api/v3/events/fire-1",
            "geometry": [{"date": datetime.now(timezone.utc).isoformat(), "type": "Point", "coordinates": [45.2, 14.1]}]}]})
    result = check_eonet_wildfires(transport=httpx.MockTransport(respond), use_cache=False)
    assert seen[0].url.params.get("category") == "wildfires"
    assert result["provider"] == "nasa_eonet_wildfires"
    assert result["records"][0]["point"] == {"longitude": 45.2, "latitude": 14.1}


def test_usgs_rejects_invalid_coordinates_and_deduplicates_ids():
    duplicate = usgs_feature()
    payload = {"features": [usgs_feature(coordinates=[181, 13]), usgs_feature(coordinates=[44, 91]), duplicate, duplicate]}
    result = check_usgs(transport=httpx.MockTransport(lambda request: response(payload)), use_cache=False)
    assert result["state"] == "online"
    assert result["received_count"] == 4
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 2
    assert result["duplicate_count"] == 1
    assert result["geographic_count"] == 1


def test_eonet_preserves_polygon_geometry_and_does_not_invent_a_centroid():
    geometry = {"date": datetime.now(timezone.utc).isoformat(), "type": "Polygon",
                "coordinates": [[[45, 14], [46, 14], [46, 15], [45, 14]]]}
    result = check_eonet_wildfires(transport=httpx.MockTransport(lambda request: response({"events": [{
        "id": "fire-poly", "title": "Source polygon", "categories": [{"id": "wildfires"}],
        "link": "https://eonet.gsfc.nasa.gov/event/fire-poly", "geometry": [geometry],
    }]})), use_cache=False)
    assert result["state"] == "online"
    assert result["records"][0]["geometry"] == {"type": "Polygon", "coordinates": geometry["coordinates"]}
    assert "point" not in result["records"][0]
    assert result["geographic_count"] == 1


def test_eonet_wildfire_filters_non_wildfire_and_invalid_or_duplicate_geometries():
    now = datetime.now(timezone.utc).isoformat()
    valid = {"id": "fire-1", "title": "Wildfire", "categories": [{"id": "wildfires"}],
             "geometry": [{"date": now, "type": "Point", "coordinates": [45, 14]}]}
    result = check_eonet_wildfires(transport=httpx.MockTransport(lambda request: response({"events": [
        {"id": "not-fire", "title": "Not a fire", "categories": [{"id": "storms"}], "geometry": []},
        valid, valid,
        {"id": "bad-geometry", "title": "Bad geometry", "categories": [{"id": "wildfires"}],
         "geometry": [{"date": now, "type": "Point", "coordinates": [181, 14]}]},
    ]})), use_cache=False)
    assert result["received_count"] == 4
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 2
    assert result["duplicate_count"] == 1


def test_adsb_filters_invalid_coordinates_stale_positions_and_keeps_freshest_duplicate():
    result = check_adsb(transport=httpx.MockTransport(lambda request: response({"ac": [
        {"hex": "abc123", "lat": 14.5, "lon": 45.7, "seen_pos": 40},
        {"hex": "abc123", "lat": 14.6, "lon": 45.8, "seen_pos": 2},
        {"hex": "def456", "lat": 95, "lon": 44, "seen_pos": 1},
        {"hex": "badhex", "lat": 14, "lon": 44, "seen_pos": 1},
        {"hex": "123abc", "lat": 14, "lon": 44, "seen_pos": 180},
    ]})), use_cache=False)
    assert result["received_count"] == 5
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 3
    assert result["duplicate_count"] == 1
    assert result["records"][0]["point"] == {"latitude": 14.6, "longitude": 45.8}
    assert result["records"][0]["classification"] == "unknown"
    assert result["records"][0]["observed_at_is_approximate"] is True


def test_adsb_all_stale_positions_are_not_live():
    result = check_adsb(transport=httpx.MockTransport(lambda request: response({"ac": [
        {"hex": "abc123", "lat": 14, "lon": 44, "seen_pos": 200},
    ]})), use_cache=False)
    assert result["state"] == "stale"
    assert result["is_live"] is False
    assert result["valid_count"] == 0


def test_gdelt_articles_are_not_given_geographic_coordinates():
    result = check_gdelt(transport=httpx.MockTransport(lambda request: response({"articles": [
        {"title": "Reported story", "url": "https://example.invalid/story"}
    ]})), use_cache=False)
    assert result["records"][0]["coordinates"] is None
    assert "not converted" in result["detail"]


def test_gdelt_future_dated_articles_are_not_presented_as_current():
    result = check_gdelt(transport=httpx.MockTransport(lambda request: response({"articles": [
        {"title": "Future", "url": "https://example.invalid/future", "seendate": "20990101T000000Z"}
    ]})), use_cache=False)
    assert result["state"] == "invalid_response"
    assert result["records"] == []
from app.providers.adapters import check_cisa, check_iss


def test_cisa_advisory_and_iss_position_have_no_inferred_incident_fields():
    cisa = check_cisa(transport=httpx.MockTransport(lambda request: response({"vulnerabilities": [{
        "cveID": "CVE-2099-0001", "vulnerabilityName": "Test advisory"
    }]})), use_cache=False)
    iss = check_iss(transport=httpx.MockTransport(lambda request: response({
        "name": "iss", "latitude": 4.2, "longitude": 82.1, "timestamp": 1234567890
    })), use_cache=False)
    assert cisa["state"] == "online"
    assert cisa["records"][0]["title"] == "Test advisory"
    assert "point" not in cisa["records"][0]
    assert iss["records"][0]["norad_id"] == 25544
    assert iss["records"][0]["latitude"] == 4.2


def test_rss_requires_operator_configuration_and_parses_only_https_items(monkeypatch):
    monkeypatch.delenv("RSS_FEED_URLS", raising=False)
    unconfigured = check_rss(use_cache=False)
    assert unconfigured["state"] == "not_configured"
    xml = b"""<?xml version='1.0'?><rss version='2.0'><channel><item><title>Verified source headline</title><link>https://news.example/item</link><description>Source summary</description><pubDate>Wed, 10 Jun 2026 10:00:00 GMT</pubDate></item><item><title>Bad link</title><link>http://news.example/insecure</link></item></channel></rss>"""
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=xml))
    result = check_rss(feed_urls=["https://news.example/rss"], transport=transport, use_cache=False)
    assert result["state"] == "online"
    assert result["count"] == 1
    assert result["records"][0]["url"] == "https://news.example/item"
    assert result["records"][0]["summary"] == "Source summary"
    assert result["records"][0]["coordinates"] is None


def test_rss_rejects_private_urls_and_malformed_xml():
    blocked = check_rss(feed_urls=["https://127.0.0.1/feed"], use_cache=False)
    assert blocked["state"] == "invalid_request"
    malformed_port = check_rss(feed_urls=["https://news.example:not-a-port/feed"], use_cache=False)
    assert malformed_port["state"] == "invalid_request"
    malformed = check_rss(
        feed_urls=["https://news.example/rss"],
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"<rss><")),
        use_cache=False,
    )
    assert malformed["state"] == "invalid_response"


def _tle_line(prefix):
    body = prefix.ljust(68)[:68]
    checksum = (sum(int(char) for char in body if char.isdigit()) + body.count("-")) % 10
    return body + str(checksum)


def test_celestrak_tle_validates_records_and_does_not_infer_positions():
    line1 = _tle_line("1 25544U 98067A   26100.50000000  .00000000  00000-0  00000-0 0  999")
    line2 = _tle_line("2 25544  51.6400 120.0000 0001000  10.0000  20.0000 15.50000000123456")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=f"ISS (ZARYA)\n{line1}\n{line2}\n"))
    result = check_celestrak_tle(transport=transport, use_cache=False)
    assert result["state"] == "online"
    assert result["records"][0]["norad_id"] == 25544
    assert result["records"][0]["tle_line1"] == line1
    assert result["records"][0]["coordinates"] is None


def test_celestrak_tle_rejects_mismatched_catalog_ids():
    line1 = _tle_line("1 25544U 98067A   26100.50000000  .00000000  00000-0  00000-0 0  999")
    line2 = _tle_line("2 25545  51.6400 120.0000 0001000  10.0000  20.0000 15.50000000123456")
    result = check_celestrak_tle(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=f"ISS\n{line1}\n{line2}\n")),
        use_cache=False,
    )
    assert result["state"] == "invalid_response"
    assert result["records"] == []


def test_celestrak_tle_rejects_empty_catalog_response():
    result = check_celestrak_tle(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text="\n")),
        use_cache=False,
    )
    assert result["state"] == "invalid_response"
    assert result["is_live"] is False
    assert result["records"] == []


def test_concurrent_snapshot_for_same_provider_is_rejected(monkeypatch):
    from datetime import datetime, timezone

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    started = threading.Event()
    release = threading.Event()
    calls = []
    original = api_v1.ADAPTERS["usgs"]

    def slow_adapter():
        calls.append(1)
        started.set()
        assert release.wait(2)
        return {"provider": "usgs", "state": "connected_empty", "is_live": False, "count": 0,
                "detail": None, "records": [], "source_url": "https://example.org/",
                "fetched_at": datetime.now(timezone.utc).isoformat()}

    monkeypatch.setitem(api_v1.ADAPTERS, "usgs", slow_adapter)
    try:
        with Session(engine) as first_db, Session(engine) as second_db:
            with ThreadPoolExecutor(max_workers=1) as executor:
                first = executor.submit(provider_snapshot_live, "usgs", first_db)
                assert started.wait(1)
                with pytest.raises(HTTPException) as conflict:
                    provider_snapshot_live("usgs", second_db)
                assert conflict.value.status_code == 409
                release.set()
                assert first.result(timeout=2)["state"] == "connected_empty"
                row = first_db.get(api_v1.ProviderStatus, "usgs")
                assert row.is_live is False
                assert row.last_success_at is not None
                assert row.last_failure_at is None
                assert len(calls) == 1
    finally:
        release.set()
        monkeypatch.setitem(api_v1.ADAPTERS, "usgs", original)
        engine.dispose()


def test_provider_route_refuses_unconfigured_sources_without_network():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as missing:
                provider_snapshot_live("ais", db)
            assert missing.value.status_code == 404
    finally:
        engine.dispose()


def test_provider_route_refuses_administratively_disabled_source(monkeypatch):
    from app.models import SourceSetting

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    called = []
    monkeypatch.setitem(api_v1.ADAPTERS, "usgs", lambda: called.append(True))
    try:
        with Session(engine) as db:
            db.add(SourceSetting(provider_id="usgs", is_enabled=False))
            db.commit()
            with pytest.raises(HTTPException) as disabled:
                provider_snapshot_live("usgs", db)
            assert disabled.value.status_code == 403
            assert called == []
    finally:
        engine.dispose()


def test_source_catalog_tracks_only_explicit_provider_results():
    now = datetime.now(timezone.utc).isoformat()
    clear_provider_status()
    initial = next(row for row in provider_snapshot() if row["id"] == "usgs")
    assert initial["state"] == "not_connected"
    assert initial["is_live"] is False
    record_provider_result({"provider": "usgs", "state": "online", "is_live": True, "count": 1,
                            "received_count": 4, "records": [{"point": {"longitude": 44.2, "latitude": 13.1}}],
                            "fetched_at": now, "last_checked_at": now, "latency_ms": 123})
    connected = next(row for row in provider_snapshot() if row["id"] == "usgs")
    assert connected["state"] == "online"
    assert connected["is_live"] is True
    assert connected["record_count"] == 1
    assert connected["received_count"] == 4
    assert connected["geographic_record_count"] == 1
    assert connected["latency_ms"] == 123
    assert connected["last_success_at"] == now
    record_provider_result({"provider": "usgs", "state": "timeout", "count": 0,
                            "detail": "Provider request timed out."})
    failed = next(row for row in provider_snapshot() if row["id"] == "usgs")
    assert failed["state"] == "timeout"
    assert failed["is_live"] is False
    assert failed["last_success_at"] == connected["last_success_at"]
    assert failed["last_failure_at"] is not None
    assert failed["received_count"] == 0
    clear_provider_status()
