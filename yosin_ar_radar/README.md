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
