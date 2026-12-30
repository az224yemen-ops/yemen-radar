# API reference (v1)

The interactive OpenAPI document is available at `/docs` when the app is running. All APIs are same-origin JSON.

| Method | Path | Access | Behavior |
|---|---|---|---|
| GET | `/healthz` | public | Process liveness only; does not connect to DB |
| GET | `/readyz` | public | Read-only DB connectivity and ORM schema check; returns `503` when tables, columns, foreign keys, unique constraints, or indexes are missing. Does not create or migrate schema. |
| GET | `/api/v1/healthz` | public | Same read-only DB connectivity and ORM schema check as `/readyz`; response reports `database` and `schema` states without exposing connection details. |
| GET | `/api/v1/layers` | public | 48-layer metadata and connector availability |
| GET | `/api/v1/sources` | public | Source configuration catalog; no upstream request |
| GET | `/api/v1/providers/{provider_id}/snapshot` | public, allowlist | Explicit, bounded on-demand public provider request |
| POST | `/api/v1/admin/news` | reviewer/admin | Create a sourced news item in review only; source URL must be HTTPS |
| POST | `/api/v1/admin/news/import/rss` | reviewer/admin | Explicitly fetch configured RSS/Atom feeds and deduplicate into review |
| POST | `/api/v1/admin/news/{id}/reject` | reviewer/admin | Reject a review item and record an audit entry |
| DELETE | `/api/v1/admin/news/{id}` | reviewer/admin | Delete a non-published item; only admin can delete published news; audit is retained |
| PATCH | `/api/v1/admin/events/{id}` | reviewer/admin | Edit a draft event only |
| POST | `/api/v1/admin/events/{id}/reject` | reviewer/admin | Reject a draft event and record an audit entry |
| DELETE | `/api/v1/admin/events/{id}` | reviewer/admin | Delete a non-published event; only admin can delete a published event; audit is retained |
| GET/PATCH | `/api/v1/admin/sources[/{provider_id}]` | admin | Read and persist direct-adapter enable/disable controls |
| GET/PATCH | `/api/v1/admin/layers[/{layer_key}]` | admin | Read and persist supported layer controls; enabling an unbound layer returns `409` |
| GET | `/api/v1/events` | public | Published events only |
| GET | `/api/v1/news` | public | Published news only; allowlisted fields |
| GET | `/api/v1/timeline` | public | Combined published news/events, sorted by their source/record time |
| POST | `/api/v1/auth/login` | public | Verify account, set signed session, audit login |
| GET | `/api/v1/auth/me` | session | Current active identity |
| POST | `/api/v1/auth/logout` | session | Clear signed session |
| GET | `/api/v1/admin/overview` | admin | Database counts |
| GET | `/api/v1/admin/news?status_filter=review` | admin/reviewer | Review, draft, or published queue |
| POST | `/api/v1/admin/news/import/gdelt` | admin/reviewer | Fetch article metadata and add valid items to review |
| PATCH | `/api/v1/admin/news/{id}` | admin/reviewer | Edit review item only |
| POST | `/api/v1/admin/news/{id}/publish` | admin/reviewer | Approve and publish a review item |
| GET/POST | `/api/v1/admin/events` | admin/reviewer | List drafts / create a sourced draft |
| POST | `/api/v1/admin/events/{id}/publish` | admin/reviewer | Publish a draft event |
| GET | `/api/v1/admin/audit` | admin | Recent audit actions without secret fields |
| GET/POST | `/api/v1/admin/users` | admin | List/create accounts; POST hashes the supplied password |
| PATCH | `/api/v1/admin/users/{id}` | admin | Change role or active status; cannot demote own session or remove the last active admin |

Provider snapshots are not persisted. GDELT metadata is persisted only through the explicit administrative import route. Failed or invalid upstream responses are not converted into empty successful results. See `provider-contracts.md` for provider scope and limitations.
