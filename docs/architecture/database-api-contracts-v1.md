# YOSIN Ar — Database & REST API Contract v1

**Target branch:** `preview/yosin-local-safe`  
**Status:** design baseline; additive-only; not applied to production.

## 1. Non-negotiable migration rules

1. Keep the existing operational tables and their data. The current application already defines `events`, `sources`, `event_sources`, `source_blocks`, `verifications`, `fact_check_revisions`, `alerts`, `assessments`, `monitor_sources`, `audit`, `ticker_items`, `ticker_settings`, and `ticker_automation_settings`.
2. Do not create parallel `news_items` or `geo_events` tables. Editorial news remains in `events`; verified reports remain in `verifications`; geospatial event records remain in `events` until a measured requirement justifies a separate telemetry store.
3. Do not run `drop_all`, rename/drop columns, truncate tables, or change production database URLs as part of this work.
4. New schema changes must be additive, idempotent, reviewed, and tested against an isolated SQLite database first. PostgreSQL compatibility is mandatory.
5. Do not store API key values, passwords, session tokens, or full connection strings in source rows, audit details, logs, or API responses.

## 2. Canonical data model

| Domain | Canonical existing table | Contract |
|---|---|---|
| Incoming/editorial events | `events` | One record per accepted event/article; workflow fields are authoritative |
| Event provenance | `event_sources` | One-to-many source evidence; preserve source URLs and publisher URLs |
| Source directory | `sources` | Existing editorial/source catalogue; do not duplicate as `data_sources` |
| Ingestion exclusions | `source_blocks` | Existing blocked-domain/source rules; preserve current rows |
| Verification dossiers | `verifications` | Claim, verdict, evidence, methodology, publication state |
| Verification history | `fact_check_revisions` | Immutable snapshots of dossier revisions |
| Alerts | `alerts` | Operational alerts and acknowledgement state |
| Assessments | `assessments` | Analyst assessments with evidence, sources and expiry |
| Public monitor catalogue | `monitor_sources` | Public camera/broadcast/monitor catalogue; not the ingestion source registry |
| Audit | `audit` | Existing audit stream; future structured audit fields should be additive |
| Tickers | `ticker_items`, `ticker_settings`, `ticker_automation_settings` | Existing channel and automation model |

### Event workflow

Allowed editorial states (API values): `ingested`, `triaged`, `verified`, `in_review`, `approved`, `published`, `rejected`.

Compatibility mapping to the currently deployed fields must be explicit; do not silently rewrite existing Arabic values or `workflow_status` values. Public publication is permitted only when the current publication gate is satisfied: `workflow_status = approved` and `ticker_status = published`. Preliminary ticker publication remains a separately identified, explicitly permitted state and must never be represented as confirmed.

### Deduplication

Use a deterministic SHA-256 fingerprint computed in application code from normalized canonical URL, normalized title, and normalized topic. Store it in a new nullable `dedup_key` column on `events` only after a backfill/dry-run proves collision behavior. Add a unique index only after duplicate rows have been reconciled. Keep URL-only and title/topic similarity checks as secondary detection; never delete existing rows automatically.

### Source health

Do not overload `sources.reliability` with live connectivity state. Add a separate append-only `source_health_checks` table in a later migration:

- `id` integer primary key
- `source_id` nullable FK to `sources.id`
- `source_code` varchar(80), stable machine identifier
- `status` varchar(12): `green`, `yellow`, `red`
- `checked_at` timestamp
- `last_success_at` nullable timestamp
- `latency_ms` nullable integer
- `records_seen` integer default 0
- `error_code` nullable varchar(80)
- `error_summary` nullable varchar(500), sanitized

The latest check determines the displayed health. Green means a recent successful fetch with usable records; yellow means partial, stale, rate-limited, or successful but empty where records are expected; red means a confirmed connection/HTTP/parse failure. Never mark a source green merely because its URL is configured.

### Frozen map-layer catalogue

The latest implementation brief says 48 layers, while the repository's approved `YOGI.LAYERS` inventory contains **47 unique entries** (counted by `id` in both `index-v2.html` and `index-v3.html`). Earlier approval records also identify that same 47-entry array as the complete approved inventory. This is a specification conflict and a release blocker: preserve all 47 existing IDs/names/sources unchanged, do not invent a 48th entry, and do not remove or rename anything. Before claiming 48, obtain the exact approved 48th layer definition and reconcile it against desktop/mobile/admin clients. Then freeze the agreed inventory in a version-controlled manifest (for example `app/maps/layers.v1.json`). Each entry requires: `key`, `title_ar`, `title_en`, `category`, `source_code`, `default_enabled`, `refresh_sec`, and `data_kind`. The manifest must contain exactly 48 unique keys and pass validation at application startup. A change to count, key, source binding, or data kind requires a documented version change and review. Runtime user visibility preferences are separate from this immutable catalogue.

## 3. SQLAlchemy portability requirements

