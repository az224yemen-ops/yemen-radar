import asyncio
from fastapi.testclient import TestClient
from app.main import app
from app.maps.layer_guard import load_layer_manifest
from app.maps.sources import LAYER_BINDINGS, PROVIDERS, check_provider

def test_every_locked_layer_has_an_explicit_source_disposition():
    manifest = load_layer_manifest()
    keys = [key for category in manifest.categories for key in category.layers]
    assert len(keys) == 48
    assert set(LAYER_BINDINGS) == set(keys)
    assert all(item["mode"] and item["label"] and isinstance(item["sources"], list) for item in LAYER_BINDINGS.values())

def test_source_registry_is_read_only_and_complete():
    with TestClient(app) as client:
        response = client.get("/api/v1/maps/sources")
        assert response.status_code == 200
        payload = response.json()
        assert payload["count"] == len(PROVIDERS)
        assert {"osm_tiles", "gdelt_doc", "usgs_quakes", "nasa_gibs", "celestrak_gp", "adsb_lol"} <= {p["key"] for p in payload["providers"]}

def test_source_check_does_not_claim_live_data_for_reachability():
    async def fake_check():
        return [{"key":"usgs_quakes","reachable":True,"live_data_confirmed":False}]
    import app.maps.router as router_module
    original = router_module.check_all_providers
    router_module.check_all_providers = fake_check
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/maps/sources/check")
            assert response.status_code == 200
            assert response.json()["reachable"] == 1
            assert response.json()["live_data_confirmed"] == 0
    finally:
        router_module.check_all_providers = original

def test_provider_without_check_endpoint_is_not_marked_reachable():
    provider = next(item for item in PROVIDERS if item["key"] == "acled")
    result = asyncio.run(check_provider(provider, None))
    assert result["reachable"] is False
    assert result["live_data_confirmed"] is False
    assert result["status"] == "key_required"

def test_live_geojson_normalizers_reject_invalid_coordinates():
    from datetime import datetime, timezone
    from app.maps.live_data import normalize_usgs, normalize_adsb
    usgs = normalize_usgs({"features":[
        {"id":"valid","geometry":{"coordinates":[48.1,15.2,10]},"properties":{"time":1700000000000,"mag":3.2,"place":"test"}},
        {"id":"invalid","geometry":{"coordinates":[300,15,0]},"properties":{"time":1700000000000}}
    ]})
    assert len(usgs["features"]) == 1
    assert usgs["features"][0]["geometry"]["coordinates"][:2] == [48.1,15.2]
    adsb = normalize_adsb({"now":1700000000000,"ac":[
        {"hex":"abc123","lat":15.1,"lon":48.2,"flight":"TEST1 ","seen_pos":15},
        {"hex":"bad","lat":120,"lon":48,"seen_pos":2}
    ]}, fetched_at=datetime(2026,1,1,tzinfo=timezone.utc))
    assert len(adsb["features"]) == 1
    assert adsb["meta"]["fresh_positions"] == 1

def test_live_data_endpoint_refuses_unintegrated_layers():
    with TestClient(app) as client:
        unknown = client.get("/api/v1/maps/layers/not_a_layer/data")
        pending = client.get("/api/v1/maps/layers/geopolitical_incidents/data")
        assert unknown.status_code == 404
        assert pending.status_code == 409

def test_gdelt_normalizer_keeps_news_ungeocoded_and_deduplicates():
    from app.maps.live_data import normalize_gdelt
    rows=normalize_gdelt({"articles":[
        {"url":"https://example.org/a","title":"A verified-looking headline","seendate":"20261225T010203Z","domain":"example.org","language":"Arabic","sourcecountry":"Yemen"},
        {"url":"https://example.org/a","title":"Duplicate","seendate":"bad"},
        {"url":"javascript:alert(1)","title":"Unsafe URL"}
    ]})
    assert len(rows)==1
    assert rows[0]["geo_status"]=="not_geocoded"
    assert rows[0]["verification_status"]=="unverified_news_reference"
    assert rows[0]["published_at"]=="2026-12-25T01:02:03+00:00"

