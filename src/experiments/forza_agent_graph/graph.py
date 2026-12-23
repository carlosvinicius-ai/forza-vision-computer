"""Self-correcting extraction state graph (Idea 08) for Forza telemetry."""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from src.core.contracts import Detector, ImagePreprocessor, OCRProvider
from src.experiments.forza_agent_graph.state import (
    ExtractionGraphResult,
    GraphNodeTrace,
    ROIBoxes,
)
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser
from src.experiments.forza_telemetry.track_matcher import TrackMatchResult, TrackMatcher
from src.models.detectors.player_row_detector import PlayerRowDetector

INVALID_TIMES = {"", "N/A", "--:--.---", None}
DEFAULT_TABLE_HEIGHT_MULTIPLIER = 14.2


class ForzaExtractionGraph:
    """
    Executes a deterministic state graph with a bounded self-correction loop:
      1. detect_and_crop        -> template match + proportional track & table ROIs (1..12)
      2. locate_player_row      -> OpenCV detection of highlighted player bar (dark + neon border)
      3. fast_ocr_extract       -> OCR on track + single highlighted row (~10x smaller area)
         OR fallback_full_table_ocr -> OCR on full 12-row table when row wasn't located
      4. validate_and_match     -> parser + TrackMatcher + completeness checks
      5. retry_full_table_clahe -> bounded retry loop using CLAHE contrast + full table
      6. finalize_result        -> consolidated telemetry, ROIs, and millisecond trace
    """

    def __init__(
        self,
        detector_service: Detector,
        ocr_service: OCRProvider,
        preprocessor: ImagePreprocessor,
        parser: ForzaTelemetryParser,
        player_row_detector: PlayerRowDetector | None = None,
        track_matcher: TrackMatcher | None = None,
        table_height_multiplier: float = DEFAULT_TABLE_HEIGHT_MULTIPLIER,
        max_retries: int = 1,
    ) -> None:
        self.detector_service = detector_service
        self.ocr_service = ocr_service
        self.preprocessor = preprocessor
        self.parser = parser
        self.player_row_detector = player_row_detector or PlayerRowDetector()
        self.track_matcher = track_matcher
        self.table_height_multiplier = table_height_multiplier
        self.max_retries = max_retries

    @staticmethod
    def compute_rois(
        frame: np.ndarray,
        anchor: tuple[int, int, int, int],
        table_height_multiplier: float = DEFAULT_TABLE_HEIGHT_MULTIPLIER,
    ) -> ROIBoxes:
        """Compute proportional track and 12-row leaderboard ROIs relative to header anchor."""
        x, y, w, h = anchor
        h_frame, w_frame = frame.shape[:2]

        x_track = max(0, int(x - w * 0.08))
        y_track = max(0, int(y - h * 2.2))
        w_track = int(w * 0.85)
        h_track = int(h * 2.0)

        x_track = min(x_track, w_frame - 1)
        y_track = min(y_track, h_frame - 1)
        w_track = max(1, min(w_track, w_frame - x_track))
        h_track = max(1, min(h_track, h_frame - y_track))

        x_table = max(0, int(x - w * 0.12))
        y_table = max(0, int(y + h * 0.9))
        w_table = int(w * 1.25)
        h_table = int(h * table_height_multiplier)

        x_table = min(x_table, w_frame - 1)
        y_table = min(y_table, h_frame - 1)
        w_table = max(1, min(w_table, w_frame - x_table))
        h_table = max(1, min(h_table, h_frame - y_table))

        return ROIBoxes(
            anchor=(int(x), int(y), int(w), int(h)),
            track_roi=(x_track, y_track, w_track, h_track),
            table_roi=(x_table, y_table, w_table, h_table),
            player_row_roi=None,
            frame_width=int(w_frame),
            frame_height=int(h_frame),
        )

    def _preprocess_with_mode(self, image_np: np.ndarray, mode: str) -> np.ndarray:
        """Call preprocessor with optional mode when supported by OpenCVImagePreprocessor."""
        try:
            return self.preprocessor.preprocess(image_np, mode=mode)  # type: ignore[call-arg]
        except TypeError:
            return self.preprocessor.preprocess(image_np)

    def _validate(
        self,
        telemetry_data: dict[str, str],
    ) -> tuple[bool, list[str], TrackMatchResult]:
        errors: list[str] = []
        tempo = telemetry_data.get("tempo")
        if tempo in INVALID_TIMES:
            errors.append(f"invalid_time:{tempo}")

        pi_val = telemetry_data.get("pi")
        if not pi_val or str(pi_val).upper() == "N/A":
            errors.append("missing_pi")

        car_class = telemetry_data.get("classe")
        if not car_class or str(car_class).upper() == "N/A":
            errors.append("missing_class")

        car = telemetry_data.get("carro")
        if not car or car == "Desconhecido":
            errors.append("missing_car")

        track_match = TrackMatchResult(matched=False)
        if self.track_matcher is not None:
            track_match = self.track_matcher.match(telemetry_data.get("pista"))
            if not track_match.matched:
                errors.append(f"unmatched_track:{telemetry_data.get('pista')}")

        time_ok = tempo not in INVALID_TIMES
        return time_ok, errors, track_match

    def run(
        self,
        frame: np.ndarray,
        anchor_override: tuple[int, int, int, int] | None = None,
    ) -> ExtractionGraphResult:
        """Execute the full self-correcting extraction graph on a BGR frame."""
        graph_start = time.perf_counter()
        trace: list[GraphNodeTrace] = []

        # Node 1: detect_and_crop
        t0 = time.perf_counter()
        detected, score, max_loc, t_shape = self.detector_service.detect_by_template(frame)
        if max_loc is not None and t_shape is not None:
            active_anchor: tuple[int, int, int, int] | None = (
                int(max_loc[0]),
                int(max_loc[1]),
                int(t_shape[1]),
                int(t_shape[0]),
            )
            detected = True
        elif anchor_override is not None:
            active_anchor = anchor_override
            detected = True
        else:
            active_anchor = None

        if not detected or active_anchor is None:
            trace.append(
                GraphNodeTrace(
                    node="detect_and_crop",
                    status="skipped",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={"match_score": round(float(score), 4)},
                )
            )
            return ExtractionGraphResult(
                detected=False,
                match_score=float(score),
                telemetry_data={},
                track_match=TrackMatchResult(matched=False),
                is_valid=False,
                validation_errors=["template_not_detected"],
                attempts=0,
                used_fallback=False,
                total_duration_ms=(time.perf_counter() - graph_start) * 1000.0,
                rois=None,
                trace=trace,
            )

        rois = self.compute_rois(frame, active_anchor, table_height_multiplier=self.table_height_multiplier)
        xt, yt, wt, ht = rois.track_roi
        xtab, ytab, wtab, htab = rois.table_roi
        track_crop = frame[yt : yt + ht, xt : xt + wt]
        table_crop = frame[ytab : ytab + htab, xtab : xtab + wtab]
        trace.append(
            GraphNodeTrace(
                node="detect_and_crop",
                status="ok",
                duration_ms=(time.perf_counter() - t0) * 1000.0,
                details={
                    "match_score": round(float(score), 4),
                    "table_coverage_pct": round(((ytab + htab) / max(1, frame.shape[0])) * 100.0, 2),
                },
            )
        )

        # Node 2: locate_player_row
        t0 = time.perf_counter()
        rel_row = self.player_row_detector.detect(table_crop)
        player_row_crop: np.ndarray | None = None
        if rel_row is not None:
            rx, ry, rw, rh = rel_row
            rois.player_row_roi = (xtab + rx, ytab + ry, rw, rh)
            player_row_crop = table_crop[ry : ry + rh, rx : rx + rw]
            trace.append(
                GraphNodeTrace(
                    node="locate_player_row",
                    status="ok",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={"bbox_in_frame": list(rois.player_row_roi)},
                )
            )
        else:
            trace.append(
                GraphNodeTrace(
                    node="locate_player_row",
                    status="skipped",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={"reason": "highlighted_row_not_found"},
                )
            )

        # Node 3: fast_ocr_extract (or direct fallback_full_table_ocr)
        attempts = 1
        used_fallback = False
        t0 = time.perf_counter()
        track_bin = self._preprocess_with_mode(track_crop, "baseline")
        if player_row_crop is not None and player_row_crop.size > 0:
            table_bin = self._preprocess_with_mode(player_row_crop, "baseline")
            track_texts = self.ocr_service.extract_text(track_bin)
            table_texts = self.ocr_service.extract_text(table_bin)
            trace.append(
                GraphNodeTrace(
                    node="fast_ocr_extract",
                    status="ok",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={
                        "mode": "baseline",
                        "track_lines": len(track_texts),
                        "table_lines": len(table_texts),
                    },
                )
            )
        else:
            used_fallback = True
            table_bin = self._preprocess_with_mode(table_crop, "baseline")
            track_texts = self.ocr_service.extract_text(track_bin)
            table_texts = self.ocr_service.extract_text(table_bin)
            trace.append(
                GraphNodeTrace(
                    node="fallback_full_table_ocr",
                    status="fallback",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={
                        "mode": "baseline",
                        "track_lines": len(track_texts),
                        "table_lines": len(table_texts),
                    },
                )
            )

        # Node 4: validate_and_match
        t0 = time.perf_counter()
        telemetry_data = self.parser.parse(track_texts, table_texts)
        is_valid, validation_errors, track_match = self._validate(telemetry_data)
        trace.append(
            GraphNodeTrace(
                node="validate_and_match",
                status="ok" if not validation_errors else "retry" if (attempts <= self.max_retries and self._should_retry(validation_errors)) else "ok",
                duration_ms=(time.perf_counter() - t0) * 1000.0,
                details={"is_valid": is_valid, "errors": list(validation_errors)},
            )
        )

        # Node 5 (conditional loop): retry_full_table_clahe
        while attempts <= self.max_retries and self._should_retry(validation_errors):
            attempts += 1
            used_fallback = True
            t0 = time.perf_counter()
            retry_track_bin = self._preprocess_with_mode(track_crop, "clahe")
            retry_table_bin = self._preprocess_with_mode(table_crop, "clahe")
            retry_track_texts = self.ocr_service.extract_text(retry_track_bin)
            retry_table_texts = self.ocr_service.extract_text(retry_table_bin)
            trace.append(
                GraphNodeTrace(
                    node="retry_full_table_clahe",
                    status="retry",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={
                        "attempt": attempts,
                        "mode": "clahe",
                        "track_lines": len(retry_track_texts),
                        "table_lines": len(retry_table_texts),
                    },
                )
            )

            t0 = time.perf_counter()
            retry_data = self.parser.parse(retry_track_texts, retry_table_texts)
            retry_valid, retry_errors, retry_match = self._validate(retry_data)

            # Accept retry result if it improves validity or reduces errors
            if (retry_valid and not is_valid) or (retry_valid == is_valid and len(retry_errors) <= len(validation_errors)):
                telemetry_data = retry_data
                is_valid = retry_valid
                validation_errors = retry_errors
                track_match = retry_match
                track_texts = retry_track_texts
                table_texts = retry_table_texts
                track_bin = retry_track_bin
                table_bin = retry_table_bin

            trace.append(
                GraphNodeTrace(
                    node="validate_and_match",
                    status="ok" if not validation_errors else "fallback",
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                    details={"attempt": attempts, "is_valid": is_valid, "errors": list(validation_errors)},
                )
            )

        # Node 6: finalize_result
        t0 = time.perf_counter()
        trace.append(
            GraphNodeTrace(
                node="finalize_result",
                status="ok" if is_valid else "error",
                duration_ms=(time.perf_counter() - t0) * 1000.0,
                details={"attempts": attempts, "used_fallback": used_fallback},
            )
        )

        return ExtractionGraphResult(
            detected=True,
            match_score=float(score),
            telemetry_data=telemetry_data,
            track_match=track_match,
            is_valid=is_valid,
            validation_errors=validation_errors,
            attempts=attempts,
            used_fallback=used_fallback,
            total_duration_ms=(time.perf_counter() - graph_start) * 1000.0,
            rois=rois,
            trace=trace,
            track_texts=track_texts,
            table_texts=table_texts,
            track_crop=track_crop,
            table_crop=table_crop,
            track_bin=track_bin,
            table_bin=table_bin,
        )

    @staticmethod
    def _should_retry(validation_errors: list[str]) -> bool:
        """Trigger self-correction loop for critical extraction gaps."""
        retry_prefixes = ("invalid_time", "missing_pi", "missing_class", "missing_car")
        return any(err.startswith(retry_prefixes) for err in validation_errors)
