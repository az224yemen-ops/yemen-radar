# YOSIN Ar — Architecture Migration Plan

## Objective

Evolve the existing YOSIN Ar application toward the modular `yosin-ar/` layout without replacing the current public dashboard, changing production database contents, or weakening existing administrative controls.

This is an incremental extraction plan, not a second application. The current production backend remains the source of truth until each extracted module passes parity checks.

## Current repository baseline

- The production backend is currently concentrated in `app/main.py` (approximately 240 KB).
- The backend already contains the operational route families for dashboard/events/news/tickers, source health, aircraft, AIS, earth events, broadcasts/cameras, cyber data, source moderation, verifications, and administrative workflows.
- The live public dashboard is separately deployed from `yosin-ar-preview/index.html`.
- The public dashboard and backend must remain compatible during the migration.
- Existing database tables, rows, IDs, source blocks, audit history, and credentials are out of scope for schema changes in this migration.

## Target package layout

```text
app/
  __init__.py
  main.py                 # app factory/lifespan and router registration
  config.py               # validated environment settings
  database.py             # existing engine/session lifecycle; no implicit migrations
  models.py               # model definitions extracted with table parity
  security.py             # existing authentication/authorization helpers
  seed_layers.py          # idempotent layer catalogue; never run automatically in production
  services/
    ingestion_manager.py  # bounded ingestion orchestration and circuit breakers
    usgs_eonet.py         # earthquake and natural-event providers
    aviation.py          # OpenSky / ADS-B.lol adapters
    maritime.py          # AIS adapters and route/port separation
    space_satellites.py   # ISS/TLE/NASA GIBS metadata
    cyber_weather.py     # CISA KEV and weather adapters
    news_gdelt.py        # GDELT/RSS normalization and deduplication
  routers/
    api_v1.py             # stable public REST contract
    pages.py              # page routes
    admin.py              # protected admin routes and audit trail
  templates/
  static/
    css/yosin.css
    js/
tests/
  test_system.py
requirements.txt
.env.example
```

## Existing functionality to preserve

The first extraction must preserve these current route contracts (including response shapes and authentication requirements):

- `/api/dashboard`, `/api/events`, `/api/geojson`
- `/api/live/aircraft`, `/api/live/military`, `/api/live/aircraft/stream`
- `/api/live/ais`, `/api/live/ais/openwaters*`, `/api/live/ais/myshiptracking*`, `/ws/ais`
- `/api/live/earth-events`, `/api/live/broadcasts`, `/api/live/cameras*`, `/api/live/webcams*`
- `/api/live/cyber`, `/api/sources/health`, `/api/ingest/status`
- public news, alerts, assessments, verifications, and ticker endpoints
- admin event, ticker, source, source-block, verification, custom-event, and fact-check endpoints
- login/logout/session endpoints and developer diagnostics

## Non-negotiable safety rules

1. No destructive database migration, table recreation, bulk update, or seed execution as part of module extraction.
2. Do not change production database credentials, environment variables, or Render service configuration as part of this refactor.
3. `seed_layers.py` must be explicit, idempotent, and disabled by default in production. It must never overwrite operator-managed layer settings.
4. Read-only QA must remain read-only; dry-run ingestion must not persist events, sources, or deduplication hashes.
5. Preserve the existing source-block list and editorial review workflow.
6. Provider failures, rate limits, stale feeds, and empty responses must be represented as source health states—not fabricated records.
7. Keep the existing static dashboard and its mobile map controls intact while API modules are extracted.

## Migration sequence

### Phase 0 — Baseline and contract capture
- Inventory current routes, models, startup hooks, provider adapters, and environment variables.
- Capture representative response shapes and current test/deploy status.
- Add tests before moving implementation.

### Phase 1 — Configuration and database boundary
- Extract settings and database session creation without changing defaults or connection behavior.
- Keep all existing model declarations in place until parity tests prove the new module is equivalent.
- Verify that startup performs no schema mutation beyond the application's existing explicitly required behavior.

### Phase 2 — Security boundary
- Extract session validation, password verification, role checks, rate limiting, and safe output helpers.
- Confirm public routes remain public and every admin mutation remains protected.
- Preserve audit logging.

### Phase 3 — Provider services
- Move one provider family at a time: USGS/EONET, aviation, maritime, satellite, cyber/weather, then news.
- Provider services return normalized data and health metadata; routers retain the existing HTTP response contract.
- Add timeouts, bounded retries, and circuit breakers without multiplying provider traffic.

### Phase 4 — Routers and page composition
- Extract page, public API, and admin routes into routers.
- Register routers from the existing application entry point.
- Keep route aliases and response fields backward-compatible.

### Phase 5 — Layer catalogue and tests
- Add the 48-layer catalogue only after comparing it with the current production catalogue.
- Add idempotency and non-overwrite tests before enabling any layer initialization.
- Run system, API-contract, security, and provider-normalization tests.

### Phase 6 — Deployment
- Deploy only after local/import checks and test suite pass.
- Use a staged backend deploy and verify health, login, dashboard, events, aircraft, AIS, and source-health endpoints.
- Keep the existing public static dashboard unchanged unless a separate UI defect is demonstrated.

## Acceptance checklist

- [ ] Existing routes and response schemas remain compatible.
- [ ] Existing login/session and RBAC behavior remains intact.
- [ ] No production data or source moderation state is changed.
- [ ] No fake aircraft, vessels, events, or source health is introduced.
- [ ] Provider timeouts/rate limits produce honest degraded states.
- [ ] Dry-run QA cannot write to production tables.
- [ ] The public dashboard still loads on desktop and mobile.
- [ ] Map basemaps and layer buttons remain usable on mobile.
- [ ] Tests pass before each extraction/deployment.

## First implementation target

Start with a non-invasive extraction of configuration and database session lifecycle. Do not begin by moving the 240 KB route module wholesale, and do not introduce a parallel schema or a second production database.
