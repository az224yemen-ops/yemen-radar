from __future__ import annotations

import json
import threading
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
from app.models import AuditEntry, Event, LayerSetting, NewsItem, ProviderStatus, SourceSetting, User, utc_now
from app.providers.adapters import ADAPTERS
from app.providers.catalog import (
    LAYER_PROVIDER_BINDINGS,
    PROVIDERS,
    checked_at_datetime,
    freshness_seconds,
    provider_snapshot,
    record_provider_result,
    result_is_fresh,
)
from app.security import hash_password, verify_password


router = APIRouter(prefix="/api/v1")
SessionDep = Annotated[Session, Depends(get_session)]
_PROVIDER_REQUEST_LOCKS = {provider_id: threading.Lock() for provider_id in ADAPTERS}

# Geographic viewports for navigation only. They are overlapping map windows,
# not sovereignty or administrative boundary geometries.
REGION_VIEWPORTS: tuple[dict[str, object], ...] = (
    {"id": "yemen", "name": "اليمن", "west": 42.0, "south": 11.5, "east": 55.5, "north": 19.5},
    {"id": "red-sea", "name": "البحر الأحمر", "west": 32.0, "south": 11.0, "east": 44.5, "north": 30.5},
    {"id": "bab-al-mandab", "name": "باب المندب", "west": 42.0, "south": 11.0, "east": 44.5, "north": 14.0},
    {"id": "gulf-of-aden", "name": "خليج عدن", "west": 43.0, "south": 10.0, "east": 55.5, "north": 16.0},
)


def _same_provider_check(left: object, right: object) -> bool:
    first = checked_at_datetime(left)
    second = checked_at_datetime(right)
    return bool(first and second and abs((first - second).total_seconds()) < 0.001)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class ImportBody(BaseModel):
    query: str = Field(default="Yemen", min_length=1, max_length=100)


class NewsDraftBody(BaseModel):
    title: str = Field(min_length=1, max_length=700)
    summary: str = Field(default="", max_length=12000)
    category: str = Field(default="unclassified", min_length=1, max_length=80)


class NewsCreateBody(NewsDraftBody):
    source_name: str = Field(min_length=1, max_length=240)
    source_url: str = Field(min_length=1, max_length=2000)


