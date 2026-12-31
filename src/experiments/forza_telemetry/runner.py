"""Experiment runners (live monitoring and offline simulation) backed by SQLite."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import cv2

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


class MockCaptureService:
    """In-memory FrameSource for offline batch simulation."""

    def __init__(self) -> None:
        self.current_frame: Any = None

    def set_frame(self, frame: Any) -> None:
        self.current_frame = frame

    def capture(self) -> Any:
        return self.current_frame


def _build_ocr_provider(config: dict[str, Any]):
    ocr_choice = str(config.get("ocr_provider", "rapidocr")).lower()
    if ocr_choice == "google":
        return (
            GoogleVisionOCRProvider(credentials_path=config.get("google_credentials_path", "credentials.json")),
            "template_matching+google_vision",
            "cloud_api",
        )
    if ocr_choice == "rapidocr":
        return RapidOCRProvider(), "template_matching+rapidocr", "cpu"
    prefer_gpu = bool(config.get("ocr_gpu", False))
    provider = EasyOCRProvider(gpu=prefer_gpu)
    return provider, "template_matching+easyocr", None


def run_live(config_path: str | Path | None = None) -> None:
    """Run real-time Forza end-of-race telemetry monitoring backed by the live SQLite DB."""
    print("=" * 60)
    print("  FORZA TELEMETRY CAPTURE SYSTEM (CV LAB + SQLITE)")
    print("=" * 60)

    config = load_experiment_config(config_path)
    live_cfg = config["live"]
    run_ctx = collect_run_context(prefer_gpu=bool(config.get("ocr_gpu", False)))

    db = DatabaseManager(live_cfg["db_path"])
    db.initialize()
    catalog_path = Path(config.get("tracks_catalog_path", "configs/tracks_catalog.json"))
    if catalog_path.exists():
        from src.persistence.migrations.sync_tracks import sync_catalog_to_sqlite

        sync_catalog_to_sqlite(catalog_path, live_cfg["db_path"])
    runs_repo = ExperimentRunRepository(db)
    telemetry_repo = TelemetryRepository(db)
    dataset_repo = DatasetRepository(db)
    track_repo = TrackRepository(db)
    car_repo = CarRepository(db)
    difficulty_repo = DifficultyProfileRepository(db)
    active_difficulty_id = difficulty_repo.sync_active_from_config(config.get("difficulty"))
    track_matcher = TrackMatcher(
        track_repo,
        fuzzy_threshold=float(config.get("track_match_threshold", 0.78)),
    )

    capture_service = WindowCapture(window_title=config.get("window_title", "Xbox"))
    detector_service = OpenCVRaceDetector(
        template_path=config.get("template_path"),
        threshold=float(config.get("detection_threshold", 0.55)),
    )
    ocr_service, model_name, device_override = _build_ocr_provider(config)
    preprocessor = OpenCVImagePreprocessor()
    parser = ForzaTelemetryParser(
        target_player=config.get("target_player", "CarlinCarlinhus"),
        aliases=config.get("target_player_aliases", ["carlin", "carlinhus"]),
    )
    storage = ArtifactStorage(".")

    start_mono = time.monotonic()
    run_id = runs_repo.start_run(
        experiment_name=config.get("experiment_name", "forza_telemetry"),
        mode="live",
        model_name=model_name,
        config=config,
        device=device_override or run_ctx["device"],
        seed=run_ctx["seed"],
        git_commit=run_ctx["git_commit"],
    )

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
        debug_dir=config.get("debug_dir", "artifacts/debug"),
        save_debug_images=bool(config.get("save_debug_images", True)),
        stabilization_seconds=2.0,
        use_extraction_graph=bool(config.get("use_extraction_graph", True)),
        table_height_multiplier=float(config.get("table_height_multiplier", 14.2)),
        max_extraction_retries=1,
        difficulty_profile_id=active_difficulty_id,
        car_repo=car_repo,
    )

    print("\n[Inicialização] Todos os módulos carregados com sucesso!")
    print(f"[*] Run ID: {run_id} | Banco SQLite: {live_cfg['db_path']}")
    print(f"[*] Janela a monitorar: '{capture_service.window_title}'")
    print(f"[*] Limiar do Detector: {detector_service.threshold}")
    print(f"[*] Motor OCR ativo: {config.get('ocr_provider', 'easyocr').upper()}")
    print("\nIniciando o loop de monitoramento leve (Pressione Ctrl+C para encerrar)...")

    loop_interval = 0.2
    last_diag_time = 0.0
    diag_interval = 5.0
    valid_records = 0
    status = "completed"

    try:
        while True:
            frame = capture_service.capture()
            if frame is None:
                print("[Aviso] Janela do Xbox não encontrada ou minimizada. Tentando novamente...", end="\r")
                time.sleep(2.0)
                continue

            current_time = time.time()
            if current_time - last_diag_time >= diag_interval:
                _, score, _, _ = detector_service.detect_by_template(frame)
                state = "GATILHAR OCR" if score >= detector_service.threshold else "Aguardando fim de corrida"
                print(
                    f"[Diag] Monitorando... Match do Cabeçalho: {score:.4f} "
                    f"(limiar: {detector_service.threshold}) | Estado: {state}   ",
                    end="\r",
                )
                last_diag_time = current_time

            if pipeline.execute_step(frame):
                valid_records += 1

            time.sleep(loop_interval)
    except KeyboardInterrupt:
        print("\n[Encerrado] Sistema de Telemetria finalizado pelo usuário.")
    except Exception as exc:
        status = "failed"
        print(f"\n[Fatal] Erro crítico no loop principal: {exc}")
    finally:
        duration = time.monotonic() - start_mono
        runs_repo.record_metric(run_id, "valid_records_saved", valid_records)
        runs_repo.finish_run(run_id, status=status, duration_seconds=duration)
        db.close()


def run_simulation(config_path: str | Path | None = None) -> int:
    """Run offline batch simulation writing to the isolated simulation SQLite DB."""
    print("=" * 60)
    print("   SIMULAÇÃO E TESTE LOCAL DE VISÃO E TELEMETRIA (SQLITE)")
    print("=" * 60)

    config = load_experiment_config(config_path)
    sim_cfg = config["simulation"]
    run_ctx = collect_run_context(prefer_gpu=bool(config.get("ocr_gpu", False)))

    db = DatabaseManager(sim_cfg["db_path"])
    db.initialize()
    catalog_path = Path(config.get("tracks_catalog_path", "configs/tracks_catalog.json"))
    if catalog_path.exists():
        from src.persistence.migrations.sync_tracks import sync_catalog_to_sqlite

        sync_catalog_to_sqlite(catalog_path, sim_cfg["db_path"])
    runs_repo = ExperimentRunRepository(db)
    telemetry_repo = TelemetryRepository(db)
    dataset_repo = DatasetRepository(db)
    track_repo = TrackRepository(db)
    car_repo = CarRepository(db)
    difficulty_repo = DifficultyProfileRepository(db)
    active_difficulty_id = difficulty_repo.sync_active_from_config(config.get("difficulty"))
    track_matcher = TrackMatcher(
        track_repo,
        fuzzy_threshold=float(config.get("track_match_threshold", 0.78)),
    )

    mock_capture = MockCaptureService()
    detector_service = OpenCVRaceDetector(
        template_path=config.get("template_path"),
        threshold=float(config.get("detection_threshold", 0.55)),
    )
    ocr_service, model_name, device_override = _build_ocr_provider(config)
    preprocessor = OpenCVImagePreprocessor()
    parser = ForzaTelemetryParser(
        target_player=config.get("target_player", "CarlinCarlinhus"),
        aliases=config.get("target_player_aliases", ["carlin", "carlinhus"]),
    )
    storage = ArtifactStorage(".")

    start_mono = time.monotonic()
    run_id = runs_repo.start_run(
        experiment_name=config.get("experiment_name", "forza_telemetry"),
        mode="simulation",
        model_name=model_name,
        config=config,
        device=device_override or run_ctx["device"],
        seed=run_ctx["seed"],
        git_commit=run_ctx["git_commit"],
    )

    pipeline = ForzaTelemetryPipeline(
        run_id=run_id,
        source_type="simulation",
        capture_service=mock_capture,
        detector_service=detector_service,
        preprocessor=preprocessor,
        ocr_service=ocr_service,
        parser=parser,
        storage=storage,
        telemetry_repo=telemetry_repo,
        dataset_repo=dataset_repo,
        track_repo=track_repo,
        track_matcher=track_matcher,
        update_track_progress=False,
        captures_dir=sim_cfg["captures_dir"],
        dataset_dir=sim_cfg["dataset_dir"],
        dataset_name=sim_cfg["dataset_name"],
        save_dataset=bool(sim_cfg.get("save_dataset", True)),
        debug_dir=config.get("debug_dir", "artifacts/debug"),
        save_debug_images=bool(config.get("save_debug_images", True)),
        stabilization_seconds=0.0,
        use_extraction_graph=bool(config.get("use_extraction_graph", True)),
        table_height_multiplier=float(config.get("table_height_multiplier", 14.2)),
        max_extraction_retries=1,
        difficulty_profile_id=active_difficulty_id,
        car_repo=car_repo,
    )

    input_dir = Path(sim_cfg.get("input_images_dir", "images/final_race"))
    image_paths = sorted(input_dir.rglob("*.png"))
    if not image_paths:
        print(f"[Erro] Nenhuma imagem de teste encontrada em '{input_dir.as_posix()}'!")
        runs_repo.finish_run(run_id, status="failed", duration_seconds=time.monotonic() - start_mono, notes="No images found")
        db.close()
        return run_id

    print(f"\n[Info] Run ID: {run_id} | Banco Simulação: {sim_cfg['db_path']}")
    print(f"[Info] Encontradas {len(image_paths)} imagens para simulação.")
    print("-" * 60)

    scores: list[float] = []
    valid_records = 0

    for img_path in image_paths:
        print(f"\n[*] Analisando imagem: {img_path.as_posix()}")
        frame = cv2.imread(str(img_path))
        if frame is None:
            print(f"  [Erro] Não foi possível ler a imagem: {img_path}")
            continue

        h, w, _ = frame.shape
        print(f"  Dimensões da imagem: {w}x{h} px")

        _, score, _, _ = detector_service.detect_by_template(frame)
        scores.append(score)

        mock_capture.set_frame(frame)
        is_triggered = pipeline.execute_step(frame)

        if not is_triggered:
            print(f"  [Ignorado] Tela normal ou sem tempo válido (Match: {score:.4f} | Limiar: {detector_service.threshold})")
        else:
            valid_records += 1
            print("  [Sucesso] Processado OCR e telemetria gravada no SQLite de simulação.")

        detector_service.is_active = False
        detector_service.last_trigger_time = 0.0

    duration = time.monotonic() - start_mono
    avg_score = sum(scores) / len(scores) if scores else 0.0
    runs_repo.record_metric(run_id, "images_total", len(image_paths))
    runs_repo.record_metric(run_id, "valid_records_saved", valid_records)
    runs_repo.record_metric(run_id, "avg_match_score", avg_score)
    runs_repo.finish_run(run_id, status="completed", duration_seconds=duration)
    db.close()

    print("\n" + "=" * 60)
    print("          SIMULAÇÃO CONCLUÍDA")
    print(f"  Run ID: {run_id} | Registros válidos: {valid_records}/{len(image_paths)}")
    print(f"  Banco SQLite de simulação: '{sim_cfg['db_path']}'")
    print("=" * 60)
    return run_id
