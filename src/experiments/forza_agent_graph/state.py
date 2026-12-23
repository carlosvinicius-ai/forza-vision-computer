"""State and trace dataclasses for the Forza self-correcting extraction graph (Idea 08)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.experiments.forza_telemetry.track_matcher import TrackMatchResult


@dataclass
class ROIBoxes:
    """Bounding boxes in full-frame pixel coordinates (x, y, w, h)."""

    anchor: tuple[int, int, int, int]
    track_roi: tuple[int, int, int, int]
    table_roi: tuple[int, int, int, int]
    player_row_roi: tuple[int, int, int, int] | None
    frame_width: int
    frame_height: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor": list(self.anchor),
            "track_roi": list(self.track_roi),
            "table_roi": list(self.table_roi),
            "player_row_roi": list(self.player_row_roi) if self.player_row_roi is not None else None,
            "frame_width": self.frame_width,
            "frame_height": self.frame_height,
        }


@dataclass
class GraphNodeTrace:
    """Execution telemetry for a single node in the extraction state graph."""

    node: str
    status: str  # "ok", "skipped", "retry", "fallback", "error"
    duration_ms: float
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": self.node,
            "status": self.status,
            "duration_ms": round(self.duration_ms, 2),
            "details": self.details,
        }


@dataclass
class ExtractionGraphResult:
    """Final structured output of ForzaExtractionGraph."""

    detected: bool
    match_score: float
    telemetry_data: dict[str, str]
    track_match: TrackMatchResult
    is_valid: bool
    validation_errors: list[str]
    attempts: int
    used_fallback: bool
    total_duration_ms: float
    rois: ROIBoxes | None
    trace: list[GraphNodeTrace]
    track_texts: list[str] = field(default_factory=list)
    table_texts: list[str] = field(default_factory=list)
    track_crop: Any = None
    table_crop: Any = None
    track_bin: Any = None
    table_bin: Any = None

    def to_api_dict(self) -> dict[str, Any]:
        return {
            "detected": self.detected,
            "match_score": round(self.match_score, 4),
            "is_valid": self.is_valid,
            "validation_errors": self.validation_errors,
            "attempts": self.attempts,
            "used_fallback": self.used_fallback,
            "total_duration_ms": round(self.total_duration_ms, 2),
            "telemetry": self.telemetry_data,
            "track_match": {
                "matched": self.track_match.matched,
                "track_id": self.track_match.track_id,
                "canonical_name": self.track_match.canonical_name,
                "slug": self.track_match.slug,
                "confidence": self.track_match.confidence,
                "match_type": self.track_match.match_type,
            },
            "rois": self.rois.to_dict() if self.rois is not None else None,
            "trace": [step.to_dict() for step in self.trace],
            "raw_ocr": {
                "track_texts": self.track_texts,
                "table_texts": self.table_texts,
            },
        }
