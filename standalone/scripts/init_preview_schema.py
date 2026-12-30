"""Initialize only the explicitly isolated, ephemeral Render preview database."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models import Base, User  # noqa: E402
from app.security import hash_password  # noqa: E402

EXPECTED_DATABASE_URL = "sqlite:////tmp/yosin-ar-preview.sqlite3"


def validate_preview_target(
    environment: str, database_url: str, username: str, password: str
) -> None:
    if environment.strip().lower() != "preview":
        raise RuntimeError("Preview schema initialization is allowed only in ENVIRONMENT=preview")
    if database_url != EXPECTED_DATABASE_URL:
        raise RuntimeError("Preview schema initialization requires the dedicated ephemeral SQLite path")
    url = make_url(database_url)
    if url.drivername != "sqlite" or url.database != "/tmp/yosin-ar-preview.sqlite3":
        raise RuntimeError("Preview database target did not match the approved SQLite file")
    if not username.strip():
        raise RuntimeError("PREVIEW_ADMIN_USERNAME must be set")
    if len(password) < 32:
        raise RuntimeError("PREVIEW_ADMIN_PASSWORD must be a generated secret of at least 32 characters")


def initialize_preview(engine: Engine, username: str, password: str) -> bool:
    """Create the known schema and first admin; refuse unexpected existing objects."""
    inspector = inspect(engine)
    expected_tables = set(Base.metadata.tables)
    existing_tables = set(inspector.get_table_names())
    allowed_tables = expected_tables | {"sqlite_sequence"}
    if not existing_tables.issubset(allowed_tables):
        raise RuntimeError("Preview SQLite contains unexpected tables; refusing schema initialization")
    if inspector.get_view_names():
        raise RuntimeError("Preview SQLite contains unexpected views; refusing schema initialization")

    Base.metadata.create_all(engine)
    with Session(engine) as session:
        existing = session.scalar(select(User).where(User.username == username))
        if existing is not None:
            if existing.role != "admin" or not existing.is_active:
                raise RuntimeError("Preview administrator identity exists with an unsafe role or status")
            return False
        if session.scalar(select(User.id).limit(1)) is not None:
            raise RuntimeError("Preview database already contains users; refusing to bootstrap another administrator")
        session.add(
            User(username=username, password_hash=hash_password(password), role="admin", is_active=True)
        )
        session.commit()
    return True


def main() -> None:
    environment = os.environ.get("ENVIRONMENT", "")
    database_url = os.environ.get("DATABASE_URL", "")
    username = os.environ.get("PREVIEW_ADMIN_USERNAME", "")
    password = os.environ.get("PREVIEW_ADMIN_PASSWORD", "")
    validate_preview_target(environment, database_url, username, password)

    from sqlalchemy import create_engine

    engine = create_engine(database_url, connect_args={"check_same_thread": False})
    try:
        created = initialize_preview(engine, username, password)
    finally:
        engine.dispose()
    print("Preview schema ready; administrator " + ("created" if created else "already present") + ".")


if __name__ == "__main__":
    main()
