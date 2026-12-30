from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.api import v1
from app.main import readyz
from app.models import Base


class DatabaseProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_empty_database_is_reported_incomplete_without_ddl(self) -> None:
        with patch.object(v1, "database_engine", self.engine), patch("app.main.engine", self.engine):
            with self.assertRaises(HTTPException) as health_error:
                v1.health()
            self.assertEqual(health_error.exception.status_code, 503)
            self.assertEqual(health_error.exception.detail["database"], "connected")
            self.assertEqual(health_error.exception.detail["schema"], "incomplete")
            with self.assertRaises(HTTPException) as ready_error:
                readyz()
            self.assertEqual(ready_error.exception.status_code, 503)
        self.assertEqual(inspect(self.engine).get_table_names(), [])

    def test_initialized_database_reports_connection_and_schema_ready(self) -> None:
        Base.metadata.create_all(self.engine)
        with patch.object(v1, "database_engine", self.engine), patch("app.main.engine", self.engine):
            health = v1.health()
            ready = readyz()
        self.assertEqual(health["database"], "connected")
        self.assertEqual(health["database_engine"], "sqlite")
        self.assertEqual(health["schema"], "ready")
        self.assertEqual(ready["database"], "connected")
        self.assertEqual(ready["schema"], "ready")

    def test_unavailable_database_is_reported_without_exposing_driver_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing_parent = Path(directory) / "missing-parent" / "blocked.sqlite3"
            engine = create_engine(f"sqlite:///{missing_parent.as_posix()}")
            try:
                from app.database import probe_database

                result = probe_database(engine)
                self.assertEqual(result, {"database": "unavailable", "schema": "unknown"})
                self.assertFalse(missing_parent.exists())
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
