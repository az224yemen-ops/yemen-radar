# رادار اليمن | YOSIN Ar — isolated preview scaffold

This folder is an independent preview package. It does **not** replace the repository's existing FastAPI monolith, production authentication, database models, or Render service.

## Run locally
From this directory:
```bash
python -m venv .venv
# activate the environment, then:
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```

## Safety boundaries
- The manifest is locked to eight categories and 48 unique layer keys.
- Provider credentials are blank by default; every layer is presented as unconfigured, not live.
- No aircraft, vessels, events, or locations are fabricated.
- The toggle endpoint intentionally returns HTTP 501 until authenticated per-user preferences are implemented.
- `app/models.py` contains preview-only Pydantic contracts, not SQLAlchemy mappings to production tables.
- No production database URL, session cookie, secrets, or migrations are imported.
- The embedded map is a public OpenStreetMap view and may require internet access.

## Build ZIP
```bash
python build_package.py
```
The ZIP is created under `dist/yosin_ar_radar_preview.zip`. Do not deploy this scaffold as the production platform.
