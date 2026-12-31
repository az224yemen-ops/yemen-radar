from __future__ import annotations

import pytest

from app.config import Settings


def test_production_requires_strong_secret_and_persistent_database(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./instance/test.db")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        Settings.from_env()
    monkeypatch.setenv("DATABASE_URL", "postgresql://isolated@example.invalid/test")
    monkeypatch.setenv("DB_SCHEMA", "yosin_ar_app")
    assert Settings.from_env().database_url.startswith("postgresql://")


def test_production_rejects_short_session_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "too-short")
    monkeypatch.setenv("DATABASE_URL", "postgresql://isolated@example.invalid/test")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings.from_env()


def test_production_rejects_documented_secret_placeholder(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "replace-with-a-long-random-secret-before-any-shared-deployment")
    monkeypatch.setenv("DATABASE_URL", "postgresql://isolated@example.invalid/test")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings.from_env()
