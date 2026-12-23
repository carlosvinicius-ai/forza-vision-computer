"""TDD tests for LiveMonitorManager and /api/monitor/* endpoints (Stage 1A)."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from src.persistence import DatabaseManager, ExperimentRunRepository
from src.web.app import create_app
from src.web.live_monitor import LiveMonitorManager


class _StubCapture:
    def __init__(self, frame: np.ndarray) -> None:
        self._frame = frame

    def capture(self) -> np.ndarray:
        return self._frame


class _StubDetector:
    def __init__(self, score: float = 0.92, trigger_once: bool = True) -> None:
        self._threshold = 0.55
        self._score = score
        self._trigger_once = trigger_once
        self._triggered = False
        self.is_active = False

    @property
    def threshold(self) -> float:
        return self._threshold

    def detect_by_template(self, frame: np.ndarray):
        return self._score >= self._threshold, self._score, (280, 210), (59, 1349)

    def process_frame(self, frame: np.ndarray):
        if self._trigger_once and not self._triggered:
            self._triggered = True
            self.is_active = True
            return True, (280, 210, 1349, 59)
        return False, None

    def report_ocr_status(self, success: bool) -> None:
        if not success:
            self.is_active = False


class _StubOCR:
    def __init__(self) -> None:
        self._call = 0

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        self._call += 1
        if self._call % 2 == 1:
            return ["Circuito de Daikoku"]
        return ["01", "CarlinCarlinhus", "Mazda MX-5 RF", "B", "509", "02:42,496"]


class TestLiveMonitorTDD(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.live_db = self.root / "artifacts" / "db" / "cv_lab.sqlite"
        self.sim_db = self.root / "artifacts" / "db" / "cv_lab_simulation.sqlite"
        self.catalog = self.root / "configs" / "tracks_catalog.json"
        self.catalog.parent.mkdir(parents=True, exist_ok=True)
        self.catalog.write_text(json.dumps({"version": 1, "tracks": []}), encoding="utf-8")
        self.frame = np.full((720, 1280, 3), 90, dtype=np.uint8)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_manager(self, trigger_once: bool = True) -> LiveMonitorManager:
        return LiveMonitorManager(
            live_db_path=self.live_db,
            catalog_path=self.catalog,
            workspace_root=self.root,
            capture_factory=lambda title: _StubCapture(self.frame),
            detector_factory=lambda tpl, thr: _StubDetector(score=0.92, trigger_once=trigger_once),
            ocr_factory=lambda name: _StubOCR(),
            loop_interval=0.03,
            stabilization_seconds=0.0,
        )

    def test_monitor_starts_runs_steps_and_stops_cleanly(self) -> None:
        mgr = self._make_manager(trigger_once=True)
        self.assertFalse(mgr.get_status()["running"])

        status = mgr.start(window_title="Xbox", ocr_provider="rapidocr", detection_threshold=0.55)
        self.assertTrue(status["running"])
        run_id = status["run_id"]
        self.assertIsNotNone(run_id)

        deadline = time.time() + 2.0
        while time.time() < deadline:
            st = mgr.get_status()
            if st["frames_checked"] >= 2 and st["records_saved"] >= 1:
                break
            time.sleep(0.03)

        mid = mgr.get_status()
        self.assertTrue(mid["running"])
        self.assertGreater(mid["frames_checked"], 0)
        self.assertGreaterEqual(mid["last_match_score"], 0.9)
        self.assertGreaterEqual(mid["records_saved"], 1)
        self.assertGreater(len(mid["logs"]), 0)

        t0 = time.perf_counter()
        final = mgr.stop()
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.0)
        self.assertFalse(final["running"])
        self.assertEqual(final["state"], "idle")

        db = DatabaseManager(self.live_db)
        run = ExperimentRunRepository(db).get_run(run_id)
        db.close()
        self.assertIsNotNone(run)
        self.assertEqual(run["status"], "completed")

    def test_monitor_rejects_duplicate_start_and_returns_jpeg_snapshot(self) -> None:
        mgr = self._make_manager(trigger_once=False)
        mgr.start(window_title="Xbox", ocr_provider="rapidocr", detection_threshold=0.55)
        try:
            with self.assertRaises(RuntimeError):
                mgr.start(window_title="Xbox", ocr_provider="rapidocr", detection_threshold=0.55)

            deadline = time.time() + 1.5
            jpg = None
            while time.time() < deadline:
                jpg = mgr.get_last_frame_jpeg()
                if jpg is not None:
                    break
                time.sleep(0.03)

            self.assertIsNotNone(jpg)
            assert jpg is not None
            self.assertTrue(jpg.startswith(b"\xff\xd8"), "Snapshot must be a valid JPEG")
        finally:
            mgr.stop()

    def test_monitor_api_endpoints_lifecycle(self) -> None:
        mgr = self._make_manager(trigger_once=False)
        app = create_app(
            live_db_path=self.live_db,
            sim_db_path=self.sim_db,
            catalog_path=self.catalog,
            workspace_root=self.root,
            monitor_manager=mgr,
        )
        client = TestClient(app)

        st0 = client.get("/api/monitor/status")
        self.assertEqual(st0.status_code, 200)
        self.assertFalse(st0.json()["running"])

        r_start = client.post(
            "/api/monitor/start",
            json={
                "window_title": "Xbox",
                "ocr_provider": "rapidocr",
                "detection_threshold": 0.55,
                "use_extraction_graph": True,
            },
        )
        self.assertEqual(r_start.status_code, 200)
        self.assertTrue(r_start.json()["running"])

        try:
            r_dup = client.post("/api/monitor/start", json={"window_title": "Xbox"})
            self.assertEqual(r_dup.status_code, 409)

            deadline = time.time() + 1.5
            r_img = None
            while time.time() < deadline:
                r_img = client.get("/api/monitor/last-frame")
                if r_img.status_code == 200:
                    break
                time.sleep(0.03)

            self.assertIsNotNone(r_img)
            assert r_img is not None
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.headers["content-type"], "image/jpeg")
            self.assertTrue(r_img.content.startswith(b"\xff\xd8"))
        finally:
            r_stop = client.post("/api/monitor/stop")
            self.assertEqual(r_stop.status_code, 200)
            self.assertFalse(r_stop.json()["running"])


if __name__ == "__main__":
    unittest.main()
