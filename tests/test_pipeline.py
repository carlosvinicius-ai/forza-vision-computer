"""Unit tests for ForzaTelemetryPipeline backed by SQLite (Stage 4)."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.core import ArtifactStorage, OpenCVImagePreprocessor
from src.experiments.forza_telemetry import ForzaTelemetryParser, ForzaTelemetryPipeline
from src.persistence import (
    DatabaseManager,
    DatasetRepository,
    ExperimentRunRepository,
    TelemetryRepository,
)


class _StubCapture:
    def __init__(self, frame: np.ndarray) -> None:
        self.frame = frame

    def capture(self) -> np.ndarray:
        return self.frame


class _StubDetector:
    def __init__(self, trigger: bool = True) -> None:
        self._trigger = trigger
        self.last_status: bool | None = None

    @property
    def threshold(self) -> float:
        return 0.55

    def process_frame(self, frame: np.ndarray):
        if self._trigger:
            return True, (100, 120, 300, 30)
        return False, None

    def detect_by_template(self, frame: np.ndarray):
        return self._trigger, 0.90, (100, 120), (30, 300)

    def report_ocr_status(self, success: bool) -> None:
        self.last_status = success


class _StubOCR:
    def __init__(self, responses: list[list[str]]) -> None:
        self.responses = list(responses)

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        return self.responses.pop(0)


class TestForzaTelemetryPipeline(unittest.TestCase):
    def test_valid_frame_persists_telemetry_dataset_and_debug_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = DatabaseManager(root / "artifacts" / "db" / "sim.sqlite")
            db.initialize()
            runs = ExperimentRunRepository(db)
            telemetry_repo = TelemetryRepository(db)
            dataset_repo = DatasetRepository(db)

            run_id = runs.start_run("forza_telemetry", "simulation", {"threshold": 0.55})
            frame = np.full((720, 1280, 3), 80, dtype=np.uint8)
            detector = _StubDetector(trigger=True)
            ocr = _StubOCR([
                ["Circuito de Daikoku"],
                ["01", "CarlinCarlinhus", "Mazda MX-5 RF", "B", "509", "02:42.496"],
            ])

            pipeline = ForzaTelemetryPipeline(
                run_id=run_id,
                source_type="simulation",
                capture_service=_StubCapture(frame),
                detector_service=detector,
                preprocessor=OpenCVImagePreprocessor(),
                ocr_service=ocr,
                parser=ForzaTelemetryParser(),
                storage=ArtifactStorage(root),
                telemetry_repo=telemetry_repo,
                dataset_repo=dataset_repo,
                captures_dir="images/captures/simulation",
                dataset_dir="artifacts/datasets/simulation",
                dataset_name="forza_simulation",
                save_dataset=True,
                debug_dir="artifacts/debug",
                save_debug_images=True,
                stabilization_seconds=0.0,
            )

            triggered = pipeline.execute_step(frame)
            self.assertTrue(triggered)
            self.assertTrue(detector.last_status)

            records = telemetry_repo.list_records(run_id=run_id)
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["track_name"], "Circuito de Daikoku")
            self.assertEqual(records[0]["position_int"], 1)
            self.assertEqual(records[0]["car_class"], "B")
            self.assertEqual(records[0]["pi"], 509)
            self.assertTrue((root / records[0]["screenshot_path"]).exists())

            samples = dataset_repo.list_samples(dataset_name="forza_simulation")
            self.assertEqual(len(samples), 1)
            self.assertEqual(samples[0]["telemetry_record_id"], records[0]["id"])
            self.assertTrue((root / samples[0]["full_image_path"]).exists())
            self.assertTrue((root / "artifacts" / "debug" / "temp_track_bin.png").exists())
            self.assertFalse((root / "temp_track_bin.png").exists())

    def test_invalid_time_rejects_record_and_resets_detector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = DatabaseManager(":memory:")
            db.initialize()
            runs = ExperimentRunRepository(db)
            telemetry_repo = TelemetryRepository(db)
            dataset_repo = DatasetRepository(db)

            run_id = runs.start_run("forza_telemetry", "simulation", {})
            frame = np.full((720, 1280, 3), 80, dtype=np.uint8)
            detector = _StubDetector(trigger=True)
            ocr = _StubOCR([["Kita Ine"], ["01", "OutroJogador"]])

            pipeline = ForzaTelemetryPipeline(
                run_id=run_id,
                source_type="simulation",
                capture_service=_StubCapture(frame),
                detector_service=detector,
                preprocessor=OpenCVImagePreprocessor(),
                ocr_service=ocr,
                parser=ForzaTelemetryParser(),
                storage=ArtifactStorage(root),
                telemetry_repo=telemetry_repo,
                dataset_repo=dataset_repo,
                stabilization_seconds=0.0,
                save_debug_images=False,
            )

            triggered = pipeline.execute_step(frame)
            self.assertFalse(triggered)
            self.assertFalse(detector.last_status)
            self.assertEqual(telemetry_repo.count_records(), 0)
            self.assertEqual(dataset_repo.count_samples(), 0)
            db.close()

    def test_pipeline_resolves_known_track_and_flags_unknown_track(self) -> None:
        from src.experiments.forza_telemetry.track_matcher import TrackMatcher
        from src.persistence import TrackRepository

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = DatabaseManager(":memory:")
            db.initialize()
            runs = ExperimentRunRepository(db)
            telemetry_repo = TelemetryRepository(db)
            dataset_repo = DatasetRepository(db)
            track_repo = TrackRepository(db)
            tid = track_repo.upsert_track(
                slug="circuito_de_daikoku",
                name="Circuito de Daikoku",
                race_type="Corrida de Estrada",
                wristband="Pulseira Amarela",
                distance_km=2.7,
                completed=False,
                won=False,
            )
            matcher = TrackMatcher(track_repo)

            run_id = runs.start_run("forza_telemetry", "live", {})
            frame = np.full((720, 1280, 3), 80, dtype=np.uint8)

            # 1) Known track -> linked + progress marked won=1
            pipeline = ForzaTelemetryPipeline(
                run_id=run_id,
                source_type="live",
                capture_service=_StubCapture(frame),
                detector_service=_StubDetector(trigger=True),
                preprocessor=OpenCVImagePreprocessor(),
                ocr_service=_StubOCR([
                    ["Circuito de Daikoku"],
                    ["01", "CarlinCarlinhus", "Mazda MX-5 RF", "B", "509", "02:42.496"],
                ]),
                parser=ForzaTelemetryParser(),
                storage=ArtifactStorage(root),
                telemetry_repo=telemetry_repo,
                dataset_repo=dataset_repo,
                track_repo=track_repo,
                track_matcher=matcher,
                update_track_progress=True,
                save_dataset=False,
                save_debug_images=False,
                stabilization_seconds=0.0,
            )
            self.assertTrue(pipeline.execute_step(frame))
            track = track_repo.get_track(tid)
            self.assertEqual(track["completed"], 1)
            self.assertEqual(track["won"], 1)

            # 2) Unknown track -> saved with track_id=None and needs_track_review=1
            pipeline_unknown = ForzaTelemetryPipeline(
                run_id=run_id,
                source_type="live",
                capture_service=_StubCapture(frame),
                detector_service=_StubDetector(trigger=True),
                preprocessor=OpenCVImagePreprocessor(),
                ocr_service=_StubOCR([
                    ["Pista Secreta Nova"],
                    ["03", "CarlinCarlinhus", "Supra", "A", "750", "02:10.123"],
                ]),
                parser=ForzaTelemetryParser(),
                storage=ArtifactStorage(root),
                telemetry_repo=telemetry_repo,
                dataset_repo=dataset_repo,
                track_repo=track_repo,
                track_matcher=matcher,
                update_track_progress=True,
                save_dataset=False,
                save_debug_images=False,
                stabilization_seconds=0.0,
            )
            self.assertTrue(pipeline_unknown.execute_step(frame))
            pending = telemetry_repo.list_pending_track_reviews()
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["track_name"], "Pista Secreta Nova")
            db.close()


if __name__ == "__main__":
    unittest.main()
