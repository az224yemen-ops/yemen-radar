from __future__ import annotations

import os
import re
from dataclasses import dataclass


def _normalize_database_url(value: str) -> str:
    """Normalize Render's legacy postgres:// URL for SQLAlchemy's PostgreSQL dialect."""
    value = value.strip()
    if value.startswith("postgres://"):
        return "postgresql://" + value[len("postgres://"):]
    return value


def _database_schema(database_url: str) -> str | None:
    if database_url.startswith("sqlite:"):
        return None
    raw = os.getenv("DB_SCHEMA")
    if raw is None:
        return "public" if database_url.startswith("postgresql") else None
    value = raw.strip()
    if not value:
        raise RuntimeError("DB_SCHEMA cannot be empty when explicitly configured")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", value):
        raise RuntimeError("DB_SCHEMA must be a simple PostgreSQL schema identifier")
    return value


@dataclass(frozen=True)
class Settings:
    environment: str
    database_url: str
    database_schema: str | None
    secret_key: str
    session_https_only: bool
    port: int

    @classmethod
    def from_env(cls) -> "Settings":
        environment = os.getenv("ENVIRONMENT", "development").strip().lower()
        secret_key = os.getenv("SECRET_KEY", "local-only-yosin-ar-secret-change-before-sharing")
        database_url = _normalize_database_url(
            os.getenv("DATABASE_URL", "sqlite:///./instance/yosin_local.sqlite3")
        )
        database_schema = _database_schema(database_url)
        placeholder = secret_key.lower().startswith(("replace-", "change-", "example-", "local-only-"))
        if environment == "production" and (placeholder or len(secret_key) < 32):
            raise RuntimeError("A unique SECRET_KEY of at least 32 characters is required for production")
        if environment == "production" and (not database_url or database_url.startswith("sqlite:")):
            raise RuntimeError("Production requires a dedicated persistent PostgreSQL DATABASE_URL")
        if environment == "production" and database_url.startswith("postgresql") and database_schema in {None, "public"}:
            raise RuntimeError("Production requires an explicitly configured isolated DB_SCHEMA; public is protected")
        return cls(
            environment=environment,
            database_url=database_url,
            database_schema=database_schema,
            secret_key=secret_key,
            session_https_only=os.getenv("SESSION_HTTPS_ONLY", "false").strip().lower() in {"1", "true", "yes"},
            port=int(os.getenv("PORT", "10000")),
        )


settings = Settings.from_env()
