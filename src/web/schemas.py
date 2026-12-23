"""Pydantic request/response schemas for the CV Lab FastAPI backend."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TrackCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: str | None = None
    race_type: str | None = None
    wristband: str | None = None
    distance_km: float | None = Field(default=None, ge=0.0)
    layout_image_path: str | None = None
    is_unlocked: bool = True
    completed: bool = False
    won: bool = False
    aliases: list[str] = Field(default_factory=list)


class TrackUpdateRequest(BaseModel):
    name: str | None = None
    race_type: str | None = None
    wristband: str | None = None
    distance_km: float | None = Field(default=None, ge=0.0)
    layout_image_path: str | None = None
    is_unlocked: bool | None = None
    completed: bool | None = None
    won: bool | None = None


class LinkTrackRequest(BaseModel):
    slug: str = Field(..., min_length=1)
    learn_alias: bool = True


class SimulationRunRequest(BaseModel):
    ocr_provider: str = Field(default="rapidocr")
    use_extraction_graph: bool = Field(default=True)
    detection_threshold: float = Field(default=0.55, ge=0.1, le=0.99)


class MonitorStartRequest(BaseModel):
    window_title: str = Field(default="Xbox", min_length=1, max_length=120)
    ocr_provider: str = Field(default="rapidocr")
    detection_threshold: float = Field(default=0.55, ge=0.1, le=0.99)
    use_extraction_graph: bool = Field(default=True)
