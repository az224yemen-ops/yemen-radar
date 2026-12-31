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

## PostgreSQL schema gate and supervised SQLite copy

The preview continues to use its existing SQLite configuration. `scripts/prepare_preview_database.py` preserves the exact SQLite bootstrap path. If a future preview process is configured with one of the strictly allowlisted PostgreSQL test URLs, the wrapper only validates the URL and starts the app; it does not connect to PostgreSQL or run DDL. The health check will remain unready until an operator has separately run the guarded initializer. PostgreSQL is an opt-in, manually operated path: application import, startup, and health checks never initialize or migrate PostgreSQL.

`python scripts/init_postgres_schema.py` accepts only an explicitly named target: local `yosin_ar_schema_test` on loopback port `5433`, or the separately named `yosin_ar_test_db` on a Render PostgreSQL host. Put its URL in `YOSIN_PG_SCHEMA_URL` (the script also accepts `DATABASE_URL` only when that URL passes the same strict target allowlist). It verifies the connected database and role, rejects elevated roles, and inventories schemas, tables, views, sequences, enums, and domains before any DDL. A completely empty database can receive the current ORM schema in one transaction. An existing database is accepted read-only only when its tables, columns, types, nullability, primary/foreign/unique/check constraints, and indexes match exactly. Partial or unexpected schemas are refused; this script is not a migration engine and does not alter them. It creates no database or role.

The one-shot copy tool is `python scripts/migrate_sqlite_to_postgres.py`. It requires `YOSIN_SOURCE_SQLITE_PATH` to point to an actual operator-provided snapshot file and `YOSIN_PG_TARGET_DATABASE_URL` to name one of the same isolated test targets. The SQLite file is opened read-only and checked for integrity, foreign-key consistency, exact application columns/types/keys/indexes, and row counts. It supports the current seven-table schema and the known legacy four-table shape (`users`, `events`, `news_items`, and `audit_entries`) only; the three later settings/status tables are counted as zero when absent. Unknown or missing core tables are refused. Empty snapshots are refused because they cannot provide an observable duplicate-prevention marker. The PostgreSQL target must already have the exact current schema and zero rows in every application table. The copy is one transaction under table locks; it compares source/inserted/final counts, checks foreign-key relationships, and resets generated sequences. Any failure rolls back. A second run against a populated target is refused. The source file is never modified.

Example commands (set URLs through a protected process environment; never paste credentials into shell history, docs, or logs):

```powershell
$env:YOSIN_PG_SCHEMA_URL = '<protected URL for an approved isolated test database>'
python scripts/init_postgres_schema.py
$env:YOSIN_SOURCE_SQLITE_PATH = '<path to a verified SQLite snapshot file>'
$env:YOSIN_PG_TARGET_DATABASE_URL = '<protected URL for the same isolated target>'
python scripts/migrate_sqlite_to_postgres.py
```

Do not point the application service at PostgreSQL or change Render `DATABASE_URL` based on this code review. The SQLite file in a local checkout is not evidence about Render's `/tmp/yosin-ar-preview.sqlite3`; any snapshot must be obtained from the intended instance through a separately authorized, secure operation. PostgreSQL initialization and data migration have not been executed in this environment because no isolated PostgreSQL connection was authorized or available. The application health probe remains read-only and reports schema readiness; it does not create or upgrade tables.
