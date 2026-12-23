"""خدمة الاستيراد — تشغيل المصادر، منع التكرار، تسجيل الحالة والتدقيق"""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import sources as src
from .db import (
    AuditLog, Event, IngestRun, NewsItem, Source, aware, hash_title, hash_url, utcnow,
)

log = logging.getLogger("yosin.ingest")

# قفل بسيط لمنع تشغيل نفس المصدر مرتين بالتوازي
_locks: Dict[str, asyncio.Lock] = {}


def _lock(key: str) -> asyncio.Lock:
    if key not in _locks:
        _locks[key] = asyncio.Lock()
    return _locks[key]


def ensure_source_rows(db: Session) -> None:
    """إنشاء/تحديث صفوف المصادر من السجل الثابت."""
    existing = {s.key: s for s in db.scalars(select(Source)).all()}
    changed = False
    for meta in src.SOURCE_REGISTRY:
        row = existing.get(meta["key"])
        if not row:
            row = Source(key=meta["key"], name=meta["name"])
            db.add(row)
            changed = True
        row.name = meta["name"]
        row.url = meta.get("url", "")
        row.data_type = meta.get("data_type", "")
        row.category = meta.get("category", "")
        row.requires_key = bool(meta.get("requires_key"))
        row.key_env = meta.get("key_env", "")
        row.rate_limit_note = meta.get("rate_limit_note", "")
        row.refresh_seconds = int(meta.get("refresh_seconds", 300))
    if changed:
        db.commit()


def _status_for(row: Source, count: int, geo: int, error: Optional[str]) -> str:
    if error:
        if "429" in error:
            return "rate_limited"
        return "error"
    if row.requires_key and not src.key_available(row.key):
        return "requires_key"
    if count == 0:
        return "connected_no_data"
    if geo == 0:
        return "limited"
    return "online"


async def ingest_source(db: Session, key: str, force: bool = False) -> Dict[str, Any]:
    """جلب مصدر واحد وتخزين نتائجه. لا يُسقط الاستثناء المنصة."""
    meta = src.REGISTRY_BY_KEY.get(key)
    if not meta:
        return {"key": key, "status": "unknown", "error": "مصدر غير معروف"}

    row = db.scalar(select(Source).where(Source.key == key))
    if not row:
        ensure_source_rows(db)
        row = db.scalar(select(Source).where(Source.key == key))
    if row is None:
        return {"key": key, "status": "unknown", "error": "تعذر إنشاء صف المصدر"}

    if row.blocked:
        return {"key": key, "status": "blocked", "error": row.block_reason or "محظور"}

    if row.requires_key and not src.key_available(key):
        row.last_attempt_at = utcnow()
        row.last_status = "requires_key"
        row.last_error = f"يتطلب المفتاح {row.key_env}"
        db.commit()
        return {"key": key, "status": "requires_key", "error": row.last_error}

    if not force and row.last_success_at:
        age = (utcnow() - aware(row.last_success_at)).total_seconds()
        if age < row.refresh_seconds:
            return {"key": key, "status": "cached", "age_seconds": int(age)}

    async with _lock(key):
        run = IngestRun(source_key=key, status="running")
        db.add(run)
        db.commit()
        row.last_attempt_at = utcnow()
        error: Optional[str] = None
        records: List[Dict[str, Any]] = []
        try:
            records = await src.run_fetcher(key)
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"[:500]
            log.warning("فشل جلب %s: %s", key, error)

        inserted = duplicates = geo = 0
        try:
            if key in ("usgs", "eonet"):
                inserted, duplicates, geo = _store_events(db, records)
            elif key in ("cisa_kev", "open_meteo"):
                inserted, duplicates, geo = _store_events(db, records)
            elif key in ("gdelt", "rss"):
                inserted, duplicates, geo = _store_news(db, records)
            # المصادر الحيّة (طيران/سفن/فضاء) تُخدَم مباشرة عبر API ولا تُخزَّن كأحداث
            elif key in ("adsb", "opensky", "digitraffic", "openwaters", "iss", "celestrak"):
                geo = sum(1 for r in records if r.get("lat") is not None or r.get("latitude") is not None)
        except Exception as exc:  # noqa: BLE001
            error = error or f"خطأ تخزين: {exc}"[:500]
            log.exception("خطأ تخزين %s", key)

        row.last_count = len(records)
        row.last_geo_count = geo
        row.total_records = (row.total_records or 0) + inserted
        if error:
            row.total_errors = (row.total_errors or 0) + 1
            row.last_error = error
        else:
            row.last_error = ""
            row.last_success_at = utcnow()
        row.last_status = _status_for(row, len(records), geo, error)

        run.finished_at = utcnow()
        run.status = "error" if error else "ok"
        run.fetched = len(records)
        run.inserted = inserted
        run.duplicates = duplicates
        run.geo = geo
        run.error = error or ""
        db.add(AuditLog(actor="system", action="ingest", entity="source", entity_id=key,
                        detail=f"status={row.last_status} fetched={len(records)} inserted={inserted} dup={duplicates}"))
        db.commit()
        return {
            "key": key, "status": row.last_status, "fetched": len(records),
            "inserted": inserted, "duplicates": duplicates, "geo": geo, "error": error,
        }


