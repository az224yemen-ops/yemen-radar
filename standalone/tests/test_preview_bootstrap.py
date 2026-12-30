from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text

from scripts.init_preview_schema import initialize_preview, validate_preview_target
from app.models import User
from app.security import verify_password


def test_preview_target_is_strictly_scoped():
    password = "x" * 44
    validate_preview_target(
        "preview", "sqlite:////tmp/yosin-ar-preview.sqlite3", "yosin-preview-admin", password
    )
    with pytest.raises(RuntimeError, match="ENVIRONMENT=preview"):
        validate_preview_target(
            "production", "sqlite:////tmp/yosin-ar-preview.sqlite3", "yosin-preview-admin", password
        )
    with pytest.raises(RuntimeError, match="dedicated ephemeral SQLite"):
        validate_preview_target(
            "preview", "sqlite:////tmp/other.sqlite3", "yosin-preview-admin", password
        )


def test_preview_bootstrap_is_idempotent_and_does_not_print_secret(tmp_path, capsys):
    engine = create_engine(f"sqlite:///{tmp_path / 'preview.db'}")
    password = "generated-preview-secret-" + "x" * 24
    try:
        assert initialize_preview(engine, "yosin-preview-admin", password) is True
        assert initialize_preview(engine, "yosin-preview-admin", password) is False
        from sqlalchemy.orm import Session

        with Session(engine) as session:
            user = session.query(User).filter_by(username="yosin-preview-admin").one()
            assert user.role == "admin"
            assert user.is_active is True
            assert verify_password(password, user.password_hash)
        assert password not in capsys.readouterr().out
    finally:
        engine.dispose()


def test_preview_bootstrap_refuses_unexpected_existing_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'unexpected.db'}")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)"))
        with pytest.raises(RuntimeError, match="unexpected tables"):
            initialize_preview(engine, "yosin-preview-admin", "x" * 44)
    finally:
        engine.dispose()
