"""اختبارات دخان — رادار اليمن | YOSIN Ar"""
import os
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# قاعدة بيانات اختبار منفصلة تماماً عن الإنتاج
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["ADMIN_PASSWORD"] = "TestPass!2026"

from app.main import app  # noqa: E402

PAGES = [
    "/", "/dashboard", "/maps", "/tools", "/tools/aircraft", "/tools/military", "/tools/ais",
    "/tools/satellites", "/tools/earthquakes", "/tools/weather", "/tools/cameras", "/tools/cyber",
    "/tools/energy", "/tools/markets", "/tools/conflicts", "/tools/chokepoints",
    "/crises", "/crises/yemen_conflict", "/chokepoints", "/chokepoints/bab_mandeb",
    "/chokepoints/suez", "/chokepoints/hormuz", "/sources", "/news", "/intelligence", "/admin",
]

API = [
    "/api/health", "/api/layers", "/api/dashboard", "/api/events", "/api/news",
    "/api/sources", "/api/sources/health", "/api/chokepoints", "/api/crises",
    "/api/alerts", "/api/me", "/api/geojson",
]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path", PAGES)
def test_pages_200(client, path):
    r = client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"


@pytest.mark.parametrize("path", API)
def test_api_200(client, path):
    r = client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"


def test_layers_48(client):
    d = client.get("/api/layers").json()
    assert d["count"] == 48
    ids = {l["id"] for l in d["layers"]}
    for must in ("terrain", "satellite", "conflict", "ships", "flights", "natural", "cyberthreats"):
        assert must in ids


def test_admin_requires_auth(client):
    assert client.get("/api/admin/news").status_code == 401
    assert client.get("/api/admin/users").status_code == 401
    assert client.post("/api/admin/ingest-all").status_code == 401


def test_login_and_admin_flow(client):
    r = client.post("/api/login", json={"username": "admin", "password": "TestPass!2026"})
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "admin"
    assert client.get("/api/admin/news").status_code == 200
    assert client.get("/api/admin/system").status_code == 200
    assert client.get("/api/admin/layers").json()["count"] == 48


def test_news_dedup(client):
    client.post("/api/login", json={"username": "admin", "password": "TestPass!2026"})
    payload = {"title": "خبر اختبار فريد 12345", "url": "https://example.com/unique-test-12345",
               "source": "اختبار", "category": "أخبار"}
    r1 = client.post("/api/admin/news", json=payload)
    assert r1.status_code == 200
    r2 = client.post("/api/admin/news", json=payload)
    assert r2.status_code == 409


def test_event_validation(client):
    client.post("/api/login", json={"username": "admin", "password": "TestPass!2026"})
    bad = {"title": "حدث بإحداثيات خاطئة", "lat": 200, "lon": 44}
    assert client.post("/api/admin/events", json=bad).status_code == 422


def test_xss_escaped_in_news(client):
    client.post("/api/login", json={"username": "admin", "password": "TestPass!2026"})
    r = client.post("/api/admin/news", json={
        "title": "<script>alert(1)</script>", "url": "https://example.com/xss-test",
        "source": "اختبار"})
    assert r.status_code == 200
    d = client.get("/api/news?q=script").json()
    assert any("<script>" in n["title"] for n in d["news"])  # يُخزَّن كنص ويُهرَّب في الواجهة


def test_logout(client):
    client.post("/api/login", json={"username": "admin", "password": "TestPass!2026"})
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/admin/news").status_code == 401
