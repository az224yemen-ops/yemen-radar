# Local operator guide

## Windows setup

1. Open PowerShell and `cd` into the `standalone` directory. This is required because the repository also has an older `app` package in its root.
2. Create and activate a Python 3.12 virtual environment inside `standalone/.venv`.
3. Install `requirements.txt` in that environment.
4. Set `ENVIRONMENT=development`, a local `DATABASE_URL` pointing to a new SQLite file under `standalone/instance`, and a local `SECRET_KEY` of 32+ characters. Do not copy production settings.
5. Run `python scripts/init_local_schema.py`. It refuses an existing SQLite file and any non-SQLite/out-of-tree URL.
6. Run `python scripts/create_admin.py`. Username is typed; the password is read without echo and must be at least 12 characters.
7. Run `python -m uvicorn app.main:app --host 127.0.0.1 --port 10000`.
8. Open `/` and `/admin`. A browser connected to the internet can fetch attributed map tiles and Leaflet. Click a provider request or an enabled layer to request a source; no source is polled at startup.
9. Open `/docs` for the locally generated OpenAPI UI. `/healthz` is process liveness. `/readyz` and `/api/v1/healthz` make a read-only `SELECT 1` and compare the existing database tables, columns, foreign keys, unique constraints, and indexes with the SQLAlchemy metadata. They never create or migrate schema; an incomplete schema returns `503`.

## Mobile use

Open the same local or independently deployed URL from a phone browser on a network that can reach the service. The UI is RTL and responsive. Localhost on the phone refers to the phone, not the development PC, so a PC-hosted preview needs a deliberate private network/tunnel setup; do not expose it publicly without a separate security review.

## Administration

There is no demo account. Bootstrap the first account with the CLI script. Admin-only routes require an active account and role `admin`. Manual GDELT import creates review items only. Review/edit first, then press publish. Events likewise begin as drafts. Public news/events routes return only published records. Every edit/import/publish action writes an audit record. User lifecycle and role editing are not yet exposed in the UI; use a reviewed operational process.

## Independent temporary Render preview

The preview Blueprint uses only the `build/yosin-ar-platform` branch and `standalone/` root. It requests a Free Web Service, serves `/readyz` as the health check, and enables deploys for commits on that branch. In `ENVIRONMENT=preview`, container startup runs `scripts/init_preview_schema.py` against exactly `sqlite:////tmp/yosin-ar-preview.sqlite3`; it refuses production mode, any other URL, unexpected tables/views, or an unsafe existing administrator identity. It creates the schema and first admin in that isolated file. No Render database or production resource is part of this preview.

Source and layer control rows are part of the preview SQLite schema. Admin controls only gate the two currently bound map layers (`usgs_earthquakes` and `civil_adsb`) and existing direct adapters. The other layer definitions remain disabled because they have no verified provider binding. RSS requires an explicit `RSS_FEED_URLS` JSON array containing at most five public HTTPS feed URLs and is imported manually into review. There is no reliable periodic scheduler on this Free web-service setup; the service can sleep and local SQLite is ephemeral, so the preview does not promise scheduled collection or durable monitoring.

Render's free web filesystem is ephemeral. Data and the admin account may disappear after a redeploy, restart, or idle spin-down. Do not put real or sensitive data in the preview. Render generates `SECRET_KEY` and `PREVIEW_ADMIN_PASSWORD`; the password is never placed in Git or printed by the bootstrap. The username is `yosin-preview-admin`. Retrieve the generated value from the new service's environment settings and store it in a password manager. This does not constitute durable PostgreSQL support; the separate PostgreSQL initializer below still requires a real isolated PostgreSQL test.

## PostgreSQL test schema gate

`python scripts/init_postgres_test_schema.py` is a separate one-shot initializer. It requires `YOSIN_TEST_DATABASE_URL`, accepts only PostgreSQL on `localhost`, `127.0.0.1`, or `::1`, and requires database name `yosin_ar_schema_test`. It refuses a role with superuser, CREATEDB, CREATEROLE, REPLICATION, or BYPASSRLS privileges (including via role membership), and any existing tables, views, materialized views, foreign tables, or sequences in `public`. It performs identity checks and `Base.metadata.create_all()` in one transaction, verifies table/column sets, and disposes the engine. It never creates a database or role. Do not run it until an independently authorized local empty test database and least-privilege role are available. This gate has not been executed against PostgreSQL in this environment.
User roles are now exposed as admin, reviewer, analyst, or viewer. Admins may create accounts, change roles, and deactivate accounts. Reviewers can handle editorial/event review but cannot manage users or read the audit UI. The API blocks self-demotion/deactivation and blocks deactivating the final active admin. Passwords are hashed before insert and never returned; re-run the test suite after role-policy changes.
The PostgreSQL initializer also requires port `5433`, matching the isolated test-cluster plan and refusing the existing `5432` service. A local host and name alone are not enough to call a database isolated; do not use a tunnel/forward to any shared or production cluster.