def _store_events(db: Session, records: List[Dict[str, Any]]) -> tuple[int, int, int]:
    inserted = duplicates = geo = 0
    for rec in records:
        lat, lon = rec.get("lat"), rec.get("lon")
        if lat is None or lon is None:
            continue
        url = rec.get("url") or ""
        uh = hash_url(url) if url else None
        if uh and db.scalar(select(Event.id).where(Event.url_hash == uh)):
            duplicates += 1
            continue
        ev = Event(
            title=(rec.get("title") or "")[:500],
            summary=(rec.get("summary") or "")[:2000],
            category=rec.get("category") or "عام",
            severity=rec.get("severity") or "info",
            lat=float(lat), lon=float(lon),
            region=src.region_of(float(lat), float(lon)),
            source=rec.get("source") or "",
            source_url=rec.get("source_url") or "",
            url=url[:1000], url_hash=uh,
            published_at=rec.get("published_at"),
            status="raw", verification="single_source",
        )
        db.add(ev)
        inserted += 1
        geo += 1
    db.commit()
    return inserted, duplicates, geo


def _store_news(db: Session, records: List[Dict[str, Any]]) -> tuple[int, int, int]:
    inserted = duplicates = geo = 0
    for rec in records:
        url = (rec.get("url") or "").strip()
        title = (rec.get("title") or "").strip()
        if not url or not title:
            continue
        uh = hash_url(url)
        th = hash_title(title)
        if db.scalar(select(NewsItem.id).where(NewsItem.url_hash == uh)):
            duplicates += 1
            continue
        if db.scalar(select(NewsItem.id).where(NewsItem.title_hash == th)):
            duplicates += 1
            continue
        item = NewsItem(
            title=title[:500], summary=(rec.get("summary") or "")[:2000],
            url=url[:1000], url_hash=uh, title_hash=th,
            source=rec.get("source") or "", source_url=rec.get("source_url") or "",
            published_at=rec.get("published_at"),
            category=rec.get("category") or "أخبار",
            region="عالمي", status="raw", verification="unverified",
        )
        db.add(item)
        inserted += 1
    db.commit()
    return inserted, duplicates, geo


async def ingest_all(db: Session, keys: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """تشغيل عدة مصادر بالتتابع مع عزل الأخطاء."""
    ensure_source_rows(db)
    keys = keys or [k for k in src.FETCHERS.keys()]
    results = []
    for k in keys:
        try:
            results.append(await ingest_source(db, k))
        except Exception as exc:  # noqa: BLE001
            results.append({"key": k, "status": "error", "error": str(exc)[:300]})
    return results
