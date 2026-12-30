from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import (
    EventDraftBody,
    EnabledBody,
    ImportBody,
    NewsCreateBody,
    NewsDraftBody,
    admin_events,
    admin_news,
    create_event_draft,
    create_news_draft,
    delete_event,
    delete_news,
    import_gdelt,
    import_rss,
    layers,
    publish_event,
    publish_news,
    reject_event,
    reject_news,
    sources,
    update_news_draft,
    update_event_draft,
    update_layer_setting,
    update_source_setting,
    administrator,
    content_reviewer,
    UserCreateBody,
    UserUpdateBody,
    create_user,
    update_user,
    public_timeline,
    LoginBody,
    login,
    logout,
    who_am_i,
    public_news,
)
from app.main import app
from app.models import AuditEntry, Base, Event, NewsItem, ProviderStatus, SourceSetting, User, utc_now
from app.security import hash_password


@pytest.fixture
def admin_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        admin = User(username="reviewer", password_hash="test-hash", role="admin", is_active=True)
        session.add(admin)
        session.commit()
        yield session, admin
    engine.dispose()


def test_new_news_is_review_only_until_admin_publishes(admin_session):
    db, admin = admin_session
    item = NewsItem(title="Original report", source_name="wire.example", source_url="https://wire.example/a", status="review")
    db.add(item); db.commit()
    assert admin_news(db, admin)["count"] == 1
    update_news_draft(item.id, NewsDraftBody(title="Edited report", summary="reviewed wording", category="news"), db, admin)
    assert item.title == "Edited report"
    published = publish_news(item.id, db, admin)
    assert published["news"]["status"] == "published"
    assert db.get(NewsItem, item.id).reviewed_by == admin.id
    assert db.scalar(select(AuditEntry.id).where(AuditEntry.target_id == str(item.id),
                                                 AuditEntry.action == "news_published")) is not None
    with pytest.raises(HTTPException) as conflict:
        update_news_draft(item.id, NewsDraftBody(title="changed", summary="", category="news"), db, admin)
    assert conflict.value.status_code == 409


def test_manual_gdelt_import_adds_only_review_records(admin_session, monkeypatch):
    db, admin = admin_session
    monkeypatch.setitem(__import__("app.api.v1", fromlist=["ADAPTERS"]).ADAPTERS, "gdelt", lambda **kwargs: {
        "state": "online", "records": [{"title": "A sourced headline", "url": "https://news.example/item", "domain": "news.example"}]
    })
    result = import_gdelt(ImportBody(query="Yemen"), db, admin)
    row = db.scalar(select(NewsItem).where(NewsItem.source_url == "https://news.example/item"))
    assert result["added_to_review"] == 1
    assert row.status == "review"
    assert db.scalar(select(AuditEntry.action).where(AuditEntry.action == "news_import_review")) is not None


def test_manual_rss_import_deduplicates_and_adds_only_review_records(admin_session, monkeypatch):
    db, admin = admin_session
    item = NewsItem(title="Already imported", source_name="feed", source_url="https://news.example/old", status="review")
    db.add(item); db.commit()
    module = __import__("app.api.v1", fromlist=["ADAPTERS"])
    monkeypatch.setitem(module.ADAPTERS, "rss", lambda **kwargs: {
        "state": "online", "records": [
            {"title": "Duplicate", "url": "https://news.example/old", "domain": "news.example"},
            {"title": "New sourced headline", "url": "https://news.example/new", "domain": "news.example",
             "summary": "Feed summary", "published_at": "2026-06-10T10:00:00+00:00"},
        ]
    })
    result = import_rss(db, admin)
    row = db.scalar(select(NewsItem).where(NewsItem.source_url == "https://news.example/new"))
    assert result["added_to_review"] == 1 and result["skipped"] == 1
    assert row.status == "review" and row.summary == "Feed summary"


def test_event_draft_is_not_public_until_reviewed(admin_session):
    db, admin = admin_session
    result = create_event_draft(EventDraftBody(title="Sourced incident", summary="checked source", latitude=15.0,
                                               longitude=45.0, source_url="https://source.example/report"), db, admin)
    event = db.get(Event, result["event"]["id"])
    assert event.status == "draft"
    assert admin_events(db, admin, "draft")["count"] == 1
    response = publish_event(event.id, db, admin)
    assert response["event"]["status"] == "published"
    assert event.reviewed_by == admin.id


