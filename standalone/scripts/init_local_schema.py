from __future__ import annotations

from pathlib import Path
import sys

from sqlalchemy import create_engine

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.config import settings
from app.models import Base


INSTANCE_DIR = (PROJECT_ROOT / "instance").resolve()


def main() -> None:
    if settings.environment == "production":
        raise SystemExit("Refusing local schema initialization in production mode")
    engine = create_engine(settings.database_url, connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {})
    if not settings.database_url.startswith("sqlite:"):
        raise SystemExit("This initializer is restricted to this project's local SQLite database")
    database = engine.url.database
    if not database or database == ":memory:":
        raise SystemExit("Set DATABASE_URL to a new SQLite file under standalone/instance")
    target = Path(database).resolve()
    if not target.is_relative_to(INSTANCE_DIR):
        raise SystemExit("Refusing to initialize a database outside standalone/instance")
    if target.exists():
        raise SystemExit("Refusing to overwrite an existing database file")
    target.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    engine.dispose()
    print(f"Initialized new local SQLite schema at {target}")


if __name__ == "__main__":
    main()
