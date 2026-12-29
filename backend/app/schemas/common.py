"""Common geospatial and timestamp primitives for PRALAYA-X contracts."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class GeoPoint(BaseModel):
    """WGS84 geographic coordinate with optional administrative context."""

    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(..., ge=-90.0, le=90.0, description="WGS84 latitude")
    longitude: float = Field(..., ge=-180.0, le=180.0, description="WGS84 longitude")
    accuracy_meters: float | None = Field(default=None, ge=0.0, le=100000.0)
    district: str | None = Field(default=None, max_length=120)
    mandal: str | None = Field(default=None, max_length=120)

    @field_validator("district", "mandal")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        return value.strip() if value else None