class EventDraftBody(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(default="", max_length=12000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    source_url: str = Field(min_length=1, max_length=2000)


class EnabledBody(BaseModel):
    enabled: bool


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
def layers(db: SessionDep) -> dict[str, object]:
    path = Path(__file__).resolve().parents[2] / "config" / "layers.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail="Layer manifest unavailable") from exc
    controls = {row.layer_key: row.is_enabled for row in db.scalars(select(LayerSetting)).all()}
    source_controls = {row.provider_id: row.is_enabled for row in db.scalars(select(SourceSetting)).all()}
    provider_statuses = {row.provider_id: row for row in db.scalars(select(ProviderStatus)).all()}
    runtime_statuses = {item["id"]: item for item in provider_snapshot()}
    items = []
    for item in manifest.get("layers", []):
        layer_key = item.get("key")
        provider_id = LAYER_PROVIDER_BINDINGS.get(layer_key)
        adapter_available = provider_id in ADAPTERS
        source_enabled = bool(source_controls.get(provider_id, True)) if adapter_available else False
        provider_status = provider_statuses.get(provider_id) if adapter_available else None
        runtime_status = runtime_statuses.get(provider_id) if adapter_available else None
        checked_at = provider_status.last_checked_at if provider_status is not None else None
        runtime_matches = bool(provider_status and runtime_status and _same_provider_check(
            checked_at, runtime_status.get("last_checked_at")
        ))
        fresh = bool(provider_status and result_is_fresh(provider_id, checked_at))
        geographic_count = runtime_status.get("geographic_record_count") if runtime_matches else None
        if not adapter_available:
            connection_state = "not_connected"
        elif not source_enabled:
            connection_state = "disabled_by_admin"
        elif provider_status is not None:
            connection_state = (
                "stale" if not fresh else provider_status.state if runtime_matches else "not_verified_in_process"
            )
        else:
            connection_state = "available_on_demand"

        layer = {
            **item,
            "provider_id": provider_id,
            "connection_state": connection_state,
            "adapter_available": bool(adapter_available),
            "controllable": bool(adapter_available),
            "enabled": (
                bool(controls.get(layer_key, item.get("default_enabled", False)))
                and source_enabled
            ) if adapter_available else False,
            "is_live": bool(
                adapter_available and source_enabled and provider_status and provider_status.is_live
                and fresh and runtime_matches and geographic_count and geographic_count > 0
            ),
        }
        if provider_status is not None:
            layer.update({
                "health": provider_status.state,
                "last_checked_at": provider_status.last_checked_at.isoformat(),
                "last_success_at": provider_status.last_success_at.isoformat() if provider_status.last_success_at else None,
                "record_count": provider_status.record_count,
                "geographic_record_count": geographic_count,
                "freshness_seconds": freshness_seconds(provider_id),
            })
        items.append(layer)
    return {"schema_version": manifest.get("schema_version"), "expected_count": manifest.get("locked_count"),
            "count": len(items), "layers": items}


@router.get("/sources")
def sources(db: SessionDep) -> dict[str, object]:
    controls = {row.provider_id: row.is_enabled for row in db.scalars(select(SourceSetting)).all()}
    status_rows = {row.provider_id: row for row in db.scalars(select(ProviderStatus)).all()}
    runtime_statuses = {item["id"]: item for item in provider_snapshot()}
    items = []
    for item in runtime_statuses.values():
        status_row = status_rows.get(item["id"])
        enabled = bool(controls.get(item["id"], item["adapter_available"]))
        row = {
            **item,
            "enabled": enabled,
            "controllable": item["id"] in ADAPTERS,
        }
        if status_row is not None:
            checked_at = status_row.last_checked_at
            if checked_at.tzinfo is None:
                checked_at = checked_at.replace(tzinfo=timezone.utc)
            age_seconds = max(0, int((utc_now() - checked_at).total_seconds()))
            fresh = result_is_fresh(item["id"], checked_at)
            runtime_matches = _same_provider_check(checked_at, item.get("last_checked_at"))
            connection_state = (
                "disabled_by_admin" if not enabled else
                "stale" if not fresh else
                status_row.state if runtime_matches else "not_verified_in_process"
            )
            row.update({
                "state": status_row.state if enabled else "disabled_by_admin",
                "health": status_row.state,
                "connection_state": connection_state,
                "is_live": bool(enabled and fresh and runtime_matches and status_row.is_live),
                "record_count": status_row.record_count,
                "geographic_record_count": item.get("geographic_record_count") if runtime_matches else None,
                "message": status_row.message if enabled else "عُطّل الطلب المباشر إداريًا؛ أوقات النجاح السابقة تاريخية.",
                "last_checked_at": status_row.last_checked_at.isoformat(),
                "age_seconds": age_seconds,
                "freshness_seconds": freshness_seconds(item["id"]),
                "last_success_at": status_row.last_success_at.isoformat() if status_row.last_success_at else None,
                "last_failure_at": status_row.last_failure_at.isoformat() if status_row.last_failure_at else None,
            })
        elif not enabled:
            row.update({"state": "disabled_by_admin", "is_live": False,
                        "health": item.get("health", "unconfigured"),
                        "connection_state": "disabled_by_admin",
                        "message": "عُطّل الطلب المباشر إداريًا."})
        items.append(row)
    return {"count": len(items), "sources": items}


@router.get("/providers/{provider_id}/snapshot")
def provider_snapshot_live(provider_id: str, db: SessionDep) -> dict[str, object]:
    """Fetch one allow-listed public provider on explicit user request only."""
    adapter = ADAPTERS.get(provider_id)
    if adapter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Provider is not configured for direct access")
    source_setting = db.get(SourceSetting, provider_id)
    if source_setting is not None and not source_setting.is_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider is disabled by an administrator")
    request_lock = _PROVIDER_REQUEST_LOCKS[provider_id]
    if not request_lock.acquire(blocking=False):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="A request for this provider is already running")
    try:
        result = adapter()
        status_row = db.get(ProviderStatus, provider_id)
        if status_row is None:
            status_row = ProviderStatus(provider_id=provider_id, state=str(result.get("state") or "error"))
            db.add(status_row)
        checked_at = utc_now()
        status_row.state = str(result.get("state") or "error")
        status_row.is_live = bool(result.get("is_live", result.get("state") in {"online", "connected_empty"}))
        status_row.record_count = int(result.get("count") or 0)
        status_row.message = str(result.get("detail") or (
            "Provider response received." if status_row.is_live else "Provider request did not return usable data."
        ))[:1000]
        status_row.last_checked_at = checked_at
        result["last_checked_at"] = checked_at.isoformat()
        # A valid empty response is a successful provider check, but does not
        # mean that the source currently has usable live records.
        if result.get("state") in {"online", "connected_empty"}:
            raw_fetched = result.get("fetched_at")
            try:
                status_row.last_success_at = datetime.fromisoformat(str(raw_fetched).replace("Z", "+00:00")) if raw_fetched else checked_at
            except ValueError:
                status_row.last_success_at = checked_at
        else:
            status_row.last_failure_at = checked_at
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail="Provider status could not be stored in the preview database")
        record_provider_result(result)
        return result
    finally:
        request_lock.release()


