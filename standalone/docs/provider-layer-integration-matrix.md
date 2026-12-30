# YOSIN Ar provider and layer integration matrix

This matrix describes the current code in `standalone/`. “Adapter exists” means the
server has a parser and an allow-listed request path. It does not mean a provider
was reached during this session. “Layer binding” means the adapter is explicitly
mapped to a layer and the frontend knows which map overlays receive its records.

## Status contract

| Field | Meaning |
|---|---|
| `adapter_available` | A server adapter is registered. This is independent of administrator enablement. |
| `enabled` | The layer's stored/default switch is on and its provider has not been disabled by an administrator. |
| `connection_state` | `not_connected`, `available_on_demand`, `not_verified_in_process`, `stale`, `disabled_by_admin`, or the latest provider result state. |
| `health` | `unconfigured` before a provider result; afterward, the last stored result state. A stale result remains visible as historical health while `connection_state` becomes `stale`. |
| `is_live` on a source | True only for a successful, fresh response with usable records in the current process. A valid empty response is `connection_state=connected_empty`; it records a successful check but keeps `is_live=false`. |
| `is_live` on a map layer | True only when the provider result is fresh, belongs to the same check recorded in the database, and the current process has at least one coordinate-valid record. This does not claim the browser rendered a marker. |
| `last_checked_at`, `last_success_at`, `record_count` | Check timestamps and normalized record count from the latest persisted provider check; `record_count` is not a plotted-marker count. |
| `received_count`, `valid_count`, `invalid_count`, `duplicate_count`, `latency_ms` | Details of the latest explicit request held in process memory. They are not database columns and return as unknown after process restart until another request. |
| `geographic_record_count` | Count of validated point records and supported GeoJSON geometries in the current process's latest provider result. It is `null` after process restart until a new result is fetched. |

Freshness windows describe the age of the *provider check*, not the underlying
event timestamps: USGS 10 minutes; EONET and EONET wildfires 30 minutes; ADSB.lol
3 minutes; Open-Meteo 15 minutes; CISA KEV 6 hours; GDELT 15 minutes; ISS 2
minutes; CelesTrak TLE 6 hours; RSS 30 minutes. A window does not make a source
live by itself; a successful check is still required.

## All 48 configured layers