def test_import_rejects_non_https_source_urls(admin_session, monkeypatch):
    db, admin = admin_session
    module = __import__("app.api.v1", fromlist=["ADAPTERS"])
    monkeypatch.setitem(module.ADAPTERS, "gdelt", lambda **kwargs: {
        "state": "online", "records": [{"title": "Unsafe source", "url": "http://news.example/item", "domain": "news.example"}]
    })
    result = import_gdelt(ImportBody(query="Yemen"), db, admin)
    assert result["added_to_review"] == 0
    assert result["skipped"] == 1
    assert db.scalar(select(NewsItem.id)) is None


def test_non_admin_role_is_denied_and_admin_routes_retain_role_dependency(admin_session):
    db, admin = admin_session
    analyst = User(username="analyst", password_hash="test-hash", role="analyst", is_active=True)
    db.add(analyst); db.commit()
    with pytest.raises(HTTPException) as denied:
        administrator(analyst)
    assert denied.value.status_code == 403
    protected = [route for route in app.routes if getattr(route, "path", "").startswith("/api/v1/admin/")]
    assert protected
    allowed = {administrator, content_reviewer}
    assert all(any(dependency.call in allowed for dependency in route.dependant.dependencies) for route in protected)


def test_reviewer_can_manage_content_but_analyst_cannot(admin_session):
    db, admin = admin_session
    reviewer = User(username="reviewer2", password_hash="test-hash", role="reviewer", is_active=True)
    analyst = User(username="analyst2", password_hash="test-hash", role="analyst", is_active=True)
    db.add_all([reviewer, analyst]); db.commit()
    assert content_reviewer(reviewer) is reviewer
    with pytest.raises(HTTPException) as denied:
        content_reviewer(analyst)
    assert denied.value.status_code == 403


def test_admin_user_management_hashes_password_and_protects_last_admin(admin_session):
    db, admin = admin_session
    created = create_user(UserCreateBody(username="new-reviewer", password="long-unique-test-password", role="reviewer"), db, admin)
    created_row = db.scalar(select(User).where(User.username == "new-reviewer"))
    assert created["user"]["role"] == "reviewer"
    assert created_row.password_hash != "long-unique-test-password"
    with pytest.raises(HTTPException) as last_admin:
        update_user(admin.id, UserUpdateBody(role="viewer", is_active=True), db, admin)
    assert last_admin.value.status_code == 409


def test_public_timeline_contains_only_published_rows(admin_session):
    db, admin = admin_session
    db.add_all([
        NewsItem(title="published", source_name="source", source_url="https://a.example/1", status="published"),
        NewsItem(title="review only", source_name="source", source_url="https://a.example/2", status="review"),
        Event(title="draft", source_url="https://a.example/3", status="draft"),
    ])
    db.commit()
    result = public_timeline(db)
    assert result["count"] == 1
    assert result["timeline"][0]["title"] == "published"


def request_with_session():
    return Request({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                    "method": "POST", "scheme": "http", "path": "/", "raw_path": b"/",
                    "query_string": b"", "headers": [], "client": ("local-test", 1),
                    "server": ("local-test", 80), "session": {}})


def test_login_sets_session_and_logout_clears_it(admin_session):
    db, _ = admin_session
    account = User(username="auth-user", password_hash=hash_password("local-password-phrase-123"), role="admin", is_active=True)
    db.add(account); db.commit()
    request = request_with_session()
    result = login(LoginBody(username="auth-user", password="local-password-phrase-123"), request, db)
    assert result["authenticated"] is True
    assert request.session["user_id"] == account.id
    assert who_am_i(request, db)["authenticated"] is True
    logout(request)
    assert request.session == {}


def test_public_news_never_returns_review_rows(admin_session):
    db, _ = admin_session
    db.add_all([
        NewsItem(title="public", source_name="s", source_url="https://s.example/public", status="published"),
        NewsItem(title="internal review", source_name="s", source_url="https://s.example/review", status="review"),
    ])
    db.commit()
    result = public_news(db)
    assert [item["title"] for item in result["news"]] == ["public"]
    assert all("reviewed_by" not in item for item in result["news"])


def test_news_create_reject_publish_and_delete_are_persisted_and_audited(admin_session):
    db, admin = admin_session
    created = create_news_draft(NewsCreateBody(
        title="Sourced report", source_name="Wire", source_url="https://wire.example/report",
        summary="Needs review", category="news",
    ), db, admin)
    news_id = created["news"]["id"]
    assert db.get(NewsItem, news_id).status == "review"
    rejected = create_news_draft(NewsCreateBody(
        title="Rejected report", source_name="Wire", source_url="https://wire.example/rejected",
    ), db, admin)
    rejected_id = rejected["news"]["id"]
    assert reject_news(rejected_id, db, admin)["news"]["status"] == "rejected"
    assert [row["id"] for row in public_news(db)["news"]] == []
    assert publish_news(news_id, db, admin)["news"]["status"] == "published"
    assert [row["id"] for row in public_news(db)["news"]] == [news_id]
    assert delete_news(news_id, db, admin) == {"deleted": True}
    assert db.get(NewsItem, news_id) is None
    assert db.scalar(select(AuditEntry.id).where(AuditEntry.action == "news_deleted",
                                                 AuditEntry.target_id == str(news_id))) is not None


