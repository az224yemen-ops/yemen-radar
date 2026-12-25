"""Read-only live GeoJSON adapters for providers with public endpoints."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any
import httpx

HEADERS={"User-Agent":"YOSIN-Ar-Preview/0.3 (https://github.com/az224yemen-ops/yemen-radar)","Accept":"application/geo+json, application/json"}

def _valid_point(lat: Any, lon: Any) -> bool:
    return isinstance(lat,(int,float)) and isinstance(lon,(int,float)) and -90 <= lat <= 90 and -180 <= lon <= 180

def fresh_position_features(collection: dict[str, Any]) -> tuple[dict[str, Any], int, int]:
    """Return only fresh, timestamp-valid points for plotting; retain counts separately."""
    features=collection.get("features",[]) if isinstance(collection,dict) else []
    fresh=[item for item in features if isinstance(item,dict) and isinstance(item.get("properties"),dict) and item["properties"].get("fresh") is True]
    stale=max(0,len(features)-len(fresh))
    result={"type":"FeatureCollection","features":fresh}
    if isinstance(collection,dict) and "meta" in collection:
        result["meta"]=collection["meta"]
    return result,len(fresh),stale
def normalize_usgs(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload,dict):
        raise ValueError("USGS payload must be an object")
    features=[]
    for item in payload.get("features",[]):
        if not isinstance(item,dict):
            continue
        geometry=item.get("geometry")
        props=item.get("properties") or {}
        if not isinstance(geometry,dict) or not isinstance(props,dict):
            continue
        coords=geometry.get("coordinates") or []
        if len(coords)<2 or not _valid_point(coords[1],coords[0]):
            continue
        stamp=props.get("time")
        if not isinstance(stamp,(int,float)):
            continue
        features.append({"type":"Feature","id":str(item.get("id") or ""),
            "geometry":{"type":"Point","coordinates":[coords[0],coords[1],coords[2] if len(coords)>2 else 0]},
            "properties":{"magnitude":props.get("mag"),"place":props.get("place"),
                "time":datetime.fromtimestamp(stamp/1000,timezone.utc).isoformat(),
                "url":props.get("url"),"source":"USGS","source_id":item.get("id")}})
    return {"type":"FeatureCollection","features":features}

def normalize_adsb(payload: dict[str, Any], fetched_at: datetime | None = None) -> dict[str, Any]:
    fetched_at=fetched_at or datetime.now(timezone.utc)
    if not isinstance(payload,dict):
        raise ValueError("ADS-B payload must be an object")
    aircraft=payload.get("ac") or []
    if not isinstance(aircraft,list):
        aircraft=[]
    now_ms=payload.get("now")
    features=[]
    for item in aircraft:
        if not isinstance(item,dict):
            continue
        lat,lon=item.get("lat"),item.get("lon")
        if not _valid_point(lat,lon):
            continue
        age=item.get("seen_pos")
        age=float(age) if isinstance(age,(int,float)) else None
        features.append({"type":"Feature","id":str(item.get("hex") or ""),
            "geometry":{"type":"Point","coordinates":[lon,lat]},
            "properties":{"icao24":item.get("hex"),"callsign":(item.get("flight") or "").strip(),
                "registration":item.get("r"),"aircraft_type":item.get("t"),
                "altitude_baro":item.get("alt_baro"),"ground_speed_kt":item.get("gs"),
                "track_deg":item.get("track"),"position_age_seconds":age,
                "fresh":age is not None and 0 <= age <= 120,"source":"ADSB.lol"}})
    fresh_count=sum(1 for feature in features if feature["properties"]["fresh"])
    return {"type":"FeatureCollection","features":features,
        "meta":{"provider_time_ms":now_ms,"fresh_positions":fresh_count,
                "fetched_at":fetched_at.isoformat()}}

async def fetch_live_layer(layer_key: str, lat: float=15.0, lon: float=48.0, radius: int=250) -> dict[str, Any]:
    if layer_key in AIS_REGIONS:
        return await fetch_openwaters_ais(layer_key)
    timeout=httpx.Timeout(10.0,connect=5.0)
    async with httpx.AsyncClient(timeout=timeout,follow_redirects=True,headers=HEADERS) as client:
        if layer_key=="usgs_earthquakes":
            url="https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
            response=await client.get(url)
            response.raise_for_status()
            data=normalize_usgs(response.json())
            return {"layer_key":layer_key,"provider":"USGS","status":"live" if data["features"] else "empty",
                "live_data_confirmed":bool(data["features"]),"record_count":len(data["features"]),
                "fetched_at":datetime.now(timezone.utc).isoformat(),"geojson":data}
        if layer_key=="civil_adsb":
            url=f"https://api.adsb.lol/v2/lat/{lat}/long/{lon}/dist/{radius}"
            response=await client.get(url)
            response.raise_for_status()
            data=normalize_adsb(response.json())
            plot_data,fresh,stale=fresh_position_features(data)
            return {"layer_key":layer_key,"provider":"ADSB.lol","status":"live" if fresh else ("stale" if stale else "empty"),
                "live_data_confirmed":fresh>0,"record_count":len(data["features"]),
                "fresh_positions":fresh,"stale_positions":stale,
                "fetched_at":data["meta"]["fetched_at"],"geojson":plot_data}
    raise KeyError(layer_key)

import hashlib
from urllib.parse import urlparse

GDELT_SCOPES = {
    "yemen": '(Yemen OR "Aden" OR "Sanaa" OR "Houthi")',
    "red_sea": '("Red Sea" OR "Bab el-Mandeb" OR "Gulf of Aden")',
    "middle_east": '(Yemen OR "Red Sea" OR "Gulf of Aden" OR "Middle East")',
}

def normalize_gdelt(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(payload,dict):
        raise ValueError("GDELT payload must be an object")
    articles=[]
    seen=set()
    for item in payload.get("articles",[]) or []:
        if not isinstance(item,dict):
            continue
        url=item.get("url")
        title=item.get("title")
        if not isinstance(url,str) or not isinstance(title,str) or not title.strip():
            continue
        parsed=urlparse(url)
        if parsed.scheme not in ("http","https") or not parsed.netloc:
            continue
        canonical=url.strip()
        if canonical in seen:
            continue
        seen.add(canonical)
        raw_date=item.get("seendate")
        published_at=None
        if isinstance(raw_date,str):
            try:
                published_at=datetime.strptime(raw_date,"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat()
            except ValueError:
                published_at=None
        articles.append({
            "id":hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20],
            "title":title.strip()[:500],"url":canonical,"domain":str(item.get("domain") or parsed.netloc)[:200],
            "language":item.get("language"),"source_country":item.get("sourcecountry"),
            "published_at":published_at,"social_image":item.get("socialimage"),
            "source":"GDELT DOC 2.0","geo_status":"not_geocoded",
            "verification_status":"unverified_news_reference"
        })
    return articles

async def fetch_gdelt_news(scope: str="yemen", limit: int=30) -> dict[str, Any]:
    if scope not in GDELT_SCOPES:
        raise KeyError(scope)
    limit=max(1,min(int(limit),75))
    params={"query":GDELT_SCOPES[scope],"mode":"ArtList","format":"json",
            "maxrecords":str(limit),"timespan":"24h","sort":"DateDesc"}
    timeout=httpx.Timeout(12.0,connect=5.0)
    async with httpx.AsyncClient(timeout=timeout,follow_redirects=True,headers=HEADERS) as client:
        response=await client.get("https://api.gdeltproject.org/api/v2/doc/doc",params=params)
        response.raise_for_status()
        if "json" not in response.headers.get("content-type","").lower():
            raise ValueError("GDELT returned a non-JSON response")
        payload=response.json()
    articles=normalize_gdelt(payload)
    return {"provider":"GDELT DOC 2.0","scope":scope,"status":"live" if articles else "empty",
            "source_response_confirmed":True,"live_data_confirmed":False,"count":len(articles),
            "fetched_at":datetime.now(timezone.utc).isoformat(),
            "geo_status":"not_geocoded","articles":articles,
            "note":"نتائج أخبار مرجعية؛ ليست أحداثاً مؤكدة أو نقاطاً جغرافية، وتحتاج مراجعة مستقلة."}

AIS_REGIONS = {
    "red_sea_ais": (12.0, 34.0, 20.0, 44.0),
    "bab_el_mandeb_ais": (11.0, 42.0, 14.0, 45.0),
    "gulf_of_aden_ais": (10.0, 43.0, 16.0, 52.0),
    "arabian_sea_gulf_ais": (10.0, 52.0, 18.0, 62.0),
}

def normalize_openwaters(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload,dict) or payload.get("type")!="FeatureCollection":
        raise ValueError("Open Waters response is not a GeoJSON FeatureCollection")
    features=[]
    now=datetime.now(timezone.utc)
    for item in payload.get("features",[]) or []:
        if not isinstance(item,dict):
            continue
        geometry=item.get("geometry")
        props=item.get("properties") or {}
        if not isinstance(geometry,dict) or geometry.get("type")!="Point" or not isinstance(props,dict):
            continue
        coords=geometry.get("coordinates") or []
        if len(coords)<2 or not _valid_point(coords[1],coords[0]):
            continue
        seen=props.get("seen")
        try:
            reported=datetime.fromisoformat(str(seen).replace("Z","+00:00"))
            if reported.tzinfo is None:
                reported=reported.replace(tzinfo=timezone.utc)
            age=(now-reported.astimezone(timezone.utc)).total_seconds()
        except (TypeError,ValueError):
            age=None
        features.append({"type":"Feature","id":str(item.get("id") or props.get("mmsi") or ""),
            "geometry":{"type":"Point","coordinates":[coords[0],coords[1]]},
            "properties":{"mmsi":props.get("mmsi"),"name":props.get("name"),
                "vessel_type":props.get("type"),"course_over_ground":props.get("cog"),
                "speed_over_ground":props.get("sog"),"heading":props.get("heading"),
                "navigation_status":props.get("nav_status"),"seen":seen,
                "position_age_seconds":max(0.0,age) if age is not None else None,"fresh":age is not None and 0 <= age <= 1800,
                "source":props.get("source"),"station":props.get("station"),
                "message_type":props.get("msg_type"),"provider":"Open Waters AIS"}})
    fresh=sum(1 for f in features if f["properties"]["fresh"])
    return {"type":"FeatureCollection","features":features,
        "meta":{"fetched_at":now.isoformat(),"fresh_positions":fresh,
                "attribution":payload.get("attribution") or {"provider":"Open Waters AIS","url":"https://openwaters.io/ais/"}}}

async def fetch_openwaters_ais(layer_key: str) -> dict[str, Any]:
    bbox=AIS_REGIONS.get(layer_key)
    if bbox is None:
        raise KeyError(layer_key)
    params={"bbox":",".join(str(v) for v in bbox),"max_age":"30m","kind":"vessel"}
    timeout=httpx.Timeout(12.0,connect=5.0)
    async with httpx.AsyncClient(timeout=timeout,follow_redirects=True,headers=HEADERS) as client:
        response=await client.get("https://ais.openwaters.io/v1/vessels",params=params)
        response.raise_for_status()
        if "json" not in response.headers.get("content-type","").lower():
            raise ValueError("Open Waters returned a non-JSON response")
        payload=response.json()
    data=normalize_openwaters(payload)
    plot_data,fresh,stale=fresh_position_features(data)
    return {"layer_key":layer_key,"provider":"Open Waters AIS","status":"live" if fresh else ("stale" if stale else "empty"),
        "live_data_confirmed":fresh>0,"record_count":len(data["features"]),
        "fresh_positions":fresh,"stale_positions":stale,"fetched_at":data["meta"]["fetched_at"],
        "attribution":data["meta"]["attribution"],"geojson":plot_data,
        "note":"يُعرض مصدر كل تقرير وعمر آخر إشارة؛ تغطية المنطقة تعتمد على مستقبلات AIS المتاحة."}
