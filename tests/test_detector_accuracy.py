"""Tests for multi-stage OpenCVRaceDetector accuracy, reward/penalty, and cooldown behavior."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from src.experiments.forza_telemetry.detector_benchmark import run_benchmark
from src.models.detectors import OpenCVRaceDetector


class TestDetectorAccuracyAndAdaptation(unittest.TestCase):
    def test_reward_and_penalty_adjust_score_and_threshold(self) -> None:
        det = OpenCVRaceDetector(
            template_path=Path("images/final_race/Captura de tela 2026-05-25 205555.png"),
            threshold=0.55,
            reward_points=1.0,
            penalty_points=2.0,
            threshold_step_up=0.02,
            threshold_step_down=0.005,
        )
        self.assertAlmostEqual(det.reward_score, 0.0)
        self.assertAlmostEqual(det.threshold, 0.55)

        det.report_ocr_status(success=False)
        self.assertAlmostEqual(det.reward_score, -2.0)
        self.assertAlmostEqual(det.threshold, 0.57)
        self.assertEqual(det.false_positives, 1)
        self.assertFalse(det.is_active)

        det.report_ocr_status(success=True)
        self.assertAlmostEqual(det.reward_score, -1.0)
        self.assertAlmostEqual(det.threshold, 0.565)
        self.assertEqual(det.true_positives, 1)

    def test_structural_verification_rejects_gray_image_without_cooldown(self) -> None:
        det = OpenCVRaceDetector(
            template_path=Path("images/final_race/Captura de tela 2026-05-25 205555.png"),
            threshold=0.55,
            structural_verification=True,
            use_spatial_roi=True,
        )
        # Gray image lacks the chartreuse green header bar
        gray_frame = np.full((1080, 1920, 3), 110, dtype=np.uint8)
        ok, reason = det.verify_structure(gray_frame, (280, 210, 1349, 59))
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("low_header_lime"))
        self.assertFalse(det.is_active)

    def test_multistage_detector_achieves_high_f1_on_real_dataset(self) -> None:
        summary = run_benchmark(workspace_root=".", record_to_sim_db=False)
        base = summary["baseline"]
        multi = summary["multistage"]
        self.assertGreaterEqual(multi["f1_score"], 0.95)
        self.assertGreaterEqual(multi["precision"], 0.95)
        self.assertGreater(multi["f1_score"], base["f1_score"])
        self.assertLess(multi["fp"], base["fp"])


if __name__ == "__main__":
    unittest.main()
