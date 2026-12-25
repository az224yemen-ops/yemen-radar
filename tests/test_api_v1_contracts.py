"""Isolated SQLite contract tests for the additive YOSIN Ar API v1 adapters.

Run with: python -m unittest discover -s tests -v
The app module is imported with a temporary SQLite URL; request dependencies
are then overridden with a fresh in-memory SQLite database per test case.
"""
import os
import tempfile
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

_IMPORT_DB_DIR = tempfile.mkdtemp(prefix="yosin-api-v1-import-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_IMPORT_DB_DIR, "import.db")
os.environ.setdefault("SECRET_KEY", "test-only-yosin-api-v1-secret")

from app import main as api  # noqa: E402


class ApiV1ContractTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        api.Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        api.app.dependency_overrides[api.get_db] = override_get_db
        self.client = TestClient(api.app)
        self._seed()

    def tearDown(self):
        self.client.close()
        api.app.dependency_overrides.clear()
        api.Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _seed(self):
        with self.Session() as db:
            db.add_all([
                api.Event(
                    title="خبر يمني منشور ومعتمد",
                    summary="تفاصيل الخبر",
                    category="سياسي",
                    country="اليمن",
                    location="عدن",
                    workflow_status="approved",
                    ticker_status="published",
                    ingestion_source="rss:test",
                ),
                api.Event(
                    title="خبر يمني أولي",
                    summary="قيد المراجعة",
                    category="سياسي",
                    country="اليمن",
                    workflow_status="review",
                    ticker_status="preliminary",
                    ingestion_source="admin_custom:test",
                ),
                api.Event(
                    title="خبر يمني مخفي",
                    summary="غير منشور",
                    category="سياسي",
                    country="اليمن",
                    workflow_status="review",
                    ticker_status="hidden",
                    ingestion_source="admin_custom:test",
                ),
            ])
            db.add(api.Source(name="مصدر اختباري"))
            db.add(api.Alert(title="تنبيه اختباري", acknowledged=False))
            db.commit()

    def test_news_returns_only_editorially_approved_and_published(self):
        response = self.client.get("/api/v1/news")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["language"], "ar")
        self.assertEqual(payload["count"], 1)
        self.assertEqual(
            [item["title"] for item in payload["items"]],
            ["خبر يمني منشور ومعتمد"],
        )

    def test_events_preserve_existing_custom_event_visibility_rules(self):
        response = self.client.get("/api/v1/events?region=yemen&limit=2")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        titles = {item["title"] for item in payload["items"]}
        self.assertIn("خبر يمني منشور ومعتمد", titles)
        self.assertIn("خبر يمني أولي", titles)
        self.assertNotIn("خبر يمني مخفي", titles)
        self.assertLessEqual(payload["count"], 2)

    def test_map_layers_contract_returns_locked_catalog_without_claiming_live_data(self):
        response = self.client.get("/api/v1/maps/layers")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["locked_count"], 48)
        self.assertEqual(payload["count"], 48)
        self.assertEqual(len(payload["items"]), 48)
        self.assertTrue(all(item["enabled"] is False for item in payload["items"]))
        self.assertTrue(all(item["health"] == "unconfigured" for item in payload["items"]))
        keys = [item["key"] for item in payload["items"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_layer_toggle_refuses_unverified_provider(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-admin",
        })
        response = self.client.post(
            "/api/v1/maps/layers/public_webcams_yemen_reg/toggle",
            json={"enabled": True},
            cookies={"yr_session": token},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("لم يُعتمد", response.json()["detail"])

    def test_layer_toggle_refuses_missing_provider_key(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-admin",
        })
        response = self.client.post(
            "/api/v1/maps/layers/red_sea_ais/toggle",
            json={"enabled": True},
            cookies={"yr_session": token},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("مفتاح مزود", response.json()["detail"])

    def test_dashboard_summary_uses_database_counts_and_utc(self):
        response = self.client.get("/api/v1/dashboard/summary")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["timezone"], "UTC")
        self.assertEqual(payload["events"]["total"], 3)
        self.assertEqual(payload["news"]["published"], 1)
        self.assertEqual(payload["alerts"]["active"], 1)
        self.assertEqual(payload["sources"]["registered"], 1)
        self.assertTrue(payload["generated_at"].endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
