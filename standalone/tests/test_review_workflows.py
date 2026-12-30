from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import (
    EventDraftBody,
    ImportBody,
    NewsDraftBody,
    admin_events,
    admin_news,
    create_event_draft,
    import_gdelt,
    publish_event,
    publish_news,
    update_news_draft,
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
from app.models import AuditEntry, Base, Event, NewsItem, User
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