| # | Layer | Manifest source label | Adapter binding | Current API/data/map status | Requirement or missing work |
|---:|---|---|---|---|---|
| 1 | `yemen_governorates` | `geo_admin_yemen` | None | Manifest only; no API data binding or rendered boundary data | Obtain and validate an authoritative boundary source and add a versioned geometry contract. |
| 2 | `geopolitical_incidents` | `gdelt_events` | None | GDELT adapter is not bound; articles have no coordinates | Add source attribution, geocoding only from verified source coordinates, and review workflow before map display. |
| 3 | `security_deployments` | `rss_security` | None | RSS adapter is not bound; no configured feeds in source code | Operator must configure approved HTTPS feed URLs; verify provenance and coordinates before mapping. |
| 4 | `diplomatic_missions` | `gdelt_diplomacy` | None | No data binding | A defined, sourced diplomatic dataset and geospatial contract are missing. |
| 5 | `areas_of_interest` | `aoi_registry` | None | No data binding | A reviewed AOI registry and provenance are missing. |
| 6 | `verified_field_reports` | `editorial_feed` | None | No data binding | Needs authenticated editorial records and a publication/review contract. |
| 7 | `civil_adsb` | `adsb_civil` | `adsb_lol` | Bound; response records can carry `lat/lon`; map renderer consumes valid points | Public endpoint, but live response and actual rendered counts were not tested here. Aircraft class is not inferred. |
| 8 | `military_aviation_feed` | `adsb_mil` | None | No binding; ADSB records are not classified as military | Requires an authoritative, permitted military-aviation source; do not infer from callsign or aircraft type. |
| 9 | `air_corridors` | `airspace_ref` | None | No data binding | A licensed/authoritative route geometry source is missing. |
| 10 | `airports_hubs` | `airports_open` | None | No data binding | Add a sourced airport dataset and coordinate validation. |
| 11 | `flight_delays_notam` | `notam_public` | None | No data binding | Requires a suitable NOTAM/delay feed and operational access terms. |
| 12 | `aviation_density_grid` | `adsb_agg` | None | No binding or aggregation pipeline | Requires time-windowed flight data and an explicit aggregation contract. |
| 13 | `red_sea_ais` | `ais_red_sea` | None | No AIS adapter | Provider agreement/API credentials and permitted coverage are missing. |
| 14 | `bab_el_mandeb_ais` | `ais_mandeb` | None | No AIS adapter | Provider agreement/API credentials and permitted coverage are missing. |
| 15 | `gulf_of_aden_ais` | `ais_gulf_aden` | None | No AIS adapter | Provider agreement/API credentials and permitted coverage are missing. |
| 16 | `arabian_sea_gulf_ais` | `ais_arabian_sea` | None | No AIS adapter | Provider agreement/API credentials and permitted coverage are missing. |
| 17 | `ports_terminals` | None | None | No data binding | Needs authoritative port/terminal locations and source attribution. |
| 18 | `suez_chokepoints` | None | None | No data binding | Needs a reviewed chokepoint geometry/reference dataset. |
| 19 | `usgs_earthquakes` | `usgs` | `usgs` | Bound; GeoJSON coordinates convert to Leaflet latitude/longitude | Public feed; live call and browser rendering were not tested here. |
| 20 | `volcanic_activity` | None | None | No data binding | Needs a suitable volcanic activity source and event classification. |
| 21 | `tsunami_advisories` | None | None | No data binding | Needs an authoritative tsunami bulletin source. |
| 22 | `wildfires_thermal` | NASA EONET wildfires | `nasa_eonet_wildfires` | Bound; EONET event geometry can become a Leaflet point | Public endpoint; live response and visible marker were not tested here. |
| 23 | `floods_storms` | None | None | No data binding | Open-Meteo provides current conditions, not a verified flood/storm event feed for this layer. |
| 24 | `fault_lines_ref` | None | None | No data binding | Needs sourced geological fault geometries. |
| 25 | `public_webcams_yemen_reg` | None | None | No camera source or map binding | Requires public, permitted camera inventory and availability checks. |
| 26 | `port_cams_verified` | None | None | No camera source or map binding | Requires verified port camera locations and permission. |
| 27 | `traffic_cams_public` | None | None | No camera source or map binding | Requires an approved public camera inventory. |
| 28 | `weather_cams` | None | None | No camera source or map binding | Requires a source with camera locations and access rights. |
| 29 | `news_broadcast_nodes` | None | None | No data binding | Requires verified broadcaster locations and source records. |
| 30 | `stream_health_overlay` | None | None | No stream inventory or health monitor | Requires a real stream registry and checks; no synthetic status. |
| 31 | `tle_recon_sat` | None | CelesTrak adapter exists, but no layer binding | TLE text is parsed; no coordinates are computed or displayed | Add validated orbital propagation and an approved update policy before mapping positions. |
| 32 | `weather_sat_tracks` | None | None | No data binding | Open-Meteo is not a satellite-track source; no orbit positions are produced. |
| 33 | `optical_imagery_index` | None | None | No data binding | NASA GIBS has no adapter in this build; imagery catalogue integration is missing. |
| 34 | `sar_radar_footprints` | None | None | No data binding | Requires an imagery/scene catalogue with footprint geometries and access rules. |
| 35 | `ground_stations` | None | None | No data binding | Needs a sourced ground-station inventory. |
| 36 | `orbit_coverage_belts` | None | None | No data binding | Requires orbit calculations and defined coverage semantics. |
| 37 | `maritime_risk_zones` | None | None | No data binding | Needs sourced, versioned risk-zone geometry and transparent methodology. |
| 38 | `geo_alerts_feed` | None | NASA EONET adapter exists but is not bound | EONET coordinates are parsed, but no layer binding exists | Define which event categories belong here and bind only after classification tests. |
| 39 | `sanctions_restrictions` | None | None | No data binding | Needs an official sanctions list, jurisdiction, update and entity-resolution policy. |
| 40 | `infrastructure_exposure` | None | None | No data binding | Needs sourced infrastructure locations and an explainable exposure method. |
| 41 | `cyber_comms_advisories` | None | CISA KEV adapter exists but is not bound | CISA records are advisories, not geolocated incidents | Can feed an advisory panel; do not map without source-backed location. |
| 42 | `escalation_heatmap` | None | None | No data binding | Requires documented, reviewable inputs and a non-invented scoring method. |
| 43 | `oil_terminals_ref` | None | None | No data binding | Needs sourced terminal locations and provenance. |
| 44 | `lng_pipelines_ref` | None | None | No data binding | Needs sourced pipeline geometry and provenance. |
| 45 | `refineries_hubs` | None | None | No data binding | Needs a verified refinery/hub inventory. |
| 46 | `bunker_fuel_ports` | None | None | No data binding | Needs sourced bunker-fuel port data. |
| 47 | `freight_route_indices` | None | None | No data binding | Needs a real route dataset and documented index calculation. |
| 48 | `commodity_nodes` | None | None | No data binding | Needs sourced commodity-node data and update provenance. |