def test_gdelt_news_route_restricts_scope_and_returns_feed():
    import app.maps.router as router_module
    async def fake_news(scope="yemen",limit=30):
        return {"provider":"GDELT DOC 2.0","scope":scope,"count":0,"articles":[],"geo_status":"not_geocoded"}
    original=router_module.fetch_gdelt_news
    router_module.fetch_gdelt_news=fake_news
    try:
        with TestClient(app) as client:
            ok=client.get("/api/v1/maps/intel/news?scope=red_sea&limit=10")
            bad=client.get("/api/v1/maps/intel/news?scope=unknown")
            assert ok.status_code==200
            assert ok.json()["scope"]=="red_sea"
            assert bad.status_code==422
    finally:
        router_module.fetch_gdelt_news=original

def test_openwaters_normalizer_preserves_provenance_and_freshness():
    from datetime import datetime, timezone, timedelta
    from app.maps.live_data import normalize_openwaters
    recent=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat().replace("+00:00","Z")
    future=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat().replace("+00:00","Z")
    payload={"type":"FeatureCollection","attribution":{"udp":"Open Waters AIS"},
        "features":[
            {"id":"123456789","geometry":{"type":"Point","coordinates":[45.1,13.2]},
             "properties":{"mmsi":123456789,"name":"TEST VESSEL","sog":8.5,"cog":91.0,
               "heading":90,"seen":recent,"source":"digitraffic",
               "station":"digitraffic/1","msg_type":"PositionReport"}},
            {"id":"bad","geometry":{"type":"Point","coordinates":[400,13]},
             "properties":{"mmsi":987654321,"seen":recent}},
            {"id":"future","geometry":{"type":"Point","coordinates":[45.2,13.3]},
             "properties":{"mmsi":987654322,"seen":future}}
        ]}
    result=normalize_openwaters(payload)
    assert len(result["features"])==2
    props=next(item["properties"] for item in result["features"] if item["properties"]["mmsi"]==123456789)
    assert props["mmsi"]==123456789
    assert props["source"]=="digitraffic"
    assert props["station"]=="digitraffic/1"
    assert props["fresh"] is True
    future_item=next(f for f in result["features"] if f["properties"]["mmsi"]==987654322)
    assert future_item["properties"]["fresh"] is False
    assert result["meta"]["attribution"]["udp"]=="Open Waters AIS"

def test_ais_region_boxes_stay_within_anonymous_area_cap():
    from app.maps.live_data import AIS_REGIONS
    assert set(AIS_REGIONS)=={"red_sea_ais","bab_el_mandeb_ais","gulf_of_aden_ais","arabian_sea_gulf_ais"}
    for min_lat,min_lon,max_lat,max_lon in AIS_REGIONS.values():
        assert (max_lat-min_lat)*(max_lon-min_lon)<=100

def test_ais_live_data_route_is_available_for_registered_regions():
    import app.maps.router as router_module
    async def fake_live(layer_key,lat=15.0,lon=48.0,radius=250):
        return {"layer_key":layer_key,"provider":"Open Waters AIS","status":"empty","record_count":0,"live_data_confirmed":False}
    original=router_module.fetch_live_layer
    router_module.fetch_live_layer=fake_live
    try:
        with TestClient(app) as client:
            response=client.get("/api/v1/maps/layers/gulf_of_aden_ais/data")
            assert response.status_code==200
            assert response.json()["provider"]=="Open Waters AIS"
    finally:
        router_module.fetch_live_layer=original

def test_stale_or_future_positions_are_never_sent_to_map_renderer():
    from app.maps.live_data import fresh_position_features
    collection={"type":"FeatureCollection","features":[
        {"type":"Feature","properties":{"fresh":True}},
        {"type":"Feature","properties":{"fresh":False}},
        {"type":"Feature","properties":{}}
    ]}
    plotted,fresh,stale=fresh_position_features(collection)
    assert len(plotted["features"])==1
    assert fresh==1
    assert stale==2
