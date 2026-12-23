"""طبقة قاعدة البيانات — SQLAlchemy (SQLite / PostgreSQL)"""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets
from typing import Optional

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text,
    UniqueConstraint, create_engine, event, func,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, future=True)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragma(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def aware(value: Optional[dt.datetime]) -> Optional[dt.datetime]:
    """SQLite يعيد تواريخ بلا منطقة زمنية — نوحّدها إلى UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="viewer")  # admin | editor | analyst | viewer
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    last_login = Column(DateTime(timezone=True), nullable=True)


class SessionToken(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(256), nullable=True)


class NewsItem(Base):
    __tablename__ = "news"
    id = Column(Integer, primary_key=True)
    title = Column(String(512), nullable=False)
    summary = Column(Text, default="")
    url = Column(String(1024), nullable=False)
    url_hash = Column(String(64), unique=True, nullable=False, index=True)
    title_hash = Column(String(64), index=True)
    source = Column(String(128), default="")
    source_url = Column(String(512), default="")
    published_at = Column(DateTime(timezone=True), nullable=True)
    received_at = Column(DateTime(timezone=True), default=utcnow)
    category = Column(String(64), default="عام")
    region = Column(String(64), default="عالمي")
    status = Column(String(32), default="raw")  # raw | reviewed | approved | rejected
    verification = Column(String(32), default="unverified")  # unverified | single_source | corroborated | disputed
    reviewed_by = Column(String(64), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, default="")
    lat = Column(Float, nullable=True)
    lon = Column(Float, nullable=True)
    geo_evidence = Column(String(256), default="")  # سبب وجود الإحداثيات (دليل)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True)


class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    title = Column(String(512), nullable=False)
    summary = Column(Text, default="")
    category = Column(String(64), default="عام")
    severity = Column(String(32), default="info")  # info | notable | high | critical
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    country = Column(String(128), default="")
    region = Column(String(64), default="عالمي")
    source = Column(String(128), default="")
    source_url = Column(String(512), default="")
    url = Column(String(1024), default="")
    url_hash = Column(String(64), unique=True, nullable=True, index=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    received_at = Column(DateTime(timezone=True), default=utcnow)
    status = Column(String(32), default="raw")  # raw | approved | rejected
    verification = Column(String(32), default="unverified")
    is_custom = Column(Boolean, default=False)
    created_by = Column(String(64), nullable=True)
    notes = Column(Text, default="")


class Source(Base):
    __tablename__ = "sources"
    id = Column(Integer, primary_key=True)
    key = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    url = Column(String(512), default="")
    data_type = Column(String(64), default="")
    category = Column(String(64), default="")
    enabled = Column(Boolean, default=True)
    requires_key = Column(Boolean, default=False)
    key_env = Column(String(64), default="")
    rate_limit_note = Column(String(256), default="")
    refresh_seconds = Column(Integer, default=300)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String(32), default="unknown")
    last_error = Column(Text, default="")
    last_count = Column(Integer, default=0)
    last_geo_count = Column(Integer, default=0)
    total_records = Column(Integer, default=0)
    total_errors = Column(Integer, default=0)
    blocked = Column(Boolean, default=False)
    block_reason = Column(String(256), default="")


class SourceBlock(Base):
    __tablename__ = "source_blocks"
    id = Column(Integer, primary_key=True)
    source_name = Column(String(128), nullable=False, index=True)
    reason = Column(String(256), default="")
    created_by = Column(String(64), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class LayerState(Base):
    __tablename__ = "layer_states"
    id = Column(Integer, primary_key=True)
    layer_id = Column(String(64), unique=True, nullable=False, index=True)
    enabled = Column(Boolean, default=True)
    sort_order = Column(Integer, default=0)
    updated_at = Column(DateTime(timezone=True), default=utcnow)


class TickerItem(Base):
    __tablename__ = "ticker"
    id = Column(Integer, primary_key=True)
    text = Column(String(512), nullable=False)
    channel = Column(String(32), default="breaking")  # breaking | markets | yemen
    url = Column(String(1024), default="")
    active = Column(Boolean, default=True)
    created_by = Column(String(64), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id = Column(Integer, primary_key=True)
    title = Column(String(256), nullable=False)
    body = Column(Text, default="")
    region = Column(String(64), default="")
    topic = Column(String(64), default="")
    severity = Column(String(32), default="info")
    acknowledged = Column(Boolean, default=False)
    acknowledged_by = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit"
    id = Column(Integer, primary_key=True)
    actor = Column(String(64), default="system")
    action = Column(String(64), nullable=False)
    entity = Column(String(64), default="")
    entity_id = Column(String(64), default="")
    detail = Column(Text, default="")
    ip = Column(String(64), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class IngestRun(Base):
    __tablename__ = "ingest_runs"
    id = Column(Integer, primary_key=True)
    source_key = Column(String(64), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), default=utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(32), default="running")
    fetched = Column(Integer, default=0)
    inserted = Column(Integer, default=0)
    duplicates = Column(Integer, default=0)
    geo = Column(Integer, default=0)
    error = Column(Text, default="")


class CoordinateReview(Base):
    __tablename__ = "coord_reviews"
    id = Column(Integer, primary_key=True)
    entity_type = Column(String(32), default="event")
    entity_id = Column(Integer, nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    status = Column(String(32), default="pending")  # pending | approved | rejected
    note = Column(String(256), default="")
    reviewed_by = Column(String(64), default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


# ---------- أدوات مساعدة ----------

def hash_url(url: str) -> str:
    return hashlib.sha256((url or "").strip().lower().encode("utf-8")).hexdigest()


def hash_title(title: str) -> str:
    norm = " ".join((title or "").strip().lower().split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt, digest = stored.split("$", 2)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    return secrets.compare_digest(hash_password(password, salt), stored)


def init_db() -> None:
    Base.metadata.create_all(engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
