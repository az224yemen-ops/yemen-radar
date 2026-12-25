"""Isolated SQLite contract tests for the additive YOSIN Ar v1 API."""
import os
from datetime import datetime, timezone

os.environ.setdefault("YOSIN_PREVIEW_MODE", "1")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_yosin_preview.db")
os.environ.setdefault("SECRET_KEY", "preview-test-secret-not-for-production")

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import (
    app, Base, engine, SessionLocal, Event,
    get_ui_session_id, require_ui_csrf,
)

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def prepare_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def test_versioned_read_routes_are_registered():
    paths = {route.path for route in app.routes}
    expected = {
        "/api/v1/session",
        "/api/v1/events",
        "/api/v1/news",
        "/api/v1/tracks/aviation",
        "/api/v1/tracks/maritime",
        "/api/v1/cameras",
    }
    assert expected.issubset(paths)


def test_public_v1_news_only_returns_approved_and_published():
    db = SessionLocal()
    try:
        db.query(Event).delete()
        now = datetime.now(timezone.utc).isoformat()
        approved = Event(
            title="خبر يمني معتمد للاختبار",
            workflow_status="approved",
            ticker_status="published",
            published_at=now,
            event_at=now,
        )
        review = Event(
            title="خبر قيد المراجعة لا يجب نشره",
            workflow_status="review",
            ticker_status="hidden",
            published_at=now,
            event_at=now,
        )
        hidden = Event(
            title="خبر معتمد لكنه غير منشور",
            workflow_status="approved",
            ticker_status="hidden",
            published_at=now,
            event_at=now,
        )
        db.add_all([approved, review, hidden])
        db.commit()
        approved_id = approved.id
    finally:
        db.close()

    response = client.get("/api/v1/news?lang=ar")
    assert response.status_code == 200
    rows = response.json()
    assert [row["id"] for row in rows] == [approved_id]


def test_ui_session_is_signed_and_csrf_is_bound_to_it():
    response = client.get("/api/v1/session")
    assert response.status_code == 200
    payload = response.json()
    session_cookie = response.cookies.get("yr_ui_session")
    csrf_cookie = response.cookies.get("yr_ui_csrf")
    assert session_cookie and csrf_cookie
    assert payload["csrf_token"] == csrf_cookie

    cookie_header = (
        f"yr_ui_session={session_cookie}; yr_ui_csrf={csrf_cookie}"
    ).encode()
    request = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/test",
        "headers": [
            (b"cookie", cookie_header),
            (b"x-csrf-token", csrf_cookie.encode()),
        ],
    })
    session_id = get_ui_session_id(request)
    assert session_id == payload["session_id"]
    assert require_ui_csrf(request) == session_id


def test_csrf_rejects_missing_or_mismatched_header():
    response = client.get("/api/v1/session")
    session_cookie = response.cookies.get("yr_ui_session")
    csrf_cookie = response.cookies.get("yr_ui_csrf")
    request = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/test",
        "headers": [
            (b"cookie", f"yr_ui_session={session_cookie}; yr_ui_csrf={csrf_cookie}".encode()),
            (b"x-csrf-token", b"tampered"),
        ],
    })
    with pytest.raises(HTTPException) as exc:
        require_ui_csrf(request)
    assert exc.value.status_code == 403

# Root pytest.ini keeps this application contract suite separate from nested preview tests.
