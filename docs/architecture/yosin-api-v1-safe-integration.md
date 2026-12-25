# YOSIN Ar API v1 — Safe integration notes

## Scope of this branch

This branch is based directly on `main`. It adds compatibility adapters over existing services without replacing the current public page, administration page, legacy API routes, database schema, or production records.

## Endpoints

| Endpoint | Access | Contract |
|---|---|---|
| `GET /api/v1/dashboard/summary` | Public | UTC generation time and database-backed event, published-news, active-alert and source counts. |
| `GET /api/v1/events` | Public | Existing event visibility rules; optional query/category/region and bounded limit. |
| `GET /api/v1/news` | Public | Existing editorial publisher; approved + published records only. |
| `GET /api/v1/maps/layers` | Public | Locked 48-entry catalog; all entries explicitly remain unconfigured/not connected. |
| `POST /api/v1/maps/layers/{layer_key}/toggle` | Admin | Stores a signed-cookie preference only; rejects unknown providers or missing credentials and never claims activation. |
| `POST /api/v1/maps/layers/reset` | Admin | Clears the signed layer preference cookie and restores manifest defaults. |
| `GET /api/v1/tracks/aviation` | Public | Adapter over the existing ADS-B/OpenSky service; preserves provider status and source metadata. |
| `GET /api/v1/tracks/maritime` | Public | Adapter over the existing regional Open Waters AIS service; preserves stale/partial state and region metadata. |
| `GET /api/v1/cameras` | Public | Adapter over the existing OpenEye public camera catalog. |
| `GET /api/v1/markets` | Public | Returns existing active market ticker records from the database. |
| `POST /api/v1/ingest/run?source=rss\|gdelt\|usgs` | Admin | Delegates to existing ingestion handlers, retaining their rate limits, deduplication and source controls. |
| `POST /api/v1/admin/news/{event_id}/transition` | Admin | Delegates to the established editorial review workflow and its publication checks. |

The adapters reuse existing fetchers and policy functions. They do not create a second ingestion pipeline or fabricate provider records.

## Safety decisions

- No production database migration or data write was introduced by this branch.
- The locked 48-layer manifest is validated at application startup; malformed or missing configuration fails closed.
- No source is marked connected merely because it is listed.
- No aircraft, vessel, camera, satellite, or event coordinates are synthesized.
- News publication continues to use the existing editorial approval gate.
- Event visibility continues to use the existing custom-event publication rules.
- Legacy signed `yr_session` authentication remains in place.
- Layer preferences use a separately signed, short-lived cookie; the reset and toggle endpoints are same-origin checked.
- Ingestion and editorial transitions require the existing admin session.

## Layer inventory gate

The requested 48-layer taxonomy is represented by `config/map_layers_48.json` and validated by `app/maps/layer_guard.py`. It is not yet wired as a one-to-one replacement for the legacy map client. The current public client identifies 47 legacy IDs with a different naming scheme. A manifest is not proof of live integration. Each requested layer still needs an explicit provider/source mapping or a documented `unconfigured` state. Do not silently rename legacy IDs or activate all layers.

## Deliberately deferred

- `PATCH /api/v1/admin/sources/{id}/health` is not implemented yet. The current source-health registry is process-local and the `Source` table has no durable health fields. Adding a write endpoint without a persistent model would imply durability that does not exist.
- The browser layer manager is not connected to the new taxonomy yet; the legacy 47-ID map client remains unchanged until the reconciliation table is approved.
- No production deployment was performed.

## Validation status

The SQLite contract suite now covers publication visibility, event visibility, locked layer inventory, provider/key activation guards, reset-cookie behavior, aviation/maritime/camera/market adapters, admin-only ingestion, and editorial transition. The latest GitHub Actions result for the newest commits has not yet been confirmed. Do not merge or deploy until CI and runtime checks pass.

Before merge/deploy:
1. Run `python -m unittest discover -s tests -v` on Python 3.12.
2. Run the repository's existing syntax checks.
3. Review the explicit 47-to-48 layer reconciliation.
4. Verify browser behavior and mobile widths.
5. Confirm Render health and source provider behavior without writing to production data.
