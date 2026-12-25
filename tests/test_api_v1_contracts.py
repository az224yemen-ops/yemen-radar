"""Isolated SQLite contract tests for the additive YOSIN Ar API v1 adapters.

Run with: python -m unittest discover -s tests -v
The app module is imported with a temporary SQLite URL; request dependencies
are then overridden with a fresh in-memory SQLite database per test case.
"""
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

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
        self.assertEqual(payload["events"]["total"], 3)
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



    def test_legacy_layer_catalog_preserves_48_ids_without_false_live_labels(self):
        response = self.client.get("/api/layers")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 48)
        self.assertEqual(len(payload["layers"]), 48)
        by_id = {item["id"]: item for item in payload["layers"]}
        self.assertEqual(len(by_id), 48)
        self.assertEqual(by_id["flights"]["connection_state"], "adapter_available_not_health_checked")
        self.assertEqual(by_id["ships"]["connection_state"], "adapter_available_not_health_checked")
        self.assertFalse(by_id["flights"]["enabled"])
        self.assertFalse(by_id["ships"]["enabled"])
        self.assertTrue(all(
            item["kind"] not in ("live", "hybrid")
            for item in payload["layers"]
            if item["id"] not in ("flights", "ships") and item["kind"] != "base"
        ))

    def test_legacy_flights_layer_converts_only_real_provider_positions(self):
        provider_payload = {
            "states": [["abc123", "TEST01", None, None, None, 45.0, 15.0, 9000, False, 120, 90]],
            "count": 1, "source": "ADSB.lol", "source_url": "https://www.adsb.lol/",
            "status": "online", "updated_at": "2026-12-25T00:00:00+00:00",
            "cached": False,
        }
        with patch.object(api, "live_aircraft", new=AsyncMock(return_value=provider_payload)):
            response = self.client.get("/api/layers/flights/data")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["items"][0]["title"], "TEST01")
        self.assertEqual(payload["items"][0]["lat"], 15.0)
        self.assertEqual(payload["items"][0]["lon"], 45.0)
        self.assertEqual(payload["status"], "online")

    def test_legacy_unsupported_layer_returns_empty_not_synthetic_items(self):
        response = self.client.get("/api/layers/drones/data")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["status"], "not_connected")
        self.assertIn("لم تُعرض بيانات تقديرية", payload["notice"])

if __name__ == "__main__":
    unittest.main()
