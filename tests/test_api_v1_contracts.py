"""Isolated SQLite contract tests for the additive YOSIN Ar API v1 adapters.

Run with: python -m unittest discover -s tests -v
The app module is imported with a temporary SQLite URL; request dependencies
are then overridden with a fresh in-memory SQLite database per test case.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

_IMPORT_DB_DIR = tempfile.mkdtemp(prefix="yosin-api-v1-import-")
_IMPORT_DB_PATH = os.path.join(_IMPORT_DB_DIR, "import.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _IMPORT_DB_PATH
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["QA_DATABASE_URL"] = ""
for _flag in ("ENABLE_DEMO_SEED", "ENABLE_AUTO_INGEST", "ENABLE_OPENWATERS_AIS", "ENABLE_AUTO_MARKET_TICKER"):
    os.environ[_flag] = "0"
os.environ.setdefault("SECRET_KEY", "test-only-yosin-api-v1-secret")
os.environ["ADMIN_USERNAME"] = "test-admin"
os.environ["ADMIN_PASSWORD"] = "test-only-password"

from app import main as api  # noqa: E402


class ApiV1ContractTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        api.initialize_schema(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        api.app.dependency_overrides[api.get_db] = override_get_db
        # Windows runner installations in the development host can stall while
        # creating asyncio loops. The normal backend remains asyncio; CI/local
        # compatibility runs may select Trio without changing API assertions.
        self._client_context = TestClient(api.app, backend=os.getenv("TESTCLIENT_BACKEND", "asyncio"))
        self.client = self._client_context.__enter__()
        self._seed()

    def tearDown(self):
        self._client_context.__exit__(None, None, None)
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
                    latitude="12.8",
                    longitude="45.0",
                    published_at=api.utc_stamp(),
                    ticker_channels='["breaking","field","political_economic"]',
                    workflow_status="approved",
                    ticker_status="published",
                    ingestion_source="rss:test",
                ),
                api.Event(
                    title="خبر يمني أولي",
                    summary="قيد المراجعة",
                    category="سياسي",
                    country="اليمن",
                    latitude="12.8",
                    longitude="45.0",
                    workflow_status="review",
                    ticker_status="preliminary",
                    ingestion_source="admin_custom:test",
                ),
                api.Event(
                    title="خبر يمني مخفي",
                    summary="غير منشور",
                    category="سياسي",
                    country="اليمن",
                    latitude="12.8",
                    longitude="45.0",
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
        self.assertNotIn("review_notes", payload["items"][0])
        self.assertNotIn("reviewed_by", payload["items"][0])
        self.assertNotIn("reviewed_at", payload["items"][0])

    def test_public_event_contracts_only_return_approved_and_published(self):
        response = self.client.get("/api/v1/events?region=yemen&limit=20")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        titles = {item["title"] for item in payload["items"]}
        self.assertIn("خبر يمني منشور ومعتمد", titles)
        self.assertNotIn("خبر يمني أولي", titles)
        self.assertNotIn("خبر يمني مخفي", titles)
        self.assertEqual(payload["count"], 1)
        legacy = self.client.get("/api/events")
        self.assertEqual([item["title"] for item in legacy.json()], ["خبر يمني منشور ومعتمد"])

    def _admin_cookie(self, user="test-admin", expires_in=300):
        return {"yr_session": api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + expires_in,
            "user": user,
        })}

    def test_geojson_and_public_dashboard_hide_unpublished_events(self):
        response = self.client.get("/api/geojson")
        self.assertEqual(response.status_code, 200)
        features = response.json()["features"]
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["properties"]["title"], "خبر يمني منشور ومعتمد")
        dashboard = self.client.get("/api/dashboard").json()
        self.assertEqual(dashboard["events"], 1)
        self.assertEqual([item["title"] for item in dashboard["latest"]], ["خبر يمني منشور ومعتمد"])

    def test_public_tickers_hide_unapproved_or_preliminary_events(self):
        for channel in ("breaking", "field", "political_economic"):
            response = self.client.get(f"/api/ticker/channel/{channel}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual([item["title"] for item in response.json()], ["خبر يمني منشور ومعتمد"])

    def test_event_create_rejects_workflow_fields_and_defaults_to_hidden_review(self):
        before = self.client.get("/api/admin/workflow", cookies=self._admin_cookie()).json()
        rejected = self.client.post("/api/events", cookies=self._admin_cookie(), json={
            "title": "إنشاء مع محاولة تجاوز", "workflow_status": "approved",
            "ticker_status": "published", "reviewed_by": "attacker",
        })
        self.assertEqual(rejected.status_code, 422)
        self.assertEqual(len(self.client.get("/api/admin/workflow", cookies=self._admin_cookie()).json()), len(before))
        created = self.client.post("/api/events", cookies=self._admin_cookie(), json={
            "title": "خبر جديد للاختبار", "summary": "محتوى تحريري",
        })
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created.json()["workflow_status"], "review")
        self.assertEqual(created.json()["ticker_status"], "hidden")

    def test_event_put_rejects_status_fields_without_changing_record(self):
        with self.Session() as db:
            event_id = db.query(api.Event.id).filter_by(title="خبر يمني مخفي").scalar()
        response = self.client.put(f"/api/events/{event_id}", cookies=self._admin_cookie(), json={
            "title": "تعديل مع محاولة تجاوز", "workflow_status": "approved",
            "ticker_status": "published", "reviewed_at": "2099-01-01T00:00:00Z",
        })
        self.assertEqual(response.status_code, 422)
        with self.Session() as db:
            row = db.get(api.Event, event_id)
            self.assertEqual(row.title, "خبر يمني مخفي")
            self.assertEqual(row.workflow_status, "review")
            self.assertEqual(row.ticker_status, "hidden")

    def test_published_event_cannot_be_replaced_by_ordinary_put(self):
        with self.Session() as db:
            event_id = db.query(api.Event.id).filter_by(title="خبر يمني منشور ومعتمد").scalar()
        response = self.client.put(f"/api/events/{event_id}", cookies=self._admin_cookie(), json={
            "title": "محتوى معدل قبل المراجعة",
        })
        self.assertEqual(response.status_code, 409)
        with self.Session() as db:
            row = db.get(api.Event, event_id)
            self.assertEqual(row.title, "خبر يمني منشور ومعتمد")
            self.assertEqual(row.workflow_status, "approved")
            self.assertEqual(row.ticker_status, "published")

    def test_unpublished_event_remains_editable_without_changing_workflow(self):
        with self.Session() as db:
            event_id = db.query(api.Event.id).filter_by(title="خبر يمني مخفي").scalar()
        response = self.client.put(f"/api/events/{event_id}", cookies=self._admin_cookie(), json={
            "title": "خبر غير منشور تم تحريره",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "خبر غير منشور تم تحريره")
        self.assertEqual(response.json()["workflow_status"], "review")
        self.assertEqual(response.json()["ticker_status"], "hidden")

    def test_admin_status_routes_require_valid_session(self):
        for path in ("/api/assessments", "/api/ingest/status"):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get(path, cookies={"yr_session": "invalid"}).status_code, 401)
            self.assertEqual(self.client.get(path, cookies=self._admin_cookie(expires_in=-1)).status_code, 401)
            self.assertEqual(self.client.get(path, cookies=self._admin_cookie()).status_code, 200)

    def test_event_delete_requires_admin_preserves_missing_semantics_and_audits(self):
        with self.Session() as db:
            event_id = db.query(api.Event.id).filter_by(title="خبر يمني مخفي").scalar()
        self.assertEqual(self.client.delete(f"/api/events/{event_id}").status_code, 401)
        with self.Session() as db:
            self.assertIsNotNone(db.get(api.Event, event_id))
        self.assertEqual(self.client.delete("/api/events/999999", cookies=self._admin_cookie()).status_code, 404)
        deleted = self.client.delete(f"/api/events/{event_id}", cookies=self._admin_cookie())
        self.assertEqual(deleted.status_code, 200)
        with self.Session() as db:
            self.assertIsNone(db.get(api.Event, event_id))
            self.assertEqual(db.query(api.Audit).filter(api.Audit.action == "حذف خبر").count(), 1)

    def test_import_does_not_create_database_or_apply_schema(self):
        self.assertFalse(Path(_IMPORT_DB_PATH).exists())

    def test_local_pages_assets_and_admin_login_contract(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("رادار اليمن | YOSIN Ar", home.text)
        admin_page = self.client.get("/admin")
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn("#login", admin_page.text)
        worker = self.client.get("/static/yosin-v1-live.js")
        self.assertEqual(worker.status_code, 200)
        self.assertIn("API v1", worker.text)
        bad = self.client.post("/api/login", data={"username": "test-admin", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        good = self.client.post(
            "/api/login",
            data={"username": "test-admin", "password": "test-only-password"},
            follow_redirects=False,
        )
        self.assertEqual(good.status_code, 303)
        self.assertIn("yr_session", good.headers.get("set-cookie", ""))
        authenticated = self.client.get("/api/me", cookies=good.cookies)
        self.assertEqual(authenticated.status_code, 200)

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
        adapters = {
            item["key"] for item in payload["items"]
            if item.get("provider_binding", {}).get("map_adapter_available")
        }
        self.assertEqual(adapters, {
            "civil_adsb", "red_sea_ais", "bab_el_mandeb_ais",
            "gulf_of_aden_ais", "arabian_sea_gulf_ais",
        })
        self.assertTrue(all(
            item["activation"] == "adapter_available_not_activated"
            for item in payload["items"] if item["key"] in adapters
        ))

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

    def test_layer_toggle_allows_public_ais_preference_without_private_key(self):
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
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["enabled"])
        self.assertEqual(response.json()["activation"], "not_connected")

    def test_layer_toggle_still_refuses_missing_private_provider_key(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-admin",
        })
        response = self.client.post(
            "/api/v1/maps/layers/military_aviation_feed/toggle",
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
        self.assertEqual(payload["events"]["total"], 1)
        self.assertEqual(payload["news"]["published"], 1)
        self.assertEqual(payload["alerts"]["active"], 1)
        self.assertEqual(payload["sources"]["registered"], 1)
        self.assertTrue(payload["generated_at"].endswith("+00:00"))


    def test_aviation_v1_adapter_reuses_real_provider_payload(self):
        provider_payload = {
            "states": [["abc123", "TEST01", None, None, None, 45.0, 15.0, 9000, False, 120, 90]],
            "count": 1, "source": "ADSB.lol", "source_url": "https://www.adsb.lol/",
            "status": "online", "updated_at": "2026-12-25T00:00:00+00:00",
            "cached": False,
        }
        with patch.object(api, "live_aircraft", new=AsyncMock(return_value=provider_payload)):
            response = self.client.get("/api/v1/tracks/aviation?lat=15.5&lon=47.5&radius=150")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["source"], "ADSB.lol")
        self.assertEqual(payload["items"][0][0], "abc123")

    def test_maritime_v1_adapter_reuses_openwaters_region_payload(self):
        provider_payload = {
            "vessels": [{"mmsi": "123456789", "latitude": 13.2, "longitude": 44.1}],
            "count": 1, "source": "Open Waters AIS", "status": "online",
            "updated_at": "2026-12-25T00:00:00+00:00", "cached": True,
        }
        with patch.object(api, "live_ais_openwaters_regions", new=AsyncMock(return_value=provider_payload)):
            response = self.client.get("/api/v1/tracks/maritime?area=bab_mandeb")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["mmsi"], "123456789")
        self.assertTrue(payload["cached"])

    def test_cameras_v1_adapter_reuses_openeye_catalog(self):
        provider_payload = {
            "items": [{"id": "cam-1", "lat": 13.0, "lon": 44.0}],
            "total": 1, "available": True, "source": "OpenEye public camera catalogue",
            "source_url": "https://openeye.cam/docs",
            "updated_at": "2026-12-25T00:00:00+00:00", "cached": False,
        }
        with patch.object(api, "live_public_cameras", new=AsyncMock(return_value=provider_payload)):
            response = self.client.get("/api/v1/cameras?west=42&south=12&east=46&north=16&zoom=6")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["status"], "online")
        self.assertEqual(payload["items"][0]["id"], "cam-1")

    def test_markets_v1_adapter_returns_database_backed_tickers(self):
        with self.Session() as db:
            db.add(api.TickerItem(
                channel="energy", headline="Brent daily reference",
                value="75.00", source_name="Test source",
                source_url="https://example.com/market",
                observed_at=api.datetime.now(api.timezone.utc).isoformat(),
                status="active",
            ))
            db.commit()
        response = self.client.get("/api/v1/markets")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["headline"], "Brent daily reference")

    def test_layer_preferences_reset_requires_admin_and_clears_signed_cookie(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-admin",
        })
        layer_token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "layers": {"usgs_earthquakes": True},
        })
        response = self.client.post(
            "/api/v1/maps/layers/reset",
            cookies={"yr_session": token, "yr_layer_state": layer_token},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["reset"])
        self.assertIn("yr_layer_state", response.headers.get("set-cookie", ""))


    def test_editorial_transition_adapter_uses_existing_publish_gate(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-editor",
        })
        with self.Session() as db:
            event_id = db.query(api.Event.id).filter(
                api.Event.title == "خبر يمني أولي"
            ).scalar()
        response = self.client.post(
            f"/api/v1/admin/news/{event_id}/transition",
            json={"decision": "approve", "channels": ["breaking"], "notes": "مراجعة اختبارية"},
            cookies={"yr_session": token},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["workflow_status"], "approved")
        self.assertEqual(response.json()["ticker_status"], "published")
        news = self.client.get("/api/v1/news").json()
        self.assertIn("خبر يمني أولي", [item["title"] for item in news["items"]])

    def test_ingest_run_rejects_unknown_source_before_upstream_access(self):
        token = api.signer.dumps({
            "exp": api.datetime.now(api.timezone.utc).timestamp() + 300,
            "user": "test-admin",
        })
        response = self.client.post(
            "/api/v1/ingest/run?source=unknown",
            cookies={"yr_session": token},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("غير مدعوم", response.json()["detail"])

    def test_ingest_run_requires_admin_session(self):
        response = self.client.post("/api/v1/ingest/run?source=rss")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
