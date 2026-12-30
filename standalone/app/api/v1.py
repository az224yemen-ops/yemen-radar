from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session, probe_database
from app.database import engine as database_engine
from app.models import AuditEntry, Event, NewsItem, User
from app.providers.adapters import ADAPTERS
from app.providers.catalog import provider_snapshot, record_provider_result
from app.security import hash_password, verify_password


router = APIRouter(prefix="/api/v1")
SessionDep = Annotated[Session, Depends(get_session)]


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class ImportBody(BaseModel):
    query: str = Field(default="Yemen", min_length=1, max_length=100)


class NewsDraftBody(BaseModel):
    title: str = Field(min_length=1, max_length=700)
    summary: str = Field(default="", max_length=12000)
    category: str = Field(default="unclassified", min_length=1, max_length=80)


class EventDraftBody(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(default="", max_length=12000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    source_url: str = Field(min_length=1, max_length=2000)


class UserCreateBody(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=1024)
    role: str = Field(default="reviewer", pattern="^(admin|analyst|reviewer|viewer)$")


class UserUpdateBody(BaseModel):
    role: str = Field(pattern="^(admin|analyst|reviewer|viewer)$")
    is_active: bool


def _public_user(user: User) -> dict[str, object]:
    return {"id": user.id, "username": user.username, "role": user.role}


def current_user(request: Request, db: SessionDep) -> User:
    user_id = request.session.get("user_id")
    if not isinstance(user_id, int):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        request.session.clear()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return user


def administrator(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required")
    return user


def content_reviewer(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role not in {"admin", "reviewer"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Reviewer role required")
    return user


@router.get("/healthz")
def health() -> dict[str, object]:
    """Report a read-only connectivity and ORM-schema check without exposing secrets."""
    result = probe_database(database_engine)
    if result["database"] != "connected" or result["schema"] != "ready":
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail={"message": "Database or application schema is not ready", **result})
    return {"ok": True, "service": "YOSIN Ar", **result}


@router.get("/layers")
def layers() -> dict[str, object]:
    path = Path(__file__).resolve().parents[2] / "config" / "layers.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail="Layer manifest unavailable") from exc
    usable_layers = {"usgs_earthquakes", "civil_adsb"}
    items = [
        {**item,
         "connection_state": "available_on_demand" if item.get("key") in usable_layers else "not_connected",
         "adapter_available": item.get("key") in usable_layers,
         "is_live": False}
        for item in manifest.get("layers", [])
    ]
    return {"schema_version": manifest.get("schema_version"), "expected_count": manifest.get("locked_count"),
            "count": len(items), "layers": items}


@router.get("/sources")
def sources() -> dict[str, object]:
    items = provider_snapshot()
    return {"count": len(items), "sources": items}


@router.get("/providers/{provider_id}/snapshot")
def provider_snapshot_live(provider_id: str) -> dict[str, object]:
    """Fetch one allow-listed public provider on explicit user request only."""
    adapter = ADAPTERS.get(provider_id)
    if adapter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Provider is not configured for direct access")
    result = adapter()
    record_provider_result(result)
    return result


@router.get("/events")
def public_events(db: SessionDep) -> dict[str, object]:
    rows = db.scalars(select(Event).where(Event.status == "published").order_by(Event.created_at.desc()).limit(200)).all()
    return {"count": len(rows), "events": [
        {"id": row.id, "title": row.title, "summary": row.summary, "latitude": row.latitude,
         "longitude": row.longitude, "source_url": row.source_url, "created_at": row.created_at.isoformat()}
        for row in rows
    ]}


@router.get("/news")
def public_news(db: SessionDep) -> dict[str, object]:
    rows = db.scalars(select(NewsItem).where(NewsItem.status == "published").order_by(NewsItem.received_at.desc()).limit(100)).all()
    return {"count": len(rows), "news": [
        {"id": row.id, "title": row.title, "source_name": row.source_name, "source_url": row.source_url,
         "summary": row.summary, "category": row.category,
         "published_at": row.published_at.isoformat() if row.published_at else None,
         "received_at": row.received_at.isoformat()}
        for row in rows
    ]}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, db: SessionDep) -> dict[str, object]:
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    request.session.clear()
    request.session["user_id"] = user.id
    db.add(AuditEntry(actor_id=user.id, action="login", target_type="session"))
    db.commit()
    return {"authenticated": True, "user": _public_user(user)}


@router.get("/auth/me")
def who_am_i(request: Request, db: SessionDep) -> dict[str, object]:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if isinstance(user_id, int) else None
    if user is None or not user.is_active:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": _public_user(user)}


@router.post("/auth/logout")
def logout(request: Request) -> dict[str, bool]:
    request.session.clear()
    return {"authenticated": False}


@router.get("/admin/overview")
def admin_overview(db: SessionDep, user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    events = db.scalar(select(func.count(Event.id))) or 0
    news = db.scalar(select(func.count(NewsItem.id))) or 0
    review = db.scalar(select(func.count(NewsItem.id)).where(NewsItem.status == "review")) or 0
    return {"user": _public_user(user), "counts": {"events": events, "news": news, "news_in_review": review},
            "message": "تظهر هنا بيانات قاعدة المنصة الجديدة فقط."}


def _admin_news_row(row: NewsItem) -> dict[str, object]:
    return {"id": row.id, "title": row.title, "source_name": row.source_name, "source_url": row.source_url,
            "summary": row.summary, "category": row.category, "status": row.status,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "received_at": row.received_at.isoformat()}


@router.get("/admin/news")
def admin_news(db: SessionDep, user: Annotated[User, Depends(content_reviewer)],
               status_filter: str = "review") -> dict[str, object]:
    if status_filter not in {"review", "published", "draft"}:
        raise HTTPException(status_code=400, detail="Unsupported news status")
    rows = db.scalars(select(NewsItem).where(NewsItem.status == status_filter)
                      .order_by(NewsItem.received_at.desc()).limit(300)).all()
    return {"count": len(rows), "news": [_admin_news_row(row) for row in rows]}


@router.post("/admin/news/import/gdelt")
def import_gdelt(body: ImportBody, db: SessionDep,
                 user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    result = ADAPTERS["gdelt"](query=body.query, use_cache=False)
    if result["state"] not in {"online", "connected_empty"}:
        raise HTTPException(status_code=502, detail=f"GDELT import unavailable: {result['state']}")
    added = 0
    skipped = 0
    for item in result["records"]:
        url = item.get("url")
        title = item.get("title")
        parsed = urlparse(url if isinstance(url, str) else "")
        if not isinstance(title, str) or not title.strip() or parsed.scheme != "https" or not parsed.netloc:
            skipped += 1
            continue
        if db.scalar(select(NewsItem.id).where(NewsItem.source_url == url)) is not None:
            skipped += 1
            continue
        published_at = None
        raw_date = item.get("published_at")
        if isinstance(raw_date, str):
            try:
                published_at = datetime.strptime(raw_date, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                published_at = None
        db.add(NewsItem(title=str(title)[:700], source_name=str(item.get("domain") or "GDELT")[:240],
                        source_url=url, summary="", category="unclassified", status="review",
                        published_at=published_at))
        added += 1
    db.add(AuditEntry(actor_id=user.id, action="news_import_review", target_type="news",
                      detail=f"provider=gdelt query={body.query!r} added={added} skipped={skipped}"))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"provider": "gdelt", "state": result["state"], "added_to_review": added, "skipped": skipped}


@router.patch("/admin/news/{news_id}")
def update_news_draft(news_id: int, body: NewsDraftBody, db: SessionDep,
                      user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(NewsItem, news_id)
    if row is None:
        raise HTTPException(status_code=404, detail="News item not found")
    if row.status != "review":
        raise HTTPException(status_code=409, detail="Only review items may be edited")
    if not body.title.strip() or not body.category.strip():
        raise HTTPException(status_code=422, detail="Title and category cannot be blank")
    row.title, row.summary, row.category = body.title.strip(), body.summary.strip(), body.category.strip()
    db.add(AuditEntry(actor_id=user.id, action="news_draft_updated", target_type="news", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"news": _admin_news_row(row)}


@router.post("/admin/news/{news_id}/publish")
def publish_news(news_id: int, db: SessionDep,
                 user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(NewsItem, news_id)
    if row is None:
        raise HTTPException(status_code=404, detail="News item not found")
    if row.status != "review":
        raise HTTPException(status_code=409, detail="Only review items may be approved")
    row.status, row.reviewed_by = "published", user.id
    db.add(AuditEntry(actor_id=user.id, action="news_published", target_type="news", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"news": _admin_news_row(row)}


@router.post("/admin/events")
def create_event_draft(body: EventDraftBody, db: SessionDep,
                       user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    parsed = urlparse(body.source_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise HTTPException(status_code=422, detail="Event source_url must be HTTPS")
    if not body.title.strip() or ((body.latitude is None) != (body.longitude is None)):
        raise HTTPException(status_code=422, detail="Provide a title and either both coordinates or neither")
    row = Event(title=body.title.strip(), summary=body.summary.strip(), latitude=body.latitude,
                longitude=body.longitude, source_url=body.source_url, status="draft", reviewed_by=None)
    db.add(row)
    try:
        db.flush()
        db.add(AuditEntry(actor_id=user.id, action="event_draft_created", target_type="event", target_id=str(row.id)))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"event": {"id": row.id, "title": row.title, "status": row.status}}


@router.get("/admin/events")
def admin_events(db: SessionDep, user: Annotated[User, Depends(content_reviewer)],
                 status_filter: str = "draft") -> dict[str, object]:
    if status_filter not in {"draft", "published"}:
        raise HTTPException(status_code=400, detail="Unsupported event status")
    rows = db.scalars(select(Event).where(Event.status == status_filter)
                      .order_by(Event.created_at.desc()).limit(300)).all()
    return {"count": len(rows), "events": [
        {"id": row.id, "title": row.title, "summary": row.summary, "latitude": row.latitude,
         "longitude": row.longitude, "source_url": row.source_url, "status": row.status,
         "created_at": row.created_at.isoformat()}
        for row in rows
    ]}


@router.post("/admin/events/{event_id}/publish")
def publish_event(event_id: int, db: SessionDep,
                  user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(Event, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft events may be published")
    row.status, row.reviewed_by = "published", user.id
    db.add(AuditEntry(actor_id=user.id, action="event_published", target_type="event", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"event": {"id": row.id, "title": row.title, "status": row.status}}


@router.get("/admin/audit")
def admin_audit(db: SessionDep, user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    rows = db.scalars(select(AuditEntry).order_by(AuditEntry.created_at.desc()).limit(200)).all()
    return {"count": len(rows), "entries": [
        {"id": row.id, "actor_id": row.actor_id, "action": row.action, "target_type": row.target_type,
         "target_id": row.target_id, "created_at": row.created_at.isoformat()}
        for row in rows
    ]}


@router.get("/admin/users")
def admin_users(db: SessionDep, user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    rows = db.scalars(select(User).order_by(User.username.asc()).limit(500)).all()
    return {"count": len(rows), "users": [_public_user(row) | {"is_active": row.is_active} for row in rows]}


@router.post("/admin/users", status_code=201)
def create_user(body: UserCreateBody, db: SessionDep,
                user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    username = body.username.strip()
    if not username:
        raise HTTPException(status_code=422, detail="Username cannot be blank")
    row = User(username=username, password_hash=hash_password(body.password), role=body.role, is_active=True)
    db.add(row)
    try:
        db.flush()
        db.add(AuditEntry(actor_id=user.id, action="user_created", target_type="user", target_id=str(row.id)))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists") from exc
    except Exception:
        db.rollback()
        raise
    return {"user": _public_user(row) | {"is_active": row.is_active}}


@router.patch("/admin/users/{user_id}")
def update_user(user_id: int, body: UserUpdateBody, db: SessionDep,
                actor: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    admins = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True)).with_for_update()).all()
    row = db.get(User, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    if row.id == actor.id and (body.role != "admin" or not body.is_active):
        raise HTTPException(status_code=409, detail="You cannot disable or demote your own active session")
    removes_active_admin = row.role == "admin" and row.is_active and (body.role != "admin" or not body.is_active)
    if removes_active_admin and len(admins) <= 1:
        raise HTTPException(status_code=409, detail="The last active administrator cannot be disabled or demoted")
    row.role, row.is_active = body.role, body.is_active
    db.add(AuditEntry(actor_id=actor.id, action="user_access_updated", target_type="user", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"user": _public_user(row) | {"is_active": row.is_active}}


@router.get("/timeline")
def public_timeline(db: SessionDep) -> dict[str, object]:
    event_rows = db.scalars(select(Event).where(Event.status == "published")
                            .order_by(Event.created_at.desc()).limit(100)).all()
    news_rows = db.scalars(select(NewsItem).where(NewsItem.status == "published")
                           .order_by(NewsItem.received_at.desc()).limit(100)).all()
    entries: list[dict[str, object]] = []
    for row in event_rows:
        entries.append({"kind": "event", "id": row.id, "title": row.title, "summary": row.summary,
                        "source_url": row.source_url, "_moment": row.created_at,
                        "latitude": row.latitude, "longitude": row.longitude})
    for row in news_rows:
        moment = row.published_at or row.received_at
        entries.append({"kind": "news", "id": row.id, "title": row.title, "summary": row.summary,
                        "source_url": row.source_url, "_moment": moment,
                        "latitude": None, "longitude": None})
    def sort_time(item: dict[str, object]) -> float:
        moment = item["_moment"]
        if not isinstance(moment, datetime):
            return 0
        return moment.replace(tzinfo=timezone.utc).timestamp() if moment.tzinfo is None else moment.timestamp()
    entries.sort(key=sort_time, reverse=True)
    timeline = [{**{key: value for key, value in item.items() if key != "_moment"},
                 "occurred_at": item["_moment"].isoformat()} for item in entries[:150]]
    return {"count": len(timeline), "timeline": timeline}
