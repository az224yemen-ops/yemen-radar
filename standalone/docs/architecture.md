# YOSIN Ar — architecture and delivery state

## Isolation boundary

`standalone/` is a self-contained ASGI application. Runtime imports are limited to its own `app/` and `config/` tree plus declared Python packages. The 48-layer manifest was copied into `config/layers.json` as a metadata contract; it is not a set of live feeds or marker data. No old app module, old database URL, legacy secrets, or Render resource is imported or referenced by runtime code.

## Runtime layout

- `app/static/`: Arabic RTL responsive dashboard, independent `/map` and `/sources` pages, and separately gated admin shell. The map and source pages use same-origin APIs; map provider requests only start after an explicit layer toggle or refresh.
- `/countries/ye` is a first country observatory built from published geolocated events in the API's Yemen viewport. Its scope is explicitly a viewport rather than a boundary; untagged news is not assigned to the country.
- `app/api/v1.py`: health, layer/source catalogs, published-only news/events, read-only regional viewport summaries and descriptive analytics, session login, admin review/publish and audit routes, and explicit provider snapshot routes.
- `app/providers/adapters.py`: bounded, schema-checked synchronous adapters for USGS, NASA EONET, ADSB.lol, Open-Meteo, CISA KEV, GDELT, and ISS. They are called only when a user explicitly requests a provider or an admin manually imports GDELT. No startup/cron collection exists. Tests inject local `httpx.MockTransport` responses.
- `app/models.py` and `app/database.py`: SQLAlchemy models, request-scoped sessions, and a read-only database probe. Import creates an engine object but performs no connection or DDL. `/readyz` and `/api/v1/healthz` check connectivity plus tables, columns, foreign keys, unique constraints, and indexes against ORM metadata. Public APIs only select `published` records.
- `app/security.py`: salted PBKDF2-HMAC-SHA256 password hashes. Admin access checks an active signed session and `role=admin`; there is no default account. `scripts/create_admin.py` prompts locally without echoing the password.
- `scripts/init_local_schema.py`: explicit new-file SQLite initializer restricted to `standalone/instance`; it refuses production mode, non-SQLite URLs and existing/out-of-tree database files.

## Real-source boundary

A connector's code being present is not the same as its availability. USGS, EONET, ADSB.lol, Open-Meteo, CISA KEV, GDELT and public ISS position have on-demand adapters. No live-provider request was made during this local build. OpenSky and AIS require an access contract/configuration and remain unconfigured. RSS and Copernicus do not yet have application adapters. NASA GIBS imagery is offered as an attributed external map tile layer; its browser tile availability is not verified here. No source is auto-polled or represented as connected before a successful validated request.

## Editorial boundary

An administrator may manually ask GDELT for article metadata. Valid HTTPS URLs enter `review`, duplicates are skipped, and the operation is audited. Review items may be edited and then published; published items cannot be modified through the draft route. Event drafts require a HTTPS source URL and remain private until an admin publishes them. No claim is auto-created or geolocated from GDELT prose. Public news/events endpoints return only published rows.

## Deployment and database

The standalone Dockerfile starts `app.main:app`. The preview Blueprint is scoped to the `build/yosin-ar-platform` branch and `standalone/` root, uses a Free Web Service and `/readyz`, and generates session/admin secrets in Render. In preview mode, the container dispatcher preserves schema/admin initialization for the exact ephemeral SQLite file `/tmp/yosin-ar-preview.sqlite3`. For an allowlisted PostgreSQL test URL, it performs URL validation only and starts without connecting or running DDL; a separate manual schema operation is required before readiness can pass. It refuses any other URL. This preview has no production database connection and does not run seed, ingestion, or provider jobs.

Render Free storage is ephemeral: SQLite content and the preview admin account can be lost when the service redeploys, restarts, or spins down. This configuration is for an inspection demo, not durable use or sensitive information. The separate `scripts/init_postgres_schema.py` path is manual and allowlisted; it is not called by the preview app. It validates server identity and role, refuses unexpected schema objects, creates the ORM schema only on a catalog-confirmed empty test target, and accepts an existing target only if its complete schema matches. `scripts/migrate_sqlite_to_postgres.py` is a one-shot supervised copy for a verified SQLite snapshot into an exact-schema empty isolated test database. It uses a read-only SQLite source, a single PostgreSQL transaction and table locks, count and foreign-key checks, and refuses populated targets to prevent a repeated import. These scripts do not make Render's `/tmp` database available: a snapshot must come from the actual intended instance. No Render database URL was changed, and no PostgreSQL connection, DDL, or data migration was executed in this environment. No original Render service or production database is defined by this Blueprint.

## Current delivery gates

- Implemented locally: application package, RTL dashboard, five Leaflet map workspaces and attributed basemaps, 48-layer catalog, auth/session/admin overview, review/publish workflows, provider adapters and mock tests, local schema/admin scripts, Docker/Render descriptors.
- Previously tested locally: standalone unit tests (in-memory SQLite and HTTP mocks), Python compilation, and Node syntax checks. The current revision adds a preview-bootstrap test; it must be rerun in an environment with the declared Python requirements and pytest available.
- Not verified: real provider connectivity, PostgreSQL DDL/transactions, browser desktop/mobile rendering, end-to-end HTTP preview on this Windows runtime, and the Render deployment.
- Preview release remains temporary and non-durable. A durable deployment still needs a reviewed PostgreSQL initializer/migration tested against an isolated PostgreSQL database.

The initializer refuses an existing schema unless it exactly matches the current model and never upgrades a partial schema. The SQLAlchemy PostgreSQL dialect can be inspected by local tests, but no PostgreSQL server transaction has been exercised. A real isolated PostgreSQL run is still required before production use.