## Adapter contracts

All direct snapshots use `GET /api/v1/providers/{provider_id}/snapshot` and run
only when explicitly requested. Provider status is stored after a result; it is
not a background poll. GDELT and RSS also have administrator-only import routes
that put candidate news into review rather than public publication.

| Adapter | Upstream request / response contract in code | Auth/configuration | Geographic result and current binding |
|---|---|---|---|
| `usgs` | USGS all-day GeoJSON `features` → records with magnitude, place, time, URL and point | Public; no key | Geographic; bound to `usgs_earthquakes` |
| `nasa_eonet` | EONET `/api/v3/events` `events[]` and latest `geometry[]` | Public; no key | Can carry points; no layer binding |
| `nasa_eonet_wildfires` | Same endpoint with `category=wildfires` | Public; no key | Can carry points; bound to `wildfires_thermal` |
| `adsb_lol` | ADSB.lol regional `ac[]` with `lat/lon` | Public endpoint; no key in code | Geographic when valid coordinates exist; bound to `civil_adsb` |
| `open_meteo` | `/v1/forecast` `current` response | Public; no key | Returns one observation with coordinates; no layer binding |
| `cisa_kev` | CISA JSON `vulnerabilities[]` | Public; no key | Non-geographic advisories; no map binding |
| `gdelt` | GDELT DOC API `articles[]` | Public; no key | Articles have no coordinates in this adapter; no map binding |
| `iss` | Where the ISS is JSON position | Public; no key | Geographic; no layer binding |
| `celestrak_tle` | CelesTrak station TLE text records, validated as triplets and checksums | Public; no key | No coordinates until orbital propagation; no layer binding |
| `rss` | Configured RSS/Atom feed documents | Requires operator `RSS_FEED_URLS` with approved HTTPS URLs | Article records have no inferred coordinates; no map binding |

## Evidence boundaries

The user supplied preview evidence: HTTP 200 for `/`, `/readyz`, `/api/v1/layers`,
`/api/v1/sources`, and `/api/v1/events`; 48 layers; 45 layer bindings unavailable;
three marked available; and zero published events. This is user-provided remote
evidence, not a request executed by this workspace. No provider snapshot result
or actual tile/marker screenshot was supplied. Local parser tests use mocks and
are not counted as live-source evidence. Local edits to API/status behavior have
not been deployed to Render.
