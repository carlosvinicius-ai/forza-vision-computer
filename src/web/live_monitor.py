"""Background live screen monitoring manager integrated with the FastAPI web app."""

from __future__ import annotations

import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from src.core import (
    ArtifactStorage,
    OpenCVImagePreprocessor,
    collect_run_context,
    load_experiment_config,
)
from src.core.capture import WindowCapture
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser
from src.experiments.forza_telemetry.pipeline import ForzaTelemetryPipeline
from src.experiments.forza_telemetry.track_matcher import TrackMatcher
from src.models.detectors import OpenCVRaceDetector
from src.models.ocr import EasyOCRProvider, GoogleVisionOCRProvider, RapidOCRProvider
from src.persistence import (
    CarRepository,
    DatabaseManager,
    DatasetRepository,
    DifficultyProfileRepository,
    ExperimentRunRepository,
    TelemetryRepository,
    TrackRepository,
)


def _now_hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


class LiveMonitorManager:
    """Manages a single cancellable live capture & extraction thread backed by SQLite."""

    def __init__(
        self,
        live_db_path: str | Path = "artifacts/db/cv_lab.sqlite",
        catalog_path: str | Path = "configs/tracks_catalog.json",
        workspace_root: str | Path = ".",
        capture_factory: Callable[[str], Any] | None = None,
        detector_factory: Callable[[str, float], Any] | None = None,
        ocr_factory: Callable[[str], Any] | None = None,
        loop_interval: float = 0.25,
        stabilization_seconds: float = 2.0,
    ) -> None:
        self.live_db_path = Path(live_db_path)
        self.catalog_path = Path(catalog_path)
        self.workspace_root = Path(workspace_root)
        self._capture_factory = capture_factory
        self._detector_factory = detector_factory
        self._ocr_factory = ocr_factory
        self.loop_interval = loop_interval
        self.stabilization_seconds = stabilization_seconds

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._running = False
        self._state = "idle"
        self._run_id: int | None = None
        self._window_title = "Xbox"
        self._ocr_provider = "rapidocr"
        self._detection_threshold = 0.55
        self._use_extraction_graph = True
        self._last_match_score = 0.0
        self._frames_checked = 0
        self._records_saved = 0
        self._last_record: dict[str, Any] | None = None
        self._started_at: str | None = None
        self._last_error: str | None = None
        self._last_frame: np.ndarray | None = None
        self._last_frame_ts: float = 0.0
        self._detector_metrics: dict[str, Any] = {
            "reward_score": 0.0,
            "true_positives": 0,
            "false_positives": 0,
            "structural_rejections": 0,
            "base_threshold": 0.55,
            "effective_threshold": 0.55,
        }
        self._logs: deque[dict[str, str]] = deque(maxlen=50)

    def _log(self, message: str, level: str = "info") -> None:
        entry = {"ts": _now_hms(), "level": level, "message": message}
        with self._lock:
            self._logs.append(entry)

    def _build_capture(self, window_title: str) -> Any:
        if self._capture_factory is not None:
            return self._capture_factory(window_title)
        return WindowCapture(window_title=window_title)

    def _build_detector(self, template_path: str, threshold: float, cfg: dict[str, Any] | None = None) -> Any:
        if self._detector_factory is not None:
            return self._detector_factory(template_path, threshold)
        tpl = Path(template_path)
        if not tpl.is_absolute():
            tpl = self.workspace_root / tpl
        cfg_data = cfg or {}
        extras: list[Path] = []
        for raw in cfg_data.get("extra_template_paths", []) or []:
            ep = Path(raw)
            if not ep.is_absolute():
                ep = self.workspace_root / ep
            if ep.exists():
                extras.append(ep)
        return OpenCVRaceDetector(
            template_path=tpl,
            threshold=threshold,
            extra_template_paths=extras,
            structural_verification=bool(cfg_data.get("detector_structural_verification", True)),
            header_lime_min_ratio=float(cfg_data.get("detector_header_lime_min_ratio", 0.35)),
            confirm_frames=int(cfg_data.get("detector_confirm_frames", 2)),
        )

    def _build_ocr(self, provider_name: str, prefer_gpu: bool = False) -> Any:
        if self._ocr_factory is not None:
            return self._ocr_factory(provider_name)
        name = provider_name.lower().strip()
        if name == "easyocr":
            return EasyOCRProvider(gpu=prefer_gpu)
        if name == "google":
            return GoogleVisionOCRProvider()
        return RapidOCRProvider()

    def start(
        self,
        window_title: str = "Xbox",
        ocr_provider: str = "rapidocr",
        detection_threshold: float = 0.55,
        use_extraction_graph: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self._running:
                raise RuntimeError("Monitoramento ao vivo já está em execução.")
            self._running = True
            self._state = "starting"
            self._window_title = window_title
            self._ocr_provider = ocr_provider.lower().strip()
            self._detection_threshold = float(detection_threshold)
            self._use_extraction_graph = bool(use_extraction_graph)
            self._last_match_score = 0.0
            self._frames_checked = 0
            self._records_saved = 0
            self._last_record = None
            self._last_error = None
            self._started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._logs.clear()
            self._stop_event.clear()

        cfg = load_experiment_config()
        live_cfg = cfg["live"]
        run_ctx = collect_run_context(prefer_gpu=bool(cfg.get("ocr_gpu", False)))

        db = DatabaseManager(self.live_db_path)
        db.initialize()
        if self.catalog_path.exists():
            from src.persistence.migrations.sync_tracks import sync_catalog_to_sqlite

            sync_catalog_to_sqlite(self.catalog_path, self.live_db_path)

        runs_repo = ExperimentRunRepository(db)
        model_name = f"template_matching+{self._ocr_provider}" + ("+graph" if self._use_extraction_graph else "")
        run_id = runs_repo.start_run(
            experiment_name=cfg.get("experiment_name", "forza_telemetry"),
            mode="live",
            model_name=model_name,
            config={
                **cfg,
                "window_title": self._window_title,
                "ocr_provider": self._ocr_provider,
                "detection_threshold": self._detection_threshold,
                "use_extraction_graph": self._use_extraction_graph,
            },
            device=run_ctx["device"],
            seed=run_ctx["seed"],
            git_commit=run_ctx["git_commit"],
            notes="Started from Web Pit Wall Monitor",
        )
        db.close()

        with self._lock:
            self._run_id = run_id

        self._log(
            f"Captura automática iniciada na janela '{self._window_title}' — aguardando tela final da corrida.",
            "ok",
        )

        self._thread = threading.Thread(
            target=self._run_loop,
            args=(run_id, cfg, live_cfg),
            name="forza-live-monitor",
            daemon=True,
        )
        self._thread.start()
        return self.get_status()

    def _run_loop(self, run_id: int, cfg: dict[str, Any], live_cfg: dict[str, Any]) -> None:
        start_mono = time.monotonic()
        db = DatabaseManager(self.live_db_path)
        db.initialize()
        runs_repo = ExperimentRunRepository(db)
        telemetry_repo = TelemetryRepository(db)
        dataset_repo = DatasetRepository(db)
        track_repo = TrackRepository(db)
        car_repo = CarRepository(db)
        difficulty_repo = DifficultyProfileRepository(db)
        active_difficulty_id = difficulty_repo.sync_active_from_config(cfg.get("difficulty"))
        track_matcher = TrackMatcher(
            track_repo,
            fuzzy_threshold=float(cfg.get("track_match_threshold", 0.78)),
        )

        status = "completed"
        records_saved = 0
        detector_service: Any = None
        save_hard_negatives = bool(cfg.get("save_hard_negatives", True))
        negatives_dir = self.workspace_root / str(cfg.get("negatives_dir", "images/negatives"))
        try:
            capture_service = self._build_capture(self._window_title)
            detector_service = self._build_detector(
                str(cfg.get("template_path", "images/final_race/Captura de tela 2026-05-25 205555.png")),
                self._detection_threshold,
                cfg=cfg,
            )
            ocr_service = self._build_ocr(self._ocr_provider, prefer_gpu=bool(cfg.get("ocr_gpu", False)))
            preprocessor = OpenCVImagePreprocessor(mode="baseline")
            parser = ForzaTelemetryParser(
                target_player=cfg.get("target_player", "CarlinCarlinhus"),
                aliases=cfg.get("target_player_aliases", ["carlin", "carlinhus"]),
            )
            storage = ArtifactStorage(self.workspace_root)

            pipeline = ForzaTelemetryPipeline(
                run_id=run_id,
                source_type="live",
                capture_service=capture_service,
                detector_service=detector_service,
                preprocessor=preprocessor,
                ocr_service=ocr_service,
                parser=parser,
                storage=storage,
                telemetry_repo=telemetry_repo,
                dataset_repo=dataset_repo,
                track_repo=track_repo,
                track_matcher=track_matcher,
                update_track_progress=True,
                captures_dir=live_cfg["captures_dir"],
                dataset_dir=live_cfg["dataset_dir"],
                dataset_name=live_cfg["dataset_name"],
                save_dataset=bool(live_cfg.get("save_dataset", True)),
                debug_dir=cfg.get("debug_dir", "artifacts/debug"),
                save_debug_images=bool(cfg.get("save_debug_images", True)),
                stabilization_seconds=self.stabilization_seconds,
                use_extraction_graph=self._use_extraction_graph,
                table_height_multiplier=float(cfg.get("table_height_multiplier", 14.2)),
                max_extraction_retries=1,
                difficulty_profile_id=active_difficulty_id,
                car_repo=car_repo,
            )

            with self._lock:
                self._state = "monitoring"

            while not self._stop_event.is_set():
                frame = capture_service.capture()
                if frame is None:
                    with self._lock:
                        self._state = "waiting_window"
                    self._stop_event.wait(min(1.0, max(0.1, self.loop_interval * 2)))
                    continue

                _, score, _, _ = detector_service.detect_by_template(frame)
                with self._lock:
                    self._state = "monitoring"
                    self._frames_checked += 1
                    self._last_match_score = float(score)
                    self._last_frame = frame.copy()
                    self._last_frame_ts = time.time()

                if score >= detector_service.threshold:
                    with self._lock:
                        self._state = "extracting"
                    self._log("Tela final da corrida detectada — lendo resultado...", "warn")

                prev_fp = int(getattr(detector_service, "false_positives", 0))
                saved = pipeline.execute_step(frame)
                new_fp = int(getattr(detector_service, "false_positives", 0))
                if hasattr(detector_service, "get_metrics"):
                    with self._lock:
                        self._detector_metrics = detector_service.get_metrics()
                if not saved and new_fp > prev_fp:
                    if save_hard_negatives:
                        try:
                            negatives_dir.mkdir(parents=True, exist_ok=True)
                            neg_file = negatives_dir / f"fp_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
                            cv2.imwrite(str(neg_file), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
                        except Exception:
                            pass
                    self._log(
                        f"Alarme falso descartado (-2 pts) — sensibilidade ajustada para "
                        f"{round(detector_service.threshold * 100)}%.",
                        "warn",
                    )
                if saved:
                    records_saved += 1
                    latest_records = telemetry_repo.list_records(run_id=run_id)
                    last_rec = latest_records[-1] if latest_records else None
                    with self._lock:
                        self._records_saved = records_saved
                        self._last_record = last_rec
                    if last_rec:
                        self._log(
                            f"Corrida registrada: {last_rec['track_name']} • "
                            f"{last_rec['car_name']} ({last_rec['final_time']}).",
                            "ok",
                        )
                    else:
                        self._log("Nova corrida registrada no histórico.", "ok")

                self._stop_event.wait(self.loop_interval)
        except Exception as exc:
            status = "failed"
            with self._lock:
                self._state = "error"
                self._last_error = str(exc)
            self._log(f"Não foi possível concluir a leitura: {exc}", "error")
        finally:
            duration = time.monotonic() - start_mono
            try:
                runs_repo.record_metric(run_id, "valid_records_saved", records_saved)
                if detector_service is not None and hasattr(detector_service, "get_metrics"):
                    dm = detector_service.get_metrics()
                    runs_repo.record_metric(run_id, "detector_reward_score", float(dm["reward_score"]))
                    runs_repo.record_metric(run_id, "detector_true_positives", float(dm["true_positives"]))
                    runs_repo.record_metric(run_id, "detector_false_positives", float(dm["false_positives"]))
                    runs_repo.record_metric(run_id, "detector_structural_rejections", float(dm["structural_rejections"]))
                    runs_repo.record_metric(run_id, "detector_final_threshold", float(dm["effective_threshold"]))
                runs_repo.finish_run(run_id, status=status, duration_seconds=duration)
            except Exception:
                pass
            db.close()
            with self._lock:
                self._running = False
                if self._state != "error":
                    self._state = "idle"
            self._log(f"Captura encerrada ({records_saved} corrida(s) registrada(s)).", "info")

    def stop(self) -> dict[str, Any]:
        thread = self._thread
        self._stop_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        with self._lock:
            self._running = False
            self._state = "idle"
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "state": self._state,
                "run_id": self._run_id,
                "window_title": self._window_title,
                "ocr_provider": self._ocr_provider,
                "detection_threshold": self._detection_threshold,
                "use_extraction_graph": self._use_extraction_graph,
                "last_match_score": round(self._last_match_score, 4),
                "frames_checked": self._frames_checked,
                "records_saved": self._records_saved,
                "last_record": self._last_record,
                "has_frame": self._last_frame is not None,
                "last_frame_ts": self._last_frame_ts,
                "started_at": self._started_at,
                "last_error": self._last_error,
                "detector_metrics": dict(self._detector_metrics),
                "logs": list(self._logs),
            }

    def get_last_frame_bgr(self) -> np.ndarray | None:
        with self._lock:
            return None if self._last_frame is None else self._last_frame.copy()

    def get_last_frame_jpeg(self, max_width: int = 960) -> bytes | None:
        frame = self.get_last_frame_bgr()
        if frame is None:
            return None
        h, w = frame.shape[:2]
        if w > max_width:
            scale = max_width / float(w)
            frame = cv2.resize(frame, (max_width, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            return None
        return encoded.tobytes()

    def capture_single_frame(self, window_title: str | None = None) -> np.ndarray | None:
        cached = self.get_last_frame_bgr()
        if self._running and cached is not None:
            return cached
        cap = self._build_capture(window_title or self._window_title)
        frame = cap.capture()
        if frame is not None:
            with self._lock:
                self._last_frame = frame.copy()
                self._last_frame_ts = time.time()
        return frame