def test_events_can_be_edited_rejected_published_and_deleted_with_audit(admin_session):
    db, admin = admin_session
    created = create_event_draft(EventDraftBody(
        title="Initial", summary="Draft", latitude=15.0, longitude=45.0,
        source_url="https://source.example/event",
    ), db, admin)
    event_id = created["event"]["id"]
    updated = update_event_draft(event_id, EventDraftBody(
        title="Updated", summary="Edited before review", latitude=15.1, longitude=45.1,
        source_url="https://source.example/event-v2",
    ), db, admin)
    assert updated["event"]["title"] == "Updated"
    assert publish_event(event_id, db, admin)["event"]["status"] == "published"
    with pytest.raises(HTTPException) as immutable:
        update_event_draft(event_id, EventDraftBody(
            title="Late edit", source_url="https://source.example/event-v3",
        ), db, admin)
    assert immutable.value.status_code == 409
    rejected = create_event_draft(EventDraftBody(
        title="Reject me", source_url="https://source.example/reject",
    ), db, admin)
    rejected_id = rejected["event"]["id"]
    assert reject_event(rejected_id, db, admin)["event"]["status"] == "rejected"
    assert delete_event(event_id, db, admin) == {"deleted": True}
    assert db.get(Event, event_id) is None
    assert db.scalar(select(AuditEntry.id).where(AuditEntry.action == "event_deleted",
                                                 AuditEntry.target_id == str(event_id))) is not None


def test_admin_source_and_layer_controls_persist_and_gate_requests(admin_session, monkeypatch):
    db, admin = admin_session
    import app.api.v1 as api_v1

    result = update_source_setting("usgs", EnabledBody(enabled=False), db, admin)
    assert result == {"provider_id": "usgs", "enabled": False}
    usgs = next(row for row in sources(db)["sources"] if row["id"] == "usgs")
    assert usgs["enabled"] is False
    checked_at = utc_now() - timedelta(minutes=5)
    db.add(ProviderStatus(provider_id="usgs", state="online", is_live=True, record_count=1,
                          message="previous check", last_checked_at=checked_at, last_success_at=checked_at))
    db.commit()
    usgs = next(row for row in sources(db)["sources"] if row["id"] == "usgs")
    assert usgs["state"] == "disabled_by_admin" and usgs["is_live"] is False
    assert usgs["last_success_at"] is not None
    assert 290 <= usgs["age_seconds"] <= 310
    with pytest.raises(HTTPException) as blocked:
        api_v1.provider_snapshot_live("usgs", db)
    assert blocked.value.status_code == 403
    update_source_setting("usgs", EnabledBody(enabled=True), db, admin)
    monkeypatch.setitem(api_v1.ADAPTERS, "usgs", lambda: {
        "provider": "usgs", "state": "connected_empty", "count": 0,
        "records": [], "fetched_at": "2026-06-10T00:00:00+00:00", "detail": "Test adapter response",
    })
    assert api_v1.provider_snapshot_live("usgs", db)["state"] == "connected_empty"
    persisted = db.get(ProviderStatus, "usgs")
    assert persisted is not None and persisted.state == "connected_empty" and persisted.is_live is True
    from app.providers.catalog import clear_provider_status

    clear_provider_status()
    restored = next(row for row in sources(db)["sources"] if row["id"] == "usgs")
    assert restored["state"] == "connected_empty"
    assert restored["health"] == "connected_empty"
    assert restored["connection_state"] == "not_verified_in_process"
    assert restored["is_live"] is False
    assert restored["last_checked_at"] is not None

    enabled = update_layer_setting("usgs_earthquakes", EnabledBody(enabled=True), db, admin)
    assert enabled["enabled"] is True and enabled["provider_id"] == "usgs"
    layer = next(row for row in layers(db)["layers"] if row["key"] == "usgs_earthquakes")
    assert layer["enabled"] is True
    with pytest.raises(HTTPException) as unsupported:
        update_layer_setting("geopolitical_incidents", EnabledBody(enabled=True), db, admin)
    assert unsupported.value.status_code == 409
    assert db.scalar(select(SourceSetting.is_enabled).where(SourceSetting.provider_id == "usgs")) is True