def _event_source_name(row: Event) -> str | None:
    parsed = urlparse(row.source_url or "")
    return parsed.hostname if parsed.scheme in {"http", "https"} else None


@router.get("/events")
def public_events(db: SessionDep) -> dict[str, object]:
    rows = db.scalars(select(Event).where(Event.status == "published").order_by(Event.created_at.desc()).limit(200)).all()
    return {"count": len(rows), "events": [
        {"id": row.id, "title": row.title, "summary": row.summary, "source_name": _event_source_name(row), "latitude": row.latitude,
         "longitude": row.longitude, "source_url": row.source_url, "created_at": row.created_at.isoformat()}
        for row in rows
    ]}


@router.get("/regions")
def public_regions(db: SessionDep) -> dict[str, object]:
    """Summarize published geolocated events inside named map viewports."""
    rows = []
    for region in REGION_VIEWPORTS:
        west, south, east, north = (float(region[key]) for key in ("west", "south", "east", "north"))
        scope = (
            Event.status == "published",
            Event.latitude.is_not(None), Event.longitude.is_not(None),
            Event.latitude.between(south, north), Event.longitude.between(west, east),
        )
        count = db.scalar(select(func.count(Event.id)).where(*scope)) or 0
        latest = db.scalar(select(func.max(Event.created_at)).where(*scope))
        rows.append({
            **region,
            "published_event_count": int(count),
            "latest_event_at": latest.isoformat() if latest else None,
            "scope_type": "map_viewport",
        })
    return {
        "count": len(rows),
        "regions": rows,
        "note": "النطاقات نوافذ مشاهدة متداخلة وليست حدودًا سياسية أو إدارية. الأعداد من الأحداث المنشورة ذات الإحداثيات في قاعدة هذه المنصة فقط.",
    }


@router.get("/analytics")
def public_analytics(db: SessionDep) -> dict[str, object]:
    """Return counts from public records and current-process provider checks."""
    published_events = db.scalar(select(func.count(Event.id)).where(Event.status == "published")) or 0
    geolocated_events = db.scalar(select(func.count(Event.id)).where(
        Event.status == "published", Event.latitude.is_not(None), Event.longitude.is_not(None),
        Event.latitude.between(-90, 90), Event.longitude.between(-180, 180),
    )) or 0
    published_news = db.scalar(select(func.count(NewsItem.id)).where(NewsItem.status == "published")) or 0
    provider_rows = provider_snapshot()
    requested = sum(1 for row in provider_rows if row.get("last_checked_at"))
    live_with_records = sum(1 for row in provider_rows if row.get("is_live") and (row.get("valid_count") or row.get("record_count") or 0) > 0)
    return {
        "generated_at": utc_now().isoformat(),
        "published_events": int(published_events),
        "geolocated_published_events": int(geolocated_events),
        "published_news": int(published_news),
        "providers": {"known": len(provider_rows), "adapters_available": sum(bool(row.get("adapter_available")) for row in provider_rows),
                      "checked_in_process": requested, "fresh_with_records": live_with_records},
        "note": "المؤشرات تعد سجلات منشورة وحالات فحص مسجلة في العملية الحالية؛ لا تستنتج كثافة أو مخاطر من غياب البيانات.",
    }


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
    if status_filter not in {"review", "published", "draft", "rejected"}:
        raise HTTPException(status_code=400, detail="Unsupported news status")
    rows = db.scalars(select(NewsItem).where(NewsItem.status == status_filter)
                      .order_by(NewsItem.received_at.desc()).limit(300)).all()
    return {"count": len(rows), "news": [_admin_news_row(row) for row in rows]}


