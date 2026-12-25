"""Honest source registry and bounded, read-only endpoint checks for the 48-layer preview."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

# Endpoint checks prove reachability only. They do not certify that a layer has
# usable, current, geolocated records; that requires a separate ingestion adapter.
PROVIDERS: list[dict[str, Any]] = [
    {"key":"osm_tiles","name":"OpenStreetMap","kind":"basemap","url":"https://tile.openstreetmap.org/0/0/0.png","check_url":"https://tile.openstreetmap.org/0/0/0.png","auth":"none","coverage":"خريطة أساس ومرجع جغرافي","note":"نجاح فحص البلاطة لا يعني توفر بيانات تشغيلية للطبقات."},
    {"key":"esri_imagery","name":"Esri World Imagery","kind":"imagery","url":"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer","check_url":"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer?f=pjson","auth":"none","coverage":"صور مرئية مرجعية","note":"خدمة صور أساس؛ ليست رصداً فضائياً آنياً."},
    {"key":"gdelt_doc","name":"GDELT DOC 2.0","kind":"open_news","url":"https://www.gdeltproject.org/","check_url":"https://api.gdeltproject.org/api/v2/doc/doc?query=Yemen&mode=ArtList&format=json&maxrecords=1","auth":"none","coverage":"سياق أخبار مفتوح قابل للبحث","note":"لا يثبت وحده وقوع الحدث أو إحداثياته."},
    {"key":"usgs_quakes","name":"USGS Earthquake GeoJSON","kind":"open_science","url":"https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php","check_url":"https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson","auth":"none","coverage":"زلازل مؤكدة من USGS","note":"فحص نقطة النهاية؛ تُعرض الزلازل فقط بعد تحليل السجلات."},
    {"key":"nasa_gibs","name":"NASA GIBS","kind":"imagery","url":"https://www.earthdata.nasa.gov/data/tools/gibs","check_url":"https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml","auth":"none","coverage":"كتالوج طبقات صور الأقمار","note":"توافر الكتالوج لا يعني أن كل طبقة أو تاريخ متاح."},
    {"key":"celestrak_gp","name":"CelesTrak GP / TLE","kind":"orbit_data","url":"https://celestrak.org/","check_url":"https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=json","auth":"none","coverage":"عناصر مدارية عامة للأجسام المنشورة","note":"ليس مصدراً لتصنيف الأقمار بأنها استطلاعية."},
    {"key":"adsb_lol","name":"ADSB.lol","kind":"aviation","url":"https://adsb.lol/","check_url":"https://api.adsb.lol/v2/lat/15/long/48/dist/25","auth":"none","coverage":"استجابات ADS-B العامة بحسب التغطية والحدود","note":"قد تُقيّد الخدمة؛ فحص الوصول لا يضمن تغطية اليمن."},
    {"key":"acled","name":"ACLED","kind":"conflict_data","url":"https://acleddata.com/","auth":"key_required","coverage":"بيانات أحداث النزاع وفق شروط المزود","note":"يتطلب اعتماداً صالحاً؛ لم يُفعّل الاتصال."},
    {"key":"firms","name":"NASA FIRMS","kind":"earth_observation","url":"https://firms.modaps.eosdis.nasa.gov/","auth":"map_key_required","coverage":"حرائق ونقاط حرارية","note":"يتطلب MAP_KEY؛ لم يُفعّل الاتصال."},
    {"key":"copernicus","name":"Copernicus Data Space","kind":"earth_observation","url":"https://dataspace.copernicus.eu/","auth":"account_required","coverage":"كتالوج Sentinel وبيانات SAR","note":"يتطلب إعداد حساب/مصادقة؛ لم يُفعّل الاتصال."},
    {"key":"openwaters","name":"Open Waters AIS","kind":"maritime","url":"https://openwaters.io/api/ais/","check_url":"https://ais.openwaters.io/v1/vessels?bbox=12%2C42%2C20%2C52&max_age=30m","auth":"anonymous_read","coverage":"لقطات سفن GeoJSON بنطاق جغرافي محدود","note":"قراءة مجهولة متاحة ضمن حدود المنطقة والطلبات؛ احتفظ بإسناد المصدر وتحقق من عمر كل تقرير."},
    {"key":"noaa_nws","name":"NOAA / NWS","kind":"weather_alerts","url":"https://www.weather.gov/documentation/services-web-api","auth":"none","coverage":"تنبيهات الطقس الأمريكية العامة","note":"لا تُستخدم كبديل عن تحذيرات تسونامي عالمية."},
]

LAYER_BINDINGS: dict[str, dict[str, Any]] = {
    "yemen_governorates":{"sources":["osm_tiles"],"mode":"reference_only","label":"حدود/مرجع جغرافي؛ يحتاج طبقة حدود إدارية موثقة"},
    "geopolitical_incidents":{"sources":["gdelt_doc"],"mode":"source_candidate","label":"بحث أخبار؛ التحقق والإسناد الجغرافي مطلوبان"},
    "security_deployments":{"sources":["acled"],"mode":"credentials_required","label":"بيانات نزاع مشروطة بالاعتماد"},
    "diplomatic_missions":{"sources":["osm_tiles"],"mode":"reference_only","label":"مواقع مرجعية تحتاج تحققاً تحريرياً"},
    "areas_of_interest":{"sources":["osm_tiles"],"mode":"reference_only","label":"مناطق مرجعية يحددها المحرر"},
    "verified_field_reports":{"sources":[],"mode":"editorial_only","label":"لا تُنشر إلا بعد مراجعة واعتماد بشري"},
    "civil_adsb":{"sources":["adsb_lol"],"mode":"live_candidate","label":"ADS-B عام؛ التغطية والحدود تخضع للمزود"},
    "military_aviation_feed":{"sources":[],"mode":"not_integrated","label":"لا يوجد مصدر عام موثوق مهيأ"},
    "air_corridors":{"sources":["osm_tiles"],"mode":"reference_only","label":"مسارات مرجعية وليست مسارات طيران حية"},
    "airports_hubs":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم جغرافية تحتاج تحققاً"},
    "flight_delays_notam":{"sources":[],"mode":"not_integrated","label":"لا يوجد مزود NOTAM مهيأ"},
    "aviation_density_grid":{"sources":["adsb_lol"],"mode":"derived_pending","label":"يتطلب تجميع سجلات ADS-B الفعلية"},
    "red_sea_ais":{"sources":["openwaters"],"mode":"live_candidate","label":"لقطة AIS عامة؛ تحقق من عمر التقرير ومصدره قبل العرض"},
    "bab_el_mandeb_ais":{"sources":["openwaters"],"mode":"live_candidate","label":"يتطلب تكامل AIS صالحاً"},
    "gulf_of_aden_ais":{"sources":["openwaters"],"mode":"live_candidate","label":"يتطلب تكامل AIS صالحاً"},
    "arabian_sea_gulf_ais":{"sources":["openwaters"],"mode":"live_candidate","label":"يتطلب تكامل AIS صالحاً"},
    "ports_terminals":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم موانئ مرجعية وليست حركة سفن"},
    "suez_chokepoints":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم جغرافية مرجعية"},
    "usgs_earthquakes":{"sources":["usgs_quakes"],"mode":"live_candidate","label":"سجل USGS؛ يلزم تحليل GeoJSON قبل العرض"},
    "volcanic_activity":{"sources":[],"mode":"not_integrated","label":"لا يوجد مصدر بركاني مهيأ"},
    "tsunami_advisories":{"sources":[],"mode":"not_integrated","label":"لا يوجد مصدر تحذيرات تسونامي مهيأ"},
    "wildfires_thermal":{"sources":["firms"],"mode":"credentials_required","label":"NASA FIRMS يتطلب MAP_KEY"},
    "floods_storms":{"sources":["noaa_nws"],"mode":"source_candidate","label":"تنبيهات الطقس لا تغطي كل المنطقة"},
    "fault_lines_ref":{"sources":["osm_tiles"],"mode":"reference_only","label":"يتطلب مجموعة بيانات جيولوجية موثقة"},
    "public_webcams_yemen_reg":{"sources":[],"mode":"editorial_only","label":"كاميرات عامة موثقة فقط؛ لا توجد قائمة مهيأة"},
    "port_cams_verified":{"sources":[],"mode":"editorial_only","label":"يتطلب روابط كاميرات عامة تم التحقق منها"},
    "traffic_cams_public":{"sources":[],"mode":"editorial_only","label":"يتطلب روابط كاميرات عامة تم التحقق منها"},
    "weather_cams":{"sources":[],"mode":"editorial_only","label":"يتطلب روابط كاميرات عامة تم التحقق منها"},
    "news_broadcast_nodes":{"sources":[],"mode":"editorial_only","label":"روابط بث عامة؛ ليست كاميرات ميدانية"},
    "stream_health_overlay":{"sources":[],"mode":"not_integrated","label":"يتطلب فحصاً دورياً لكل بث"},
    "tle_recon_sat":{"sources":["celestrak_gp"],"mode":"source_candidate","label":"TLE/GP عام؛ لا يثبت مهمة القمر"},
    "weather_sat_tracks":{"sources":["nasa_gibs"],"mode":"source_candidate","label":"صور/طبقات أرصاد؛ مسارات الأقمار تحتاج بيانات مدارية"},
    "optical_imagery_index":{"sources":["nasa_gibs","esri_imagery"],"mode":"source_candidate","label":"كتالوج صور ومرجع بصري؛ ليس بثاً آنياً"},
    "sar_radar_footprints":{"sources":["copernicus"],"mode":"credentials_required","label":"يتطلب تكامل Copernicus"},
    "ground_stations":{"sources":["osm_tiles"],"mode":"reference_only","label":"مواقع مرجعية تحتاج تحققاً"},
    "orbit_coverage_belts":{"sources":["celestrak_gp"],"mode":"derived_pending","label":"يتطلب حسابات مدارية من TLE"},
    "maritime_risk_zones":{"sources":[],"mode":"not_integrated","label":"لا توجد طبقة مخاطر موثقة مهيأة"},
    "geo_alerts_feed":{"sources":["gdelt_doc"],"mode":"source_candidate","label":"سياق أخبار؛ التنبيه يحتاج تحققاً"},
    "sanctions_restrictions":{"sources":[],"mode":"not_integrated","label":"يتطلب قوائم عقوبات رسمية مؤرخة"},
    "infrastructure_exposure":{"sources":["osm_tiles"],"mode":"reference_only","label":"مرجع معالم؛ لا يستنتج التعرض أو الضعف"},
    "cyber_comms_advisories":{"sources":[],"mode":"not_integrated","label":"لا يوجد مصدر تنبيهات سيبرانية مهيأ"},
    "escalation_heatmap":{"sources":["gdelt_doc"],"mode":"derived_pending","label":"لا يُشتق قبل إزالة التكرار والتحقق والتطبيع"},
    "oil_terminals_ref":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم مرجعية تحتاج مصدراً متخصصاً"},
    "lng_pipelines_ref":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم مرجعية تحتاج مصدراً متخصصاً"},
    "refineries_hubs":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم مرجعية تحتاج تحققاً"},
    "bunker_fuel_ports":{"sources":["osm_tiles"],"mode":"reference_only","label":"مواقع مرجعية؛ لا توجد بيانات أسعار"},
    "freight_route_indices":{"sources":[],"mode":"not_integrated","label":"يتطلب مزود مؤشرات شحن"},
    "commodity_nodes":{"sources":["osm_tiles"],"mode":"reference_only","label":"معالم مرجعية وليست أسعار سلع"},
}

async def check_provider(provider: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    url = provider.get("check_url")
    if not url:
        return {"key":provider["key"],"status":provider["auth"],"reachable":False,"live_data_confirmed":False,"checked_at":datetime.now(timezone.utc).isoformat(),"detail":provider["note"]}
    try:
        response = await client.get(url, headers={"User-Agent":"YOSIN-Ar-Preview/0.3 (https://github.com/az224yemen-ops/yemen-radar)"})
        ok = 200 <= response.status_code < 400
        return {"key":provider["key"],"status":"reachable" if ok else "error","reachable":ok,"http_status":response.status_code,"live_data_confirmed":False,"checked_at":datetime.now(timezone.utc).isoformat(),"detail":"نقطة النهاية استجابت؛ لم يتم اعتماد بيانات الطبقة بعد." if ok else "فشل فحص نقطة النهاية؛ لا تُعرض كبيانات حية."}
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        return {"key":provider["key"],"status":"error","reachable":False,"live_data_confirmed":False,"checked_at":datetime.now(timezone.utc).isoformat(),"detail":f"تعذر الاتصال: {type(exc).__name__}"}

async def check_all_providers() -> list[dict[str, Any]]:
    timeout = httpx.Timeout(7.0, connect=4.0)
    limits = httpx.Limits(max_connections=8, max_keepalive_connections=4)
    async with httpx.AsyncClient(timeout=timeout, limits=limits, follow_redirects=True) as client:
        return await asyncio.gather(*(check_provider(p, client) for p in PROVIDERS))
