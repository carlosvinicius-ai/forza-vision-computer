"""TDD tests for DPI awareness, 12th-row coverage, PlayerRowDetector, RapidOCR, and ForzaExtractionGraph."""

from __future__ import annotations

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.core.capture import enable_windows_dpi_awareness
from src.core.preprocessing import OpenCVImagePreprocessor
from src.experiments.forza_agent_graph import ForzaExtractionGraph
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser
from src.experiments.forza_telemetry.track_matcher import TrackMatcher
from src.models.detectors import OpenCVRaceDetector, PlayerRowDetector
from src.models.ocr import RapidOCRProvider
from src.persistence import DatabaseManager, TrackRepository

TEMPLATE_IMG = Path("images/final_race/Captura de tela 2026-05-25 205555.png")
SECOND_IMG = Path("images/final_race/Captura de tela 2026-06-04 231330.png")


class _SequenceOCR:
    """Stub OCR provider returning predefined responses and recording call count/shapes."""

    def __init__(self, responses: list[list[str]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[int, ...]] = []

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        self.calls.append(tuple(image_np.shape))
        if not self.responses:
            return []
        return self.responses.pop(0)


class _FixedDetector:
    def __init__(self, anchor: tuple[int, int, int, int] = (280, 210, 1349, 59), score: float = 0.95) -> None:
        self._anchor = anchor
        self._score = score

    @property
    def threshold(self) -> float:
        return 0.55

    def detect_by_template(self, frame: np.ndarray):
        x, y, w, h = self._anchor
        return True, self._score, (x, y), (h, w)

    def process_frame(self, frame: np.ndarray):
        return True, self._anchor

    def report_ocr_status(self, success: bool) -> None:
        pass


class _FixedRowDetector:
    def __init__(self, bbox: tuple[int, int, int, int] | None) -> None:
        self._bbox = bbox

    def detect(self, table_roi: np.ndarray) -> tuple[int, int, int, int] | None:
        return self._bbox


class TestExtractionGraphTDD(unittest.TestCase):
    def test_window_capture_enables_dpi_awareness_helper(self) -> None:
        # Must execute safely without raising on Windows (or non-Windows)
        result = enable_windows_dpi_awareness()
        self.assertIsInstance(result, bool)

    def test_table_roi_covers_12th_position_on_1080p_screenshot(self) -> None:
        self.assertTrue(TEMPLATE_IMG.exists(), f"Missing fixture image: {TEMPLATE_IMG}")
        frame = cv2.imread(str(TEMPLATE_IMG))
        self.assertIsNotNone(frame)
        h_frame, w_frame = frame.shape[:2]

        detector = OpenCVRaceDetector(template_path=TEMPLATE_IMG, threshold=0.55)
        detected, score, max_loc, t_shape = detector.detect_by_template(frame)
        self.assertTrue(detected)
        self.assertGreaterEqual(score, 0.95)
        anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])

        rois = ForzaExtractionGraph.compute_rois(frame, anchor, table_height_multiplier=14.2)
        _, y_tbl, _, h_tbl = rois.table_roi
        coverage = (y_tbl + h_tbl) / h_frame
        self.assertGreaterEqual(
            coverage,
            0.98,
            f"table_roi vertical coverage {coverage:.2%} does not cover 12th position (>= 98%)",
        )
        self.assertLessEqual(y_tbl + h_tbl, h_frame)
        self.assertEqual(rois.frame_width, w_frame)
        self.assertEqual(rois.frame_height, h_frame)

    def test_player_row_detector_finds_highlighted_row_on_real_screenshots(self) -> None:
        detector = OpenCVRaceDetector(template_path=TEMPLATE_IMG, threshold=0.55)
        row_detector = PlayerRowDetector()

        for img_path in (TEMPLATE_IMG, SECOND_IMG):
            self.assertTrue(img_path.exists(), f"Missing fixture image: {img_path}")
            frame = cv2.imread(str(img_path))
            self.assertIsNotNone(frame)
            detected, _, max_loc, t_shape = detector.detect_by_template(frame)
            self.assertTrue(detected, f"Template not detected on {img_path.name}")
            anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])
            rois = ForzaExtractionGraph.compute_rois(frame, anchor, table_height_multiplier=14.2)
            x_tbl, y_tbl, w_tbl, h_tbl = rois.table_roi
            table_roi = frame[y_tbl : y_tbl + h_tbl, x_tbl : x_tbl + w_tbl]

            bbox = row_detector.detect(table_roi)
            self.assertIsNotNone(bbox, f"PlayerRowDetector failed to find highlighted row on {img_path.name}")
            rx, ry, rw, rh = bbox
            self.assertGreater(rw, w_tbl * 0.5, f"Row width too small on {img_path.name}: {rw} vs {w_tbl}")
            self.assertGreaterEqual(rh, 20, f"Row height too small on {img_path.name}: {rh}")
            self.assertLessEqual(rh, h_tbl * 0.20, f"Row height too large on {img_path.name}: {rh} vs {h_tbl}")

    def test_extraction_graph_fast_path_succeeds_without_retry(self) -> None:
        db = DatabaseManager(":memory:")
        db.initialize()
        track_repo = TrackRepository(db)
        track_repo.upsert_track(
            slug="circuito_de_daikoku",
            name="Circuito de Daikoku",
            race_type="Corrida de Estrada",
            wristband="Pulseira Amarela",
            distance_km=2.7,
        )
        matcher = TrackMatcher(track_repo)

        frame = np.full((1080, 1920, 3), 240, dtype=np.uint8)
        ocr = _SequenceOCR([
            ["Circuito de Daikoku"],
            ["01", "CarlinCarlinhus", "Mazda MX-5 RF", "B", "509", "02:42,496"],
        ])
        graph = ForzaExtractionGraph(
            detector_service=_FixedDetector(),
            player_row_detector=_FixedRowDetector((10, 15, 1400, 62)),
            ocr_service=ocr,
            preprocessor=OpenCVImagePreprocessor(mode="baseline"),
            parser=ForzaTelemetryParser(),
            track_matcher=matcher,
            max_retries=1,
        )

        result = graph.run(frame)
        db.close()

        self.assertTrue(result.detected)
        self.assertTrue(result.is_valid)
        self.assertFalse(result.used_fallback)
        self.assertEqual(result.attempts, 1)
        self.assertEqual(len(ocr.calls), 2)
        self.assertEqual(result.telemetry_data["tempo"], "02:42.496")
        self.assertEqual(result.telemetry_data["classe"], "B")
        self.assertEqual(result.telemetry_data["pi"], "509")
        self.assertTrue(result.track_match.matched)
        self.assertIsNotNone(result.rois.player_row_roi)

        node_names = [step.node for step in result.trace]
        self.assertEqual(
            node_names,
            [
                "detect_and_crop",
                "locate_player_row",
                "fast_ocr_extract",
                "validate_and_match",
                "finalize_result",
            ],
        )
        for step in result.trace:
            self.assertGreaterEqual(step.duration_ms, 0.0)

    def test_extraction_graph_retry_loop_recovers_via_clahe_or_full_table(self) -> None:
        frame = np.full((1080, 1920, 3), 240, dtype=np.uint8)
        # Attempt 1 (fast row): missing final time -> validator triggers retry loop
        # Attempt 2 (retry full table with CLAHE): complete valid data
        ocr = _SequenceOCR([
            ["Trilha do Aeródromo"],
            ["02", "CarlinCarlinhus", "Toyota Celica 1994"],
            ["Trilha do Aeródromo"],
            ["02", "CarlinCarlinhus", "Toyota Celica 1994", "C", "500", "02:52,072"],
        ])
        graph = ForzaExtractionGraph(
            detector_service=_FixedDetector(),
            player_row_detector=_FixedRowDetector((10, 15, 1400, 62)),
            ocr_service=ocr,
            preprocessor=OpenCVImagePreprocessor(mode="baseline"),
            parser=ForzaTelemetryParser(),
            max_retries=1,
        )

        result = graph.run(frame)
        self.assertTrue(result.detected)
        self.assertTrue(result.is_valid)
        self.assertTrue(result.used_fallback)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(ocr.calls), 4)
        self.assertEqual(result.telemetry_data["tempo"], "02:52.072")
        self.assertEqual(result.telemetry_data["pi"], "500")

        node_names = [step.node for step in result.trace]
        self.assertIn("retry_full_table_clahe", node_names)

    def test_rapidocr_provider_extracts_text_from_real_crop(self) -> None:
        self.assertTrue(TEMPLATE_IMG.exists(), f"Missing fixture image: {TEMPLATE_IMG}")
        frame = cv2.imread(str(TEMPLATE_IMG))
        self.assertIsNotNone(frame)

        detector = OpenCVRaceDetector(template_path=TEMPLATE_IMG, threshold=0.55)
        detected, _, max_loc, t_shape = detector.detect_by_template(frame)
        self.assertTrue(detected)
        anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])
        rois = ForzaExtractionGraph.compute_rois(frame, anchor, table_height_multiplier=14.2)
        x_tbl, y_tbl, w_tbl, h_tbl = rois.table_roi
        table_roi = frame[y_tbl : y_tbl + h_tbl, x_tbl : x_tbl + w_tbl]

        pre = OpenCVImagePreprocessor(mode="baseline")
        provider = RapidOCRProvider()
        texts = provider.extract_text(pre.preprocess(table_roi))
        self.assertIsInstance(texts, list)
        self.assertGreater(len(texts), 0, "RapidOCRProvider returned empty text on real leaderboard crop")
        joined = " ".join(texts)
        self.assertRegex(joined, r"\d{1,2}[:\.]\d{2}[\.,]\d{2,3}")


if __name__ == "__main__":
    unittest.main()