@router.post("/admin/news", status_code=201)
def create_news_draft(body: NewsCreateBody, db: SessionDep,
                      user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    parsed = urlparse(body.source_url)
    if parsed.scheme != "https" or not parsed.netloc or not body.title.strip() or not body.source_name.strip():
        raise HTTPException(status_code=422, detail="A title, source name, and HTTPS source URL are required")
    if db.scalar(select(NewsItem.id).where(NewsItem.source_url == body.source_url)) is not None:
        raise HTTPException(status_code=409, detail="A news item already uses this source URL")
    row = NewsItem(title=body.title.strip(), source_name=body.source_name.strip(), source_url=body.source_url,
                   summary=body.summary.strip(), category=body.category.strip(), status="review")
    db.add(row)
    try:
        db.flush()
        db.add(AuditEntry(actor_id=user.id, action="news_draft_created", target_type="news", target_id=str(row.id)))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A news item already uses this source URL") from exc
    except Exception:
        db.rollback()
        raise
    return {"news": _admin_news_row(row)}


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


@router.post("/admin/news/import/rss")
def import_rss(db: SessionDep, user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    result = ADAPTERS["rss"](use_cache=False)
    if result["state"] not in {"online", "connected_empty"}:
        raise HTTPException(status_code=502, detail=f"RSS import unavailable: {result['state']}")
    added = 0
    skipped = 0
    for item in result["records"]:
        title, url = item.get("title"), item.get("url")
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
                published_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                if published_at.tzinfo is None:
                    published_at = published_at.replace(tzinfo=timezone.utc)
            except ValueError:
                published_at = None
        db.add(NewsItem(title=title[:700], source_name=str(item.get("domain") or "RSS")[:240],
                        source_url=url, summary=str(item.get("summary") or "")[:12000],
                        category="unclassified", status="review", published_at=published_at))
        added += 1
    db.add(AuditEntry(actor_id=user.id, action="news_import_review", target_type="news",
                      detail=f"provider=rss added={added} skipped={skipped}"))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"provider": "rss", "state": result["state"], "added_to_review": added, "skipped": skipped}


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


@router.post("/admin/news/{news_id}/reject")
def reject_news(news_id: int, db: SessionDep,
                user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(NewsItem, news_id)
    if row is None:
        raise HTTPException(status_code=404, detail="News item not found")
    if row.status != "review":
        raise HTTPException(status_code=409, detail="Only review items may be rejected")
    row.status, row.reviewed_by = "rejected", user.id
    db.add(AuditEntry(actor_id=user.id, action="news_rejected", target_type="news", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"news": _admin_news_row(row)}


@router.delete("/admin/news/{news_id}")
def delete_news(news_id: int, db: SessionDep,
                user: Annotated[User, Depends(content_reviewer)]) -> dict[str, bool]:
    row = db.get(NewsItem, news_id)
    if row is None:
        raise HTTPException(status_code=404, detail="News item not found")
    if row.status == "published" and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only an administrator may delete published news")
    db.add(AuditEntry(actor_id=user.id, action="news_deleted", target_type="news", target_id=str(row.id),
                      detail=f"previous_status={row.status}"))
    db.delete(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted": True}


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


@router.patch("/admin/events/{event_id}")
def update_event_draft(event_id: int, body: EventDraftBody, db: SessionDep,
                       user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(Event, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft events may be edited")
    parsed = urlparse(body.source_url)
    if parsed.scheme != "https" or not parsed.netloc or not body.title.strip():
        raise HTTPException(status_code=422, detail="A title and HTTPS source URL are required")
    if (body.latitude is None) != (body.longitude is None):
        raise HTTPException(status_code=422, detail="Provide both coordinates or neither")
    row.title, row.summary, row.latitude, row.longitude, row.source_url = (
        body.title.strip(), body.summary.strip(), body.latitude, body.longitude, body.source_url
    )
    db.add(AuditEntry(actor_id=user.id, action="event_draft_updated", target_type="event", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"event": {"id": row.id, "title": row.title, "status": row.status}}


@router.get("/admin/events")
def admin_events(db: SessionDep, user: Annotated[User, Depends(content_reviewer)],
                 status_filter: str = "draft") -> dict[str, object]:
    if status_filter not in {"draft", "published", "rejected"}:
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


@router.post("/admin/events/{event_id}/reject")
def reject_event(event_id: int, db: SessionDep,
                 user: Annotated[User, Depends(content_reviewer)]) -> dict[str, object]:
    row = db.get(Event, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft events may be rejected")
    row.status, row.reviewed_by = "rejected", user.id
    db.add(AuditEntry(actor_id=user.id, action="event_rejected", target_type="event", target_id=str(row.id)))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"event": {"id": row.id, "title": row.title, "status": row.status}}


@router.delete("/admin/events/{event_id}")
def delete_event(event_id: int, db: SessionDep,
                 user: Annotated[User, Depends(content_reviewer)]) -> dict[str, bool]:
    row = db.get(Event, event_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if row.status == "published" and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only an administrator may delete published events")
    db.add(AuditEntry(actor_id=user.id, action="event_deleted", target_type="event", target_id=str(row.id),
                      detail=f"previous_status={row.status}"))
    db.delete(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted": True}


@router.get("/admin/sources")
def admin_sources(db: SessionDep, user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    result = sources(db)
    return result


@router.patch("/admin/sources/{provider_id}")
def update_source_setting(provider_id: str, body: EnabledBody, db: SessionDep,
                          user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    if provider_id not in ADAPTERS:
        raise HTTPException(status_code=409, detail="This source has no supported direct adapter")
    row = db.get(SourceSetting, provider_id)
    if row is None:
        row = SourceSetting(provider_id=provider_id, is_enabled=body.enabled, updated_by=user.id)
        db.add(row)
    else:
        row.is_enabled, row.updated_by = body.enabled, user.id
    db.add(AuditEntry(actor_id=user.id, action="source_access_updated", target_type="source",
                      target_id=provider_id, detail=f"enabled={body.enabled}"))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"provider_id": row.provider_id, "enabled": row.is_enabled}


@router.get("/admin/layers")
def admin_layers(db: SessionDep, user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    result = layers(db)
    return result


@router.patch("/admin/layers/{layer_key}")
def update_layer_setting(layer_key: str, body: EnabledBody, db: SessionDep,
                         user: Annotated[User, Depends(administrator)]) -> dict[str, object]:
    if layer_key not in LAYER_PROVIDER_BINDINGS and body.enabled:
        raise HTTPException(status_code=409, detail="This layer has no verified provider binding")
    if layer_key not in {item["key"] for item in json.loads((Path(__file__).resolve().parents[2] / "config" / "layers.json").read_text(encoding="utf-8"))["layers"]}:
        raise HTTPException(status_code=404, detail="Layer not found")
    row = db.get(LayerSetting, layer_key)
    if row is None:
        row = LayerSetting(layer_key=layer_key, is_enabled=body.enabled, updated_by=user.id)
        db.add(row)
    else:
        row.is_enabled, row.updated_by = body.enabled, user.id
    db.add(AuditEntry(actor_id=user.id, action="layer_access_updated", target_type="layer",
                      target_id=layer_key, detail=f"enabled={body.enabled}"))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"layer_key": row.layer_key, "enabled": row.is_enabled,
            "provider_id": LAYER_PROVIDER_BINDINGS.get(layer_key)}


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
                        "source_name": _event_source_name(row), "source_url": row.source_url, "_moment": row.created_at,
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
