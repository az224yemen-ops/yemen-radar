# Local schema initialization and existing database migration plan

This document records the boundary introduced by `initialize_schema(target_engine)`.
It is a plan only. No migration or schema operation against a shared or production
database is authorized by this document.

## Explicit initialization for a new isolated database

For a new local/test database, a caller must construct the exact isolated SQLAlchemy
engine and pass it to `initialize_schema(target_engine)`. The function is not called
by module import, FastAPI startup, a request handler, or a background task. Tests in
this branch pass an in-memory SQLite engine. Do not pass an engine created from a
production or shared deployment URL.

The initializer calls `Base.metadata.create_all(target_engine)`, then applies the
legacy additive changes below. It can create tables and indexes and update legacy
verification slugs; it is therefore a schema/data operation, not a harmless startup
check.

## Existing database changes that need a separate migration

Before any future migration, inventory the model metadata and compare it with the
target database using a read-only preflight. The current initializer's explicit
changes include:

- additive columns on `events` for event/publication dates, publisher checks,
  ingestion timestamps, workflow/ticker state, review metadata, and risk level;
- creation of `event_sources` and its `event_id` index;
- additive columns on `verifications` for slug, publication/research state, evidence,
  report, reviewer, and research log fields;
- filling empty legacy verification slugs as `yr-legacy-<id>`;
- creation of a unique index on `verifications.slug`.

`Base.metadata.create_all` can also create any other table declared in the current
ORM metadata when absent. A future migration must enumerate that exact table/column
diff for the selected database version instead of using this initializer blindly.

## Required preflight and rollout gates

1. Take and verify a restorable backup; restore it to a disposable PostgreSQL test
   instance before planning a production window.
2. Run read-only checks for missing columns/tables/indexes, null/duplicate slugs,
   existing foreign-key assumptions, and database role permissions.
3. Resolve duplicate non-empty slugs before creating the unique index. Do not
   bulk-reclassify event workflow or ticker states.
4. Produce a versioned, reviewed migration with explicit transaction and locking
   behavior for the target PostgreSQL version. The legacy SQLite-oriented initializer
   is not the migration artifact.
5. Apply only to an isolated PostgreSQL test database, then verify row counts,
   event/source ownership, public eligibility, and slug uniqueness.
6. Require a separate approval before any shared or production database operation.

## Rollback and recovery

Do not roll back by dropping tables or deleting newly populated history. Prefer
restoring the verified pre-migration backup into a separate recovery database, then
reconcile writes made after the backup under a separately approved recovery plan.
Because the initializer fills legacy slugs, a rollback plan must retain the original
slug values (or a pre-migration backup) and must account for concurrent application
writes. No automatic reverse migration is claimed here.

## Revision editing

The local published-news revision path creates a second `events` row and copies
`event_sources` rows. It adds no ORM table or column. The prior row stays public until
the new row is approved; approval hides the prior row in the same transaction and
records an audit row. This behavior still needs the full HTTP/API suite and a
PostgreSQL concurrency test before deployment.
