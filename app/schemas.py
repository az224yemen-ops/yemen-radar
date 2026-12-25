"""Validated API DTOs for YOSIN Ar.

These schemas are intentionally independent of SQLAlchemy models. They define
request/response contracts without changing the existing database schema.
"""
from datetime import datetime
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, validator


EditorialState = Literal[
    "ingested",
    "triaged",
    "verified",
    "in_review",
    "approved",
    "published",
    "rejected",
]
SourceHealthState = Literal["green", "yellow", "red"]
LayerKind = Literal["base", "live", "hybrid", "reference"]


class StrictApiModel(BaseModel):
    """Reject unknown request fields to catch client/server contract drift."""

    class Config:
        extra = "forbid"
        anystr_strip_whitespace = True


class EditorialTransitionRequest(StrictApiModel):
    to_status: EditorialState
    reason: str = Field(min_length=8, max_length=1000)
    expected_updated_at: datetime


class EditorialTransitionResponse(StrictApiModel):
    event_id: int = Field(gt=0)
    previous_status: str
    current_status: EditorialState
    updated_at: datetime
    audit_id: int = Field(gt=0)


class SourceHealthResponse(StrictApiModel):
    source_code: str = Field(min_length=1, max_length=80)
    status: SourceHealthState
    checked_at: datetime
    last_success_at: Optional[datetime] = None
    latency_ms: Optional[int] = Field(default=None, ge=0)
    records_seen: int = Field(default=0, ge=0)
    error_code: Optional[str] = Field(default=None, max_length=80)
    error_summary: Optional[str] = Field(default=None, max_length=500)


class MapLayerContract(StrictApiModel):
    id: str = Field(min_length=1, max_length=80)
    ar: str = Field(min_length=1, max_length=160)
    en: str = Field(min_length=1, max_length=160)
    icon: str = Field(min_length=1, max_length=16)
    color: str = Field(min_length=7, max_length=7)
    kind: LayerKind
    live: Optional[str] = Field(default=None, max_length=80)
    source: str = Field(min_length=1, max_length=240)
    url: str = Field(min_length=1, max_length=500)

    @validator("color")
    def validate_color(cls, value: str) -> str:
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError("color must be a six-digit hex color")
        return value


class GeoCoordinate(StrictApiModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class ApiErrorDetail(StrictApiModel):
    code: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=500)
    request_id: Optional[str] = Field(default=None, max_length=100)


class ApiErrorEnvelope(StrictApiModel):
    error: ApiErrorDetail


class CursorPage(StrictApiModel):
    limit: int = Field(default=50, ge=1, le=100)
    next_cursor: Optional[str] = Field(default=None, max_length=500)
