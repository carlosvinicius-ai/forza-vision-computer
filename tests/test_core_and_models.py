"""Unit tests for reusable core modules and vision models (Stage 3)."""

import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from src.core import (
    ArtifactStorage,
    OpenCVImagePreprocessor,
    collect_run_context,
    detect_device,
    load_experiment_config,
)
from src.models.detectors import OpenCVRaceDetector


class TestCoreAndModels(unittest.TestCase):
    def test_load_experiment_config_merges_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "custom.json"
            cfg_path.write_text(
                json.dumps({"detection_threshold": 0.72, "live": {"db_path": "custom.sqlite"}}),
                encoding="utf-8",
            )
            cfg = load_experiment_config(cfg_path)
            self.assertAlmostEqual(cfg["detection_threshold"], 0.72)
            self.assertEqual(cfg["live"]["db_path"], "custom.sqlite")
            # Default keys are preserved via deep merge
            self.assertEqual(cfg["simulation"]["dataset_name"], "forza_simulation")
            self.assertEqual(cfg["target_player"], "CarlinCarlinhus")

    def test_preprocessor_outputs_2x_grayscale_without_disk_io(self) -> None:
        img = np.zeros((40, 80, 3), dtype=np.uint8)
        preprocessor = OpenCVImagePreprocessor(scale_factor=2.0)
        out = preprocessor.preprocess(img)
        self.assertEqual(out.ndim, 2)
        self.assertEqual(out.shape, (80, 160))

    def test_artifact_storage_saves_files_with_relative_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = ArtifactStorage(workspace_root=tmp)
            frame = np.full((60, 80, 3), 128, dtype=np.uint8)
            roi = np.full((20, 30, 3), 200, dtype=np.uint8)

            cap_rel = storage.save_capture(frame, "images/captures/live", timestamp="20260625_120000")
            self.assertEqual(cap_rel, "images/captures/live/race_20260625_120000.jpg")
            self.assertTrue((Path(tmp) / cap_rel).exists())

            ds_paths = storage.save_dataset_images(frame, roi, roi, "dataset", timestamp="20260625_120000")
            self.assertEqual(ds_paths["full_image_path"], "dataset/imagens/race_20260625_120000.png")
            self.assertTrue((Path(tmp) / ds_paths["track_roi_path"]).exists())

            dbg_paths = storage.save_debug_images({"temp_track_bin.png": roi}, "artifacts/debug")
            self.assertEqual(dbg_paths["temp_track_bin.png"], "artifacts/debug/temp_track_bin.png")
            self.assertTrue((Path(tmp) / dbg_paths["temp_track_bin.png"]).exists())

    def test_reproducibility_context(self) -> None:
        self.assertEqual(detect_device(prefer_gpu=False), "cpu")
        ctx = collect_run_context(prefer_gpu=False, seed=42, workspace_root=".")
        self.assertEqual(ctx["device"], "cpu")
        self.assertEqual(ctx["seed"], 42)
        self.assertIsNotNone(ctx["git_commit"])

    def test_opencv_race_detector_matches_real_template_image(self) -> None:
        template_file = Path("images/final_race/Captura de tela 2026-05-25 205555.png")
        if not template_file.exists():
            self.skipTest("Template image not present in workspace")

        detector = OpenCVRaceDetector(template_path=template_file, threshold=0.55)
        self.assertIsNotNone(detector.template)

        frame = cv2.imread(str(template_file))
        detected, score, max_loc, shape = detector.detect_by_template(frame)
        self.assertTrue(detected)
        self.assertGreaterEqual(score, 0.95)
        self.assertIsNotNone(max_loc)
        self.assertIsNotNone(shape)

        # Trigger and cooldown behavior
        triggered, anchor = detector.process_frame(frame)
        self.assertTrue(triggered)
        self.assertIsNotNone(anchor)
        triggered_again, _ = detector.process_frame(frame)
        self.assertFalse(triggered_again)

        # Reset on failed OCR
        detector.report_ocr_status(success=False)
        self.assertFalse(detector.is_active)


if __name__ == "__main__":
    unittest.main()
