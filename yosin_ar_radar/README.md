# رادار اليمن | YOSIN Ar — isolated 48-layer preview

This folder is an independent preview package. It does **not** replace the repository's existing FastAPI monolith, production authentication, database models, or Render service.

## Run locally

```bash
python -m venv .venv
# activate the environment, then:
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```

## Layer catalog and source registry

- The manifest remains locked to the exact eight categories and 48 unique layer keys.
- `GET /api/v1/maps/layers` returns each layer's source disposition and a plain-language explanation.
- `GET /api/v1/maps/sources` lists public providers, credential-gated providers, and layer bindings without contacting providers.
- `GET /api/v1/maps/sources/check` performs bounded, read-only endpoint reachability checks (7-second request timeout; at most eight concurrent connections).
- `GET /api/v1/maps/layers/usgs_earthquakes/data` returns normalized USGS GeoJSON.
- `GET /api/v1/maps/layers/civil_adsb/data?lat=15&lon=48&radius=250` returns normalized ADS-B positions for a validated geographic query; radius is limited to 10–250 NM.
- The Leaflet map can request these two data layers on demand. Unsupported layers return HTTP 409 instead of placeholder features.
- `GET /api/v1/maps/intel/news?scope=yemen&limit=30` queries GDELT DOC 2.0 for the last 24 hours. Supported scopes are `yemen`, `red_sea`, and `middle_east`; results are deduplicated by URL and explicitly marked unverified and not geocoded. They are never plotted as event points.
- The map can display NASA GIBS VIIRS SNPP true-colour imagery as a date-selected raster overlay. The selected date is shown to the user; imagery availability and latency vary, and tile errors are surfaced rather than replaced with simulated imagery.
- The four regional AIS keys (`red_sea_ais`, `bab_el_mandeb_ais`, `gulf_of_aden_ais`, `arabian_sea_gulf_ais`) use the documented anonymous Open Waters `/v1/vessels` GeoJSON snapshot with bounded boxes no larger than 100 square degrees and `max_age=30m`. Every vessel retains MMSI, `seen`, source, station, and attribution; stale/positionless records are not plotted as current positions.
- A reachable endpoint is **not** equivalent to verified live layer data. The check response always sets `live_data_confirmed: false`; actual ingestion, parsing, geolocation, timestamps, provenance, and quality validation are separate work.
- Open providers listed for reachability checks include OSM, Esri World Imagery, GDELT DOC 2.0, USGS GeoJSON, NASA GIBS, CelesTrak GP/TLE, and ADSB.lol.
- ACLED, NASA FIRMS, Copernicus Data Space, and OpenWaters remain credential- or integration-gated. No secrets are included.
- Layer dispositions such as `reference_only`, `editorial_only`, `derived_pending`, and `not_integrated` are intentional; unsupported feeds are not fabricated.

## Safety boundaries

- No aircraft, vessels, events, camera streams, or locations are fabricated.
- No provider check writes to a database or changes layer activation.
- The toggle endpoint intentionally returns HTTP 501 until authenticated per-user preferences are implemented.
- `app/models.py` contains preview-only Pydantic contracts, not SQLAlchemy mappings to production tables.
- No production database URL, session cookie, secrets, or migrations are imported.
- The embedded OpenStreetMap view requires internet access.
- Do not deploy this scaffold as the production platform.
