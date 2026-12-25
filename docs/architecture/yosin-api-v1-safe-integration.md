# YOSIN Ar API v1 — Safe integration notes

## Scope of this branch

This branch is based directly on `main`. It adds read-only compatibility endpoints without replacing the current public page, administration page, legacy API routes, database schema, or production records.

## Endpoints added

| Endpoint | Access | Contract |
|---|---|---|
| `GET /api/v1/dashboard/summary` | Public | UTC generation time and database-backed counts for events, approved/published news, unacknowledged alerts, and registered sources. |
| `GET /api/v1/events` | Public | Existing event visibility rules, with optional `q`, `category`, `region`, and bounded `limit`. |
| `GET /api/v1/news` | Public | Delegates to the existing editorial publisher; only `workflow_status=approved` and `ticker_status=published` records are returned. Arabic remains the default language. |

All three endpoints are additive. Existing endpoints remain available to the current UI and administration tools.

## Safety decisions

- No production database migration or data write was introduced.
- No source is marked connected merely because it is listed.
- No aircraft, vessel, camera, satellite, or event coordinates are synthesized.
- News publication continues to use the existing editorial approval gate.
- Event visibility continues to use the existing custom-event publication rules.
- Legacy session signing and admin authentication are unchanged.

## Layer inventory gate

The requested 48-layer taxonomy is not yet wired to the live map. The current public client identifies 47 legacy layer IDs, with a different naming scheme from the requested taxonomy. A manifest must not be treated as proof of live integration. Before enabling a 48-layer endpoint or changing the map client, each requested layer needs an explicit mapping to an existing layer/source or a documented `unconfigured` state. The baseline must remain independent and deletion/category changes must be auditable.

## Validation still required before merge/deploy

1. Run the repository's Python test suite and an isolated SQLite API contract test.
2. Verify that `/api/v1/news` never returns review/preliminary/hidden records.
3. Verify event filters and the 200-item hard limit.
4. Confirm the current 47 client IDs against the approved 48-layer mapping.
5. Test the deployed service and mobile widths before merging to `main`.

This branch is not a production deployment.