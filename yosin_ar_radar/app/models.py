"""Preview-only data contracts. This module intentionally does not map production tables."""
from pydantic import BaseModel, ConfigDict, Field

class PreviewLayerPreference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    layer_key: str = Field(min_length=1, max_length=100)
    enabled: bool = False

class ProviderStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    status: str = "unconfigured"
    live: bool = False
    last_checked: str | None = None
    detail: str | None = None
