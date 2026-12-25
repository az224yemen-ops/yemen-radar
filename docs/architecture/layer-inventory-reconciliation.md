# YOSIN Ar map layer inventory — reconciliation gate

## Verified current public-client inventory

Source inspected: `app/static/index-v3.html`, `YOGI.LAYERS` declaration. The array contains **47 entries**:

```text
terrain, satellite, hotspots, conflict, bases, nuclear, gamma, radiation,
spaceports, cables, pipelines, storage, fuel, datacenters, milactivity,
ships, shipping, flights, missiles, drones, flightdelays, airemergency,
protests, ucdp, displacement, climate, weather, roads, yemenalerts,
netoutages, cyberthreats, cyberincidents, natural, fires, straits,
economy, minerals, jamming, orbital, fragility, resilience, sanctions,
industry, water, daynight, cameras, disease
```

The current client classifies `terrain` and `satellite` as base map layers. The remaining **45 entries are operational/data layers**. The client itself describes the main map as 45 data layers plus two base layers.

## Required taxonomy

The approved target contract defines 48 data-layer keys, six in each of eight categories:

- events: `yemen_governorates`, `geopolitical_incidents`, `security_deployments`, `diplomatic_missions`, `areas_of_interest`, `verified_field_reports`
- aviation: `civil_adsb`, `military_aviation_feed`, `air_corridors`, `airports_hubs`, `flight_delays_notam`, `aviation_density_grid`
- maritime: `red_sea_ais`, `bab_el_mandeb_ais`, `gulf_of_aden_ais`, `arabian_sea_gulf_ais`, `ports_terminals`, `suez_chokepoints`
- seismic: `usgs_earthquakes`, `volcanic_activity`, `tsunami_advisories`, `wildfires_thermal`, `floods_storms`, `fault_lines_ref`
- cams: `public_webcams_yemen_reg`, `port_cams_verified`, `traffic_cams_public`, `weather_cams`, `news_broadcast_nodes`, `stream_health_overlay`
- satellite: `tle_recon_sat`, `weather_sat_tracks`, `optical_imagery_index`, `sar_radar_footprints`, `ground_stations`, `orbit_coverage_belts`
- threats: `maritime_risk_zones`, `geo_alerts_feed`, `sanctions_restrictions`, `infrastructure_exposure`, `cyber_comms_advisories`, `escalation_heatmap`
- markets: `oil_terminals_ref`, `lng_pipelines_ref`, `refineries_hubs`, `bunker_fuel_ports`, `freight_route_indices`, `commodity_nodes`

## Reconciliation result

This is **not a rename-only migration**:

1. The current public map has 45 data layers, while the target taxonomy requires 48 data layers.
2. Several current layers are broad or combined (for example `ships`, `shipping`, `flights`, `natural`, `weather`, and `cameras`); the target separates them by geography, sensor, or validation status.
3. Similar names do not prove equivalent data contracts. For example, `flights` does not by itself prove ADS-B coverage, and `cameras` does not prove that a stream is public, official, or currently playable.
4. A target entry must remain visible as `unconfigured` until a real provider, coverage boundary, update timestamp, and validation rule are available.

## Safe implementation rule

Keep all existing 47 client IDs and their current behavior intact while adding a separate, explicit mapping table. Each target key must record one of:

- `mapped`: an evidenced existing source and behavior, with its legacy ID recorded;
- `split_required`: a broad legacy layer needs separate providers/filters before it can satisfy the target contract;
- `unconfigured`: no verified source/coverage is currently wired.

Do not silently duplicate one legacy feed across multiple target layers, claim all 48 are live, delete existing IDs, or change the public UI to match the manifest until the mapping is reviewed and tested. Base map styles remain a separate control group, not counted as data layers.

## Current status

Inventory count is verified from the checked-in public HTML. Provider-by-provider equivalence and the final target mapping remain open work; no layer manifest or runtime toggle endpoint has been enabled by this change.