- Continue using the existing declarative `Base` until a dedicated refactor is approved; do not create a second metadata registry.
- Prefer `String`/VARCHAR state fields with application-level validation over native database ENUMs for SQLite/PostgreSQL parity.
- Use `DateTime(timezone=True)` for newly introduced timestamps and UTC-aware values. Existing legacy string timestamp columns remain unchanged until a separately tested migration.
- Use SQLAlchemy `JSON` only where both dialects are tested; use the existing JSON text convention where compatibility with current code requires it.
- Use named indexes and constraints. Nullable external IDs must not be treated as globally unique unless the source identifier is also part of the key.
- Avoid `datetime.utcnow` for new code; use an aware UTC clock.
- Validate coordinates at the API boundary: latitude [-90, 90], longitude [-180, 180], reject NaN/infinity. Preserve the current storage format until a migration is approved.

## 4. REST API contract

All paths are under `/api`. JSON responses use UTF-8. Timestamps are ISO-8601 UTC strings. Pagination for new collection endpoints uses `limit` (1–100) and opaque `cursor`; do not introduce unbounded reads.

### Existing contracts to preserve

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/api/dashboard` | public | Counts and latest events |
| GET | `/api/events` | public | Event feed/search |
| GET | `/api/public/news` | public | Approved and published news |
| GET | `/api/public/alerts` | public | Unacknowledged public alerts |
| GET | `/api/public/sources` | public | Public source directory |
| GET | `/api/public/monitor-sources` | public | Active monitor catalogue |
| GET | `/api/public/verifications` | public | Published verification dossiers |
| GET | `/api/ticker/settings` | public | Public ticker configuration |
| GET/PUT | `/api/admin/ticker/settings` | admin session | Read/update ticker settings |
| POST | `/api/login` | public, credentialed | Create admin session |
| POST | `/api/logout` | admin session | Revoke admin session |
| GET | `/api/me` | admin session | Current admin identity |

Existing response shapes and field names must remain backward-compatible unless a versioned endpoint is introduced.

### Additive v1 endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/api/v1/health` | public | API status, build version, database reachability; no secrets |
| GET | `/api/v1/layers` | public | Return the validated 48-layer manifest and its version |
| GET | `/api/v1/sources/health` | public | Latest sanitized health per source |
| GET | `/api/v1/sources/health/{source_code}` | public | Health history for one source |
| POST | `/api/v1/admin/events/{event_id}/transition` | admin session | Validated editorial state transition |
| GET | `/api/v1/admin/audit` | admin session | Paginated audit records; sensitive fields redacted |

Do not expose a public endpoint to create, approve, publish, block, or delete editorial records. Those operations require the authenticated admin session and must emit an audit record.

### Editorial transition request

```json
{
  "to_status": "approved",
  "reason": "مصدر أولي تمت مراجعته ومطابقة تفاصيله",
  "expected_updated_at": "2026-12-25T02:00:00Z"
}
```

Rules:
- Reject unknown states with HTTP 422.
- Reject invalid transitions with HTTP 409.
- Require a non-empty reason for approval, publication, rejection, or reversal.
- Prevent publication unless verification/review requirements are satisfied.
- Use optimistic concurrency (`expected_updated_at`) to avoid overwriting another administrator's review.
- Write the state change and audit event in one database transaction.

### Standard error shape for new endpoints

```json
{
  "error": {
    "code": "invalid_transition",
    "message": "لا يسمح بالانتقال إلى حالة النشر من الحالة الحالية",
    "request_id": "opaque-request-id"
  }
}
```

Never return stack traces, SQL text, credentials, environment values, or upstream authorization headers.

## 5. Security and operational controls

- Admin endpoints depend on the existing `admin` session dependency; no demo login or public bypass.
- Apply CSRF protection to cookie-authenticated state-changing requests before expanding write endpoints. Keep `SameSite=Lax`, `HttpOnly`, and `Secure` on HTTPS cookies.
- Validate request bodies with Pydantic models; reject unexpected fields for new v1 endpoints.
- Apply rate limits to login and expensive public proxy endpoints.
- Sanitize upstream error messages before storing or returning them.
- Audit actor, action, target type/id, timestamp, request ID, and a redacted details object. Never log secrets.
- Health checks and diagnostics must distinguish `connected_with_data`, `connected_empty`, `stale_cache`, `rate_limited`, and `failed`.

## 6. Implementation sequence

1. Add tests and a read-only schema inventory against an isolated SQLite copy.
2. Validate the exact 48-layer manifest and record its checksum.
3. Add Pydantic request/response contracts without changing existing endpoint output.
4. Add the source-health history table through an idempotent additive migration.
5. Implement the read-only v1 health/layers/source-health endpoints.
6. Implement editorial transition endpoints only after transition rules and audit transaction tests pass.
7. Test SQLite and PostgreSQL, then open a review PR. Do not merge to `main` or deploy production as part of this branch work.

## 7. Acceptance criteria

- Existing tables and rows are preserved.
- Existing routes and public response shapes continue to work.
- Exactly 48 unique layer definitions validate at startup.
- No event or telemetry location is fabricated.
- Source health reflects actual fetch outcomes and freshness.
- Only approved/published records reach the public newsroom.
- SQLite and PostgreSQL migration tests pass.
- Admin writes are authenticated, validated, concurrency-safe, and audited.
