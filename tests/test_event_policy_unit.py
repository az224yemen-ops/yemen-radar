import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request
from fastapi import HTTPException

_IMPORT_DIR = tempfile.mkdtemp(prefix="yosin-event-policy-import-")
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(_IMPORT_DIR) / "import.db")
os.environ["QA_DATABASE_URL"] = ""
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from app import main as api  # noqa: E402


def request_with_cookie(value=None):
    headers = [] if value is None else [(b"cookie", f"yr_session={value}".encode())]
    return Request({
        "type": "http", "method": "GET", "path": "/", "headers": headers,
        "query_string": b"", "server": ("testserver", 80),
        "client": ("testclient", 1234), "scheme": "http",
    })


class EventPolicyUnitTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        api.initialize_schema(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.session = self.Session()
        self.session.add_all([
            api.Event(
                title="Approved event", summary="public", latitude="12.8", longitude="45.0",
                published_at=api.utc_stamp(), workflow_status="approved", ticker_status="published",
                ticker_channels='["breaking","field","political_economic"]',
            ),
            api.Event(
                title="Draft event", summary="private", latitude="13.0", longitude="44.0",
                workflow_status="review", ticker_status="hidden",
            ),
            api.Event(
                title="Preliminary event", summary="not approved", latitude="13.2", longitude="44.2",
                workflow_status="review", ticker_status="preliminary",
            ),
        ])
        self.session.commit()

    def tearDown(self):
        self.session.close()
        api.Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_public_reads_use_approved_and_published_gate(self):
        expected = ["Approved event"]
        public_events = api.events(s=self.session)
        public_news = api.public_news(lang="all", s=self.session)
        self.assertEqual([x["title"] for x in public_events], expected)
        self.assertEqual([x["title"] for x in public_news], expected)
        for record in (public_events[0], public_news[0], api.dashboard(s=self.session)["latest"][0]):
            self.assertNotIn("ingestion_source", record)
            self.assertNotIn("review_notes", record)
            self.assertNotIn("reviewed_by", record)
            self.assertNotIn("reviewed_at", record)
        self.assertEqual([x["properties"]["title"] for x in api.geojson(s=self.session)["features"]], expected)
        for channel in ("breaking", "field", "political_economic"):
            self.assertEqual([x["title"] for x in api.public_ticker_channel(channel, s=self.session)], expected)
        self.assertEqual(api.dashboard(s=self.session)["events"], 1)
        self.assertEqual(api.api_v1_dashboard_summary(s=self.session)["events"]["total"], 1)

    def test_create_rejects_protected_fields_and_defaults_to_review_hidden(self):
        with self.assertRaises(HTTPException) as raised:
            api.add_event({"title": "Attempt", "ticker_status": "published"}, self.session, "editor")
        self.assertEqual(raised.exception.status_code, 422)
        created = api.add_event({"title": "Normal event", "summary": "draft"}, self.session, "editor")
        self.assertEqual(created["workflow_status"], "review")
        self.assertEqual(created["ticker_status"], "hidden")

    def test_put_cannot_change_status_or_replace_public_content(self):
        published_id = self.session.query(api.Event.id).filter_by(title="Approved event").scalar()
        with self.assertRaises(HTTPException) as raised:
            api.edit_event(published_id, {"title": "Unreviewed text"}, self.session, "editor")
        self.assertEqual(raised.exception.status_code, 409)
        with self.assertRaises(HTTPException) as raised:
            api.edit_event(published_id, {"workflow_status": "review"}, self.session, "editor")
        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(self.session.get(api.Event, published_id).title, "Approved event")

    def test_put_fails_closed_for_approved_or_conflicting_published_states(self):
        rows = [
            api.Event(title="Approved but hidden", workflow_status="approved", ticker_status="hidden"),
            api.Event(title="Unknown but published", workflow_status="legacy-unknown", ticker_status="published"),
        ]
        self.session.add_all(rows)
        self.session.commit()
        for row in rows:
            with self.subTest(title=row.title), self.assertRaises(HTTPException) as raised:
                api.edit_event(row.id, {"title": "Changed without review"}, self.session, "editor")
            self.assertEqual(raised.exception.status_code, 409)
            self.assertEqual(self.session.get(api.Event, row.id).title, row.title)

    def test_unpublished_editorial_change_and_review_transition_still_work(self):
        event_id = self.session.query(api.Event.id).filter_by(title="Draft event").scalar()
        edited = api.edit_event(event_id, {"title": "Updated draft"}, self.session, "editor")
        self.assertEqual(edited["workflow_status"], "review")
        reviewed = api.review_event(
            event_id, {"decision": "approve", "channels": ["breaking"]}, self.session, "reviewer"
        )
        self.assertEqual(reviewed["workflow_status"], "approved")
        self.assertEqual(reviewed["ticker_status"], "published")
        self.assertIn("Updated draft", [x["title"] for x in api.public_news(lang="all", s=self.session)])

    def test_published_revision_stays_hidden_until_review_and_swaps_atomically(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        original_id = original.id
        source = api.EventSource(
            event_id=original_id, source_name="Wire", source_url="https://source.invalid/story"
        )
        self.session.add(source)
        self.session.commit()
        revision_data = api.create_event_revision(original_id, self.session, "editor")
        revision = self.session.get(api.Event, revision_data["id"])
        self.assertNotEqual(revision.id, original_id)
        self.assertEqual(revision.workflow_status, "review")
        self.assertEqual(revision.ticker_status, "hidden")
        self.assertEqual([x["title"] for x in api.public_news(lang="all", s=self.session)], ["Approved event"])
        copied = self.session.query(api.EventSource).filter_by(event_id=revision.id).one()
        self.assertNotEqual(copied.id, source.id)
        self.assertEqual(copied.source_url, source.source_url)

        api.edit_event(revision.id, {"title": "Reviewed revision"}, self.session, "editor")
        api.review_event(revision.id, {"decision": "approve", "channels": ["breaking"]}, self.session, "reviewer")
        self.session.expire_all()
        self.assertEqual(self.session.get(api.Event, original_id).workflow_status, "superseded")
        self.assertEqual([x["title"] for x in api.public_news(lang="all", s=self.session)], ["Reviewed revision"])
        self.assertEqual(
            self.session.query(api.Audit).filter_by(action="اعتماد إصدار خبر").count(), 1
        )

    def test_revision_approval_uses_postgresql_row_lock(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        revision = api.create_event_revision(original.id, self.session, "editor")
        captured_lock_statements = []
        session_scalars = self.session.scalars

        def capture_lock(statement, *args, **kwargs):
            if getattr(statement, "_for_update_arg", None) is not None:
                captured_lock_statements.append(statement)
            return session_scalars(statement, *args, **kwargs)

        with patch.object(self.session, "scalars", side_effect=capture_lock):
            api.review_event(
                revision["id"], {"decision": "approve", "channels": ["breaking"]},
                self.session, "reviewer",
            )

        self.assertEqual(len(captured_lock_statements), 1)
        compiled = str(captured_lock_statements[0].compile(dialect=postgresql.dialect()))
        self.assertIn("FOR UPDATE", compiled)

    def test_revision_source_copy_and_creation_audit_roll_back_together(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        self.session.add(api.EventSource(
            event_id=original.id, source_name="Wire", source_url="https://source.invalid/story"
        ))
        self.session.commit()

        with patch.object(self.session, "commit", side_effect=RuntimeError("injected commit failure")):
            with self.assertRaisesRegex(RuntimeError, "injected commit failure"):
                api.create_event_revision(original.id, self.session, "editor")

        self.session.expire_all()
        self.assertEqual(
            self.session.query(api.Event).filter(api.Event.ingestion_source == f"admin_revision_of:{original.id}").count(),
            0,
        )
        self.assertEqual(self.session.query(api.EventSource).filter_by(event_id=original.id).count(), 1)
        self.assertEqual(self.session.query(api.EventSource).count(), 1)
        self.assertEqual(self.session.query(api.Audit).filter_by(action="إنشاء مسودة تعديل خبر").count(), 0)

    def test_second_revision_approval_is_rejected_after_first_wins(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        first = api.create_event_revision(original.id, self.session, "editor")
        second = api.create_event_revision(original.id, self.session, "editor")

        api.review_event(first["id"], {"decision": "approve", "channels": ["breaking"]}, self.session, "reviewer")
        with self.assertRaises(HTTPException) as raised:
            api.review_event(second["id"], {"decision": "approve", "channels": ["breaking"]}, self.session, "reviewer")

        self.assertEqual(raised.exception.status_code, 409)
        self.session.expire_all()
        original_after = self.session.get(api.Event, original.id)
        first_after = self.session.get(api.Event, first["id"])
        second_after = self.session.get(api.Event, second["id"])
        self.assertEqual(original_after.workflow_status, "superseded")
        self.assertEqual(original_after.ticker_status, "hidden")
        self.assertEqual(first_after.workflow_status, "approved")
        self.assertEqual(first_after.ticker_status, "published")
        self.assertEqual(second_after.workflow_status, "review")
        self.assertEqual(second_after.ticker_status, "hidden")
        self.assertEqual([x["title"] for x in api.public_news(lang="all", s=self.session)], [first_after.title])
        self.assertEqual(self.session.query(api.Audit).filter_by(action="اعتماد إصدار خبر").count(), 1)

    def test_revision_approval_rejects_when_original_is_no_longer_public(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        revision = api.create_event_revision(original.id, self.session, "editor")
        original.workflow_status = "hold"
        self.session.commit()
        with self.assertRaises(HTTPException) as raised:
            api.review_event(revision["id"], {"decision": "approve", "channels": ["breaking"]}, self.session, "reviewer")
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(self.session.get(api.Event, revision["id"]).workflow_status, "review")
        self.assertNotIn("Approved event", [x["title"] for x in api.public_news(lang="all", s=self.session)])

    def test_revision_approval_failure_rolls_back_parent_revision_and_audit(self):
        original = self.session.query(api.Event).filter_by(title="Approved event").one()
        revision = api.create_event_revision(original.id, self.session, "editor")

        with patch.object(self.session, "commit", side_effect=RuntimeError("injected commit failure")):
            with self.assertRaisesRegex(RuntimeError, "injected commit failure"):
                api.review_event(
                    revision["id"], {"decision": "approve", "channels": ["breaking"]},
                    self.session, "reviewer",
                )

        self.session.expire_all()
        original_after = self.session.get(api.Event, original.id)
        revision_after = self.session.get(api.Event, revision["id"])
        self.assertEqual(original_after.workflow_status, "approved")
        self.assertEqual(original_after.ticker_status, "published")
        self.assertEqual(revision_after.workflow_status, "review")
        self.assertEqual(revision_after.ticker_status, "hidden")
        self.assertEqual(self.session.query(api.Audit).filter_by(action="اعتماد إصدار خبر").count(), 0)

    def test_protected_read_routes_have_admin_dependency(self):
        for path in ("/api/assessments", "/api/ingest/status", "/api/admin/events/{event_id}/revision"):
            route = next(x for x in api.app.routes if getattr(x, "path", None) == path)
            self.assertIn(api.admin, [dep.call for dep in route.dependant.dependencies])

    def test_admin_cookie_validation_and_event_delete_audit(self):
        with self.assertRaises(HTTPException) as raised:
            api.admin(request_with_cookie())
        self.assertEqual(raised.exception.status_code, 401)
        with self.assertRaises(HTTPException) as raised:
            api.admin(request_with_cookie("bad-token"))
        self.assertEqual(raised.exception.status_code, 401)
        token = api.signer.dumps({
            "exp": datetime.now(timezone.utc).timestamp() + 60, "user": "test-admin"
        })
        self.assertEqual(api.admin(request_with_cookie(token)), "test-admin")
        event_id = self.session.query(api.Event.id).filter_by(title="Draft event").scalar()
        self.assertEqual(api.del_event(event_id, self.session, "test-admin")["ok"], True)
        self.assertIsNone(self.session.get(api.Event, event_id))
        self.assertEqual(self.session.query(api.Audit).filter_by(action="حذف خبر").count(), 1)


if __name__ == "__main__":
    unittest.main()
