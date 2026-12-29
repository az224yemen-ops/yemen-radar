"""PostgreSQL-only revision locking checks, isolated in a child pytest process.

The root pytest process does not import app.main, mutate its environment, or
connect to PostgreSQL while collecting this module. If YOSIN_PG_TEST_URL is set,
the wrapper starts this file in a separate child process with a sanitized,
process-local environment. The child accepts only the dedicated local database
``yosin_ar_schema_test`` and refuses initialization if it finds user objects.

Running the child performs DDL through initialize_schema and writes test rows.
It leaves the dedicated database intact for inspection, so use a fresh, empty
test database for every execution. It never drops a database, schema, or object.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path


_WORKER_FLAG = "YOSIN_PG_TEST_WORKER"


if os.environ.get(_WORKER_FLAG) == "1":
    # These imports and tests exist only in the child process. The parent pytest
    # process can collect this module without importing app.main or changing env.
    import ipaddress
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    from fastapi import HTTPException
    from sqlalchemy import create_engine, event, inspect, select, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker

    EXPECTED_DATABASE = "yosin_ar_schema_test"
    LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1"}

    class TestPostgresRevisionConcurrency(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            raw_url = (os.getenv("YOSIN_PG_TEST_URL") or "").strip()
            if not raw_url:
                raise RuntimeError("The isolated worker did not receive YOSIN_PG_TEST_URL.")

            url = make_url(raw_url)
            if url.drivername not in {"postgresql", "postgresql+psycopg2"}:
                raise RuntimeError("Refusing non-PostgreSQL/psycopg2 test URL.")
            if (url.host or "").lower() not in LOOPBACK_NAMES:
                raise RuntimeError("Refusing PostgreSQL host that is not loopback.")
            if {"host", "hostaddr", "service"}.intersection(url.query):
                raise RuntimeError("Refusing PostgreSQL URL with alternate host/service routing parameters.")
            if url.database != EXPECTED_DATABASE:
                raise RuntimeError(f"Refusing database other than {EXPECTED_DATABASE}.")
            if not url.username:
                raise RuntimeError("A dedicated PostgreSQL test role must be specified.")

            # These limits apply only to connections created by this test.
            cls.engine = create_engine(
                url,
                pool_pre_ping=True,
                pool_size=4,
                max_overflow=0,
                connect_args={
                    "connect_timeout": 5,
                    "options": "-c lock_timeout=20s -c statement_timeout=45s",
                },
            )

            try:
                with cls.engine.connect() as connection:
                    identity = connection.execute(text(
                        "SELECT current_database() AS database_name, current_user AS role_name, "
                        "inet_server_addr()::text AS server_address, inet_server_port() AS server_port, "
                        "current_schema() AS schema_name"
                    )).mappings().one()
                    if identity["database_name"] != EXPECTED_DATABASE:
                        raise RuntimeError("Connected database identity did not match the required test database.")
                    if identity["role_name"] != url.username:
                        raise RuntimeError("Connected PostgreSQL role did not match the URL role.")
                    if not identity["server_address"] or not ipaddress.ip_address(identity["server_address"]).is_loopback:
                        raise RuntimeError("Connected PostgreSQL server address is not loopback.")
                    if url.port and identity["server_port"] != url.port:
                        raise RuntimeError("Connected PostgreSQL port did not match the requested port.")
                    if identity["schema_name"] != "public":
                        raise RuntimeError("Refusing schema initialization outside the public schema.")

                    # pg_tables alone misses views, sequences, indexes, routines,
                    # user types, extensions, and non-public user schemas. Reject
                    # every such object rather than attempting to clean or reuse it.
                    unexpected = connection.execute(text(
                        "SELECT object_kind, object_name FROM ("
                        " SELECT 'schema' AS object_kind, nspname AS object_name "
                        " FROM pg_namespace "
                        " WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'public') "
                        "   AND nspname NOT LIKE 'pg_toast%' "
                        " UNION ALL "
                        " SELECT 'relation', n.nspname || '.' || c.relname "
                        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                        " WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                        "   AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S', 'i', 'I', 'c') "
                        " UNION ALL "
                        " SELECT 'routine', n.nspname || '.' || p.proname "
                        " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                        " WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                        " UNION ALL "
                        " SELECT 'type', n.nspname || '.' || t.typname "
                        " FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
                        " WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                        "   AND t.typtype IN ('b', 'c', 'd', 'e', 'r', 'm') "
                        " UNION ALL "
                        " SELECT 'extension', n.nspname || '.' || e.extname "
                        " FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
                        " WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname <> 'information_schema' "
                        ") AS user_objects LIMIT 1"
                    )).first()
                    if unexpected is not None:
                        raise RuntimeError(
                            "Refusing schema initialization because unexpected database objects exist; "
                            "nothing was removed or modified."
                        )

                # This is the only schema initialization call. It follows identity
                # validation and the read-only empty-object check above.
                from app import main as api

                cls.api = api
                api.initialize_schema(cls.engine)
                cls.Session = sessionmaker(bind=cls.engine, autoflush=False, expire_on_commit=False)
            except Exception:
                cls.engine.dispose()
                raise

        @classmethod
        def tearDownClass(cls):
            engine = getattr(cls, "engine", None)
            if engine is not None:
                engine.dispose()

        def test_schema_initialization_created_required_tables_columns_and_indexes(self):
            inspector = inspect(self.engine)
            table_names = set(inspector.get_table_names(schema="public"))
            self.assertTrue(set(self.api.Base.metadata.tables).issubset(table_names))

            event_columns = {column["name"] for column in inspector.get_columns("events", schema="public")}
            self.assertTrue({"workflow_status", "ticker_status", "ingestion_source"}.issubset(event_columns))

            event_source_columns = {
                column["name"] for column in inspector.get_columns("event_sources", schema="public")
            }
            self.assertTrue({"event_id", "source_name", "source_url"}.issubset(event_source_columns))
            foreign_keys = inspector.get_foreign_keys("event_sources", schema="public")
            self.assertTrue(any(
                fk.get("referred_table") == "events" and fk.get("constrained_columns") == ["event_id"]
                for fk in foreign_keys
            ))

            verification_indexes = inspector.get_indexes("verifications", schema="public")
            slug_index = next(index for index in verification_indexes if index["name"] == "ix_verifications_slug")
            self.assertTrue(slug_index.get("unique"))
            source_indexes = inspector.get_indexes("event_sources", schema="public")
            self.assertTrue(any(index["name"] == "ix_event_sources_event_id" for index in source_indexes))

        def _create_published_event_and_revisions(self, label):
            token = f"pg-revision-{label}-{uuid4().hex}"
            source_values = {
                "source_name": "Test-only source",
                "source_url": "https://example.invalid/postgres-revision-test",
                "publisher_url": "https://example.invalid/postgres-revision-publisher",
                "ingestion_source": "test:postgres_revision_concurrency",
                "published_at": "2025-01-01T00:00:00Z",
            }
            with self.Session() as session:
                original = self.api.Event(
                    title=token,
                    summary="PostgreSQL-only concurrency fixture",
                    latitude="12.8",
                    longitude="45.0",
                    workflow_status="approved",
                    ticker_status="published",
                    ticker_channels='["breaking"]',
                    ingestion_source="test:postgres_revision_concurrency",
                )
                session.add(original)
                session.flush()
                original_id = original.id
                source = self.api.EventSource(event_id=original_id, **source_values)
                session.add(source)
                session.commit()
                source_id = source.id

                first = self.api.create_event_revision(original_id, session, "test-editor")
                second = self.api.create_event_revision(original_id, session, "test-editor")

            return token, original_id, source_id, source_values, first["id"], second["id"]

        def _assert_source_copy(self, session, original_source_id, revision_id, expected_values):
            original_source = session.get(self.api.EventSource, original_source_id)
            copied_sources = session.scalars(select(self.api.EventSource).where(
                self.api.EventSource.event_id == revision_id
            )).all()
            self.assertEqual(len(copied_sources), 1)
            copied = copied_sources[0]
            self.assertNotEqual(copied.id, original_source_id)
            self.assertEqual(
                {field: getattr(copied, field) for field in (
                    "source_name", "source_url", "publisher_url", "ingestion_source", "published_at"
                )},
                expected_values,
            )
            self.assertIsNotNone(original_source)

        def test_two_concurrent_approvals_serialize_on_parent_row(self):
            _, original_id, source_id, source_values, first_id, second_id = (
                self._create_published_event_and_revisions("race")
            )
            first_has_parent_lock = threading.Event()
            allow_first_to_continue = threading.Event()
            second_started = threading.Event()
            application_suffix = uuid4().hex[:10]
            first_application = f"yosin-revision-first-{application_suffix}"
            second_application = f"yosin-revision-second-{application_suffix}"
            backend_pids = {}
            backend_pids_lock = threading.Lock()

            def hold_first_after_lock(connection, cursor, statement, parameters, context, executemany):
                if (
                    connection.info.get("revision_test_role") == "first"
                    and "FOR UPDATE" in statement.upper()
                    and "EVENTS" in statement.upper()
                ):
                    first_has_parent_lock.set()
                    if not allow_first_to_continue.wait(timeout=15):
                        raise TimeoutError("First approval did not receive release after acquiring the parent lock.")

            def approve(revision_id, role, application_name):
                with self.Session() as session:
                    connection = session.connection()
                    connection.info["revision_test_role"] = role
                    connection.exec_driver_sql(f"SET application_name = '{application_name}'")
                    backend_pid = connection.execute(text("SELECT pg_backend_pid()")).scalar_one()
                    with backend_pids_lock:
                        backend_pids[role] = backend_pid
                    if role == "second":
                        second_started.set()
                    try:
                        return self.api.review_event(
                            revision_id,
                            {"decision": "approve", "channels": ["breaking"]},
                            session,
                            f"test-reviewer-{role}",
                        )
                    except HTTPException as exc:
                        return {"http_status": exc.status_code}

            event.listen(self.engine, "after_cursor_execute", hold_first_after_lock)
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first_future = pool.submit(approve, first_id, "first", first_application)
                    self.assertTrue(first_has_parent_lock.wait(timeout=10), "First transaction did not acquire FOR UPDATE.")

                    second_future = pool.submit(approve, second_id, "second", second_application)
                    self.assertTrue(second_started.wait(timeout=5), "Second transaction did not start.")

                    deadline = time.monotonic() + 10
                    second_blocked_by_first_parent_lock = False
                    while time.monotonic() < deadline:
                        with self.engine.connect() as observer:
                            second_blocked_by_first_parent_lock = bool(observer.execute(text(
                                "SELECT EXISTS ("
                                " SELECT 1 "
                                " FROM pg_stat_activity waiting "
                                " JOIN LATERAL unnest(pg_blocking_pids(waiting.pid)) AS blockers(pid) ON TRUE "
                                " JOIN pg_stat_activity blocker ON blocker.pid = blockers.pid "
                                " WHERE waiting.application_name = :second_application "
                                "   AND blocker.application_name = :first_application "
                                "   AND blocker.pid = :first_pid "
                                "   AND waiting.datname = current_database() "
                                "   AND waiting.state = 'active' "
                                "   AND waiting.wait_event_type = 'Lock' "
                                "   AND waiting.query ILIKE '%FOR UPDATE%' "
                                "   AND waiting.query ILIKE '%events%'"
                                ")"
                            ), {
                                "second_application": second_application,
                                "first_application": first_application,
                                "first_pid": backend_pids["first"],
                            }).scalar_one())
                        if second_blocked_by_first_parent_lock:
                            break
                        time.sleep(0.05)
                    self.assertTrue(
                        second_blocked_by_first_parent_lock,
                        "PostgreSQL did not show the second FOR UPDATE waiting on the first transaction's event-row lock.",
                    )

                    allow_first_to_continue.set()
                    first_result = first_future.result(timeout=15)
                    second_result = second_future.result(timeout=15)
            finally:
                allow_first_to_continue.set()
                event.remove(self.engine, "after_cursor_execute", hold_first_after_lock)

            self.assertEqual(first_result["workflow_status"], "approved")
            self.assertEqual(first_result["ticker_status"], "published")
            self.assertEqual(second_result, {"http_status": 409})

            with self.Session() as session:
                original = session.get(self.api.Event, original_id)
                first = session.get(self.api.Event, first_id)
                second = session.get(self.api.Event, second_id)
                self.assertEqual((original.workflow_status, original.ticker_status), ("superseded", "hidden"))
                self.assertEqual((first.workflow_status, first.ticker_status), ("approved", "published"))
                self.assertEqual((second.workflow_status, second.ticker_status), ("review", "hidden"))
                approvals = session.scalars(select(self.api.Audit).where(
                    self.api.Audit.action == "اعتماد إصدار خبر",
                    self.api.Audit.details.contains(f"#{first_id}"),
                )).all()
                self.assertEqual(len(approvals), 1)
                self._assert_source_copy(session, source_id, first_id, source_values)
                self._assert_source_copy(session, source_id, second_id, source_values)

        def test_approval_failure_rolls_back_parent_revision_and_audit(self):
            _, original_id, source_id, source_values, revision_id, _ = (
                self._create_published_event_and_revisions("rollback")
            )
            injected = RuntimeError("injected failure after PostgreSQL flush")

            with self.Session() as session:
                def fail_after_flush(session_arg, flush_context):
                    raise injected

                event.listen(session, "after_flush_postexec", fail_after_flush)
                try:
                    with self.assertRaisesRegex(RuntimeError, "injected failure after PostgreSQL flush"):
                        self.api.review_event(
                            revision_id,
                            {"decision": "approve", "channels": ["breaking"]},
                            session,
                            "test-reviewer-rollback",
                        )
                finally:
                    event.remove(session, "after_flush_postexec", fail_after_flush)

            # A fresh session verifies persisted state after explicit rollback.
            # Source copies were committed with draft creation and should remain.
            with self.Session() as check:
                original = check.get(self.api.Event, original_id)
                revision = check.get(self.api.Event, revision_id)
                self.assertEqual((original.workflow_status, original.ticker_status), ("approved", "published"))
                self.assertEqual((revision.workflow_status, revision.ticker_status), ("review", "hidden"))
                self.assertEqual(
                    check.query(self.api.Audit)
                    .filter(self.api.Audit.action == "اعتماد إصدار خبر")
                    .filter(self.api.Audit.details.contains(f"#{revision_id}"))
                    .count(),
                    0,
                )
                self._assert_source_copy(check, source_id, revision_id, source_values)

    # Export under pytest's default Test* naming rule.
    TestPostgresRevisionConcurrency.__name__ = "TestPostgresRevisionConcurrency"
else:
    class TestPostgresRevisionConcurrency(unittest.TestCase):
        def test_postgres_suite_runs_in_separate_process(self):
            raw_url = (os.getenv("YOSIN_PG_TEST_URL") or "").strip()
            if not raw_url:
                self.skipTest(
                    "Set YOSIN_PG_TEST_URL only for the independently provisioned local PostgreSQL test database."
                )

            child_env = {
                key: os.environ[key]
                for key in (
                    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "COMSPEC",
                    "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                )
                if key in os.environ
            }
            child_env.update({
                "YOSIN_PG_TEST_URL": raw_url,
                _WORKER_FLAG: "1",
                "PYTHON_DOTENV_DISABLED": "1",
                "DATABASE_URL": "sqlite://",
                "QA_DATABASE_URL": "",
                "ENABLE_DEMO_SEED": "0",
                "ENABLE_AUTO_INGEST": "0",
                "ENABLE_OPENWATERS_AIS": "0",
                "ENABLE_AUTO_MARKET_TICKER": "0",
                "SECRET_KEY": "test-only-yosin-postgres-concurrency",
                "ADMIN_USERNAME": "test-admin",
                "ADMIN_PASSWORD": "test-only-password",
            })
            project_root = Path(__file__).resolve().parents[1]
            command = [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                str(Path(__file__).resolve()),
            ]
            try:
                result = subprocess.run(
                    command,
                    cwd=project_root,
                    env=child_env,
                    capture_output=True,
                    text=True,
                    timeout=180,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                self.fail("Isolated PostgreSQL pytest process exceeded 180 seconds and was stopped.")

            self.assertEqual(
                result.returncode,
                0,
                f"Isolated PostgreSQL pytest process failed (exit code {result.returncode}); "
                "child stdout/stderr suppressed to protect connection secrets.",
            )
