from __future__ import annotations

import os
from dataclasses import dataclass


def _normalize_database_url(value: str) -> str:
    """Normalize Render's legacy postgres:// URL for SQLAlchemy's PostgreSQL dialect."""
    value = value.strip()
    if value.startswith("postgres://"):
        return "postgresql://" + value[len("postgres://"):]
    return value


@dataclass(frozen=True)
class Settings:
    environment: str
    database_url: str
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
        placeholder = secret_key.lower().startswith(("replace-", "change-", "example-", "local-only-"))
        if environment == "production" and (placeholder or len(secret_key) < 32):
            raise RuntimeError("A unique SECRET_KEY of at least 32 characters is required for production")
        if environment == "production" and (not database_url or database_url.startswith("sqlite:")):
            raise RuntimeError("Production requires a dedicated persistent PostgreSQL DATABASE_URL")
        return cls(
            environment=environment,
            database_url=database_url,
            secret_key=secret_key,
            session_https_only=os.getenv("SESSION_HTTPS_ONLY", "false").strip().lower() in {"1", "true", "yes"},
            port=int(os.getenv("PORT", "10000")),
        )


settings = Settings.from_env()
