"""Modular end-of-race telemetry extraction pipeline backed by SQLite."""

from __future__ import annotations

import time
from typing import Any

from src.core.contracts import Detector, FrameSource, ImagePreprocessor, OCRProvider
from src.core.storage import ArtifactStorage
from src.experiments.forza_telemetry.entities import TelemetryRecord
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser, estimate_laps_count
from src.experiments.forza_telemetry.track_matcher import TrackMatcher
from src.models.detectors.player_row_detector import PlayerRowDetector
from src.persistence.repositories import (
    CarRepository,
    DatasetRepository,
    TelemetryRepository,
    TrackRepository,
)

DEFAULT_TABLE_HEIGHT_MULTIPLIER = 14.2


class ForzaTelemetryPipeline:
    """Orchestrates detection, ROI cropping, preprocessing, OCR, parsing, and SQLite persistence."""

    def __init__(
        self,
        run_id: int,
        source_type: str,
        capture_service: FrameSource,
        detector_service: Detector,
        preprocessor: ImagePreprocessor,
        ocr_service: OCRProvider,
        parser: ForzaTelemetryParser,
        storage: ArtifactStorage,
        telemetry_repo: TelemetryRepository,
        dataset_repo: DatasetRepository,
        track_repo: TrackRepository | None = None,
        track_matcher: TrackMatcher | None = None,
        update_track_progress: bool = False,
        captures_dir: str = "images/captures/live",
        dataset_dir: str = "dataset",
        dataset_name: str = "forza_end_race",
        save_dataset: bool = True,
        debug_dir: str = "artifacts/debug",
        save_debug_images: bool = True,
        stabilization_seconds: float = 2.0,
        use_extraction_graph: bool = False,
        table_height_multiplier: float = DEFAULT_TABLE_HEIGHT_MULTIPLIER,
        max_extraction_retries: int = 0,
        player_row_detector: PlayerRowDetector | None = None,
        difficulty_profile_id: int | None = None,
        car_repo: CarRepository | None = None,
    ) -> None:
        self.run_id = run_id
        self.source_type = source_type
        self.capture_service = capture_service
        self.detector_service = detector_service
        self.preprocessor = preprocessor
        self.ocr_service = ocr_service
        self.parser = parser
        self.storage = storage
        self.telemetry_repo = telemetry_repo
        self.dataset_repo = dataset_repo
        self.track_repo = track_repo
        self.track_matcher = track_matcher
        self.update_track_progress = update_track_progress
        self.captures_dir = captures_dir
        self.dataset_dir = dataset_dir
        self.dataset_name = dataset_name
        self.save_dataset = save_dataset
        self.debug_dir = debug_dir
        self.save_debug_images = save_debug_images
        self.stabilization_seconds = stabilization_seconds
        self.use_extraction_graph = use_extraction_graph
        self.table_height_multiplier = table_height_multiplier
        self.max_extraction_retries = max_extraction_retries
        self.player_row_detector = player_row_detector
        self.difficulty_profile_id = difficulty_profile_id
        self.car_repo = car_repo

        self.extraction_graph: Any = None
        if self.use_extraction_graph:
            from src.experiments.forza_agent_graph.graph import ForzaExtractionGraph

            self.extraction_graph = ForzaExtractionGraph(
                detector_service=self.detector_service,
                ocr_service=self.ocr_service,
                preprocessor=self.preprocessor,
                parser=self.parser,
                player_row_detector=self.player_row_detector or PlayerRowDetector(),
                track_matcher=self.track_matcher,
                table_height_multiplier=self.table_height_multiplier,
                max_retries=self.max_extraction_retries,
            )

    @staticmethod
    def _crop_rois(
        frame: Any,
        anchor: tuple[int, int, int, int],
        table_height_multiplier: float = DEFAULT_TABLE_HEIGHT_MULTIPLIER,
    ) -> tuple[Any, Any]:
        """Compute proportional track and leaderboard ROIs relative to the header anchor."""
        from src.experiments.forza_agent_graph.graph import ForzaExtractionGraph

        rois = ForzaExtractionGraph.compute_rois(
            frame,
            anchor,
            table_height_multiplier=table_height_multiplier,
        )
        xt, yt, wt, ht = rois.track_roi
        xtab, ytab, wtab, htab = rois.table_roi
        return (
            frame[yt : yt + ht, xt : xt + wt],
            frame[ytab : ytab + htab, xtab : xtab + wtab],
        )

    def execute_step(self, frame: Any) -> bool:
        """Process a single frame; returns True if valid telemetry was extracted and persisted."""
        should_trigger_ocr, anchor = self.detector_service.process_frame(frame)
        if not should_trigger_ocr or anchor is None:
            return False

        if self.stabilization_seconds > 0:
            print(f"\n[Estabilização] Aguardando {self.stabilization_seconds:.1f} segundos para estabilização da tela...")
            time.sleep(self.stabilization_seconds)

        fresh_frame = self.capture_service.capture()
        if fresh_frame is None:
            print("[Aviso] Não foi possível capturar frame limpo após estabilização.")
            self.detector_service.report_ocr_status(success=False)
            return False

        if self.extraction_graph is not None:
            graph_result = self.extraction_graph.run(fresh_frame, anchor_override=anchor)
            if self.save_debug_images and graph_result.track_bin is not None and graph_result.table_bin is not None:
                self.storage.save_debug_images(
                    {
                        "temp_track_bin.png": graph_result.track_bin,
                        "temp_table_bin.png": graph_result.table_bin,
                    },
                    debug_dir=self.debug_dir,
                )
            print(
                f"[Grafo] Concluído em {graph_result.total_duration_ms:.1f} ms | "
                f"Tentativas: {graph_result.attempts} | Fallback: {graph_result.used_fallback}"
            )
            telemetry_data = graph_result.telemetry_data
            track_roi = graph_result.track_crop
            table_roi = graph_result.table_crop
            tempo_valido = graph_result.is_valid
        else:
            _, _, max_loc, t_shape = self.detector_service.detect_by_template(fresh_frame)
            if max_loc is not None and t_shape is not None:
                active_anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])
            else:
                active_anchor = anchor

            track_roi, table_roi = self._crop_rois(
                fresh_frame,
                active_anchor,
                table_height_multiplier=self.table_height_multiplier,
            )

            track_bin = self.preprocessor.preprocess(track_roi)
            table_bin = self.preprocessor.preprocess(table_roi)

            if self.save_debug_images:
                self.storage.save_debug_images(
                    {"temp_track_bin.png": track_bin, "temp_table_bin.png": table_bin},
                    debug_dir=self.debug_dir,
                )

            print("[OCR] Extraindo texto da Pista...")
            track_texts = self.ocr_service.extract_text(track_bin)

            print("[OCR] Extraindo texto da Tabela de Classificação...")
            table_texts = self.ocr_service.extract_text(table_bin)
            print(f"[OCR] Sucesso! Linhas lidas: {len(track_texts) + len(table_texts)}")

            telemetry_data = self.parser.parse(track_texts, table_texts)
            tempo_valido = telemetry_data.get("tempo") not in (None, "N/A", "--:--.---", "")

        if not tempo_valido:
            print(f"[Aviso] Telemetria sem tempo válido (Tempo lido: {telemetry_data.get('tempo')}). Recusando registro.")
            self.detector_service.report_ocr_status(success=False)
            return False

        screenshot_path = self.storage.save_capture(fresh_frame, captures_dir=self.captures_dir)
        best_lap_val = (telemetry_data.get("melhor_volta") or "").strip() or None
        record = TelemetryRecord(
            pista=telemetry_data["pista"],
            posicao=telemetry_data["posicao"],
            jogador=telemetry_data["jogador"],
            carro=telemetry_data["carro"],
            classe=telemetry_data["classe"],
            pi=telemetry_data["pi"],
            tempo=telemetry_data["tempo"],
            screenshot_path=screenshot_path,
            melhor_volta=best_lap_val,
        )

        track_id: int | None = None
        track_confidence: float | None = None
        needs_track_review = False
        canonical_track_name: str | None = None

        if self.track_matcher is not None:
            match = self.track_matcher.match(record.pista)
            if match.matched and match.track_id is not None:
                track_id = match.track_id
                track_confidence = match.confidence
                canonical_track_name = match.canonical_name
            else:
                needs_track_review = True
                track_confidence = match.confidence if match.confidence > 0 else None

        laps_count = estimate_laps_count(
            final_time=record.tempo,
            best_lap_time=best_lap_val,
            track_name=canonical_track_name or record.pista,
        )
        record.voltas = laps_count

        car_id: int | None = None
        if self.car_repo is not None:
            car_id = self.car_repo.resolve_or_create_car(
                record.carro,
                car_class=record.normalized_class(),
                pi=record.pi_int(),
            )

        record_id = self.telemetry_repo.insert_record(
            run_id=self.run_id,
            source_type=self.source_type,
            captured_at=record.data_hora,
            track_name=record.pista,
            position_raw=record.posicao,
            position_int=record.position_int(),
            player_name=record.jogador,
            car_name=record.carro,
            car_class=record.normalized_class(),
            pi=record.pi_int(),
            final_time=record.tempo,
            screenshot_path=record.screenshot_path,
            is_valid=True,
            track_id=track_id,
            track_match_confidence=track_confidence,
            needs_track_review=needs_track_review,
            difficulty_profile_id=self.difficulty_profile_id,
            best_lap_time=best_lap_val,
            laps_count=laps_count,
            car_id=car_id,
        )

        if track_id is not None and self.track_repo is not None and self.update_track_progress:
            self.track_repo.mark_progress(
                track_id=track_id,
                completed=True,
                won=(record.position_int() == 1),
            )

        print(f"[SQLite] Telemetria registrada com sucesso (id={record_id}, run_id={self.run_id})!")
        if canonical_track_name:
            print(f"  Pista: {canonical_track_name} (OCR: '{record.pista}' | conf: {track_confidence:.2f})")
        elif needs_track_review:
            print(f"  [Pista Pendente] '{record.pista}' não encontrada no catálogo. Use o CLI de pistas para cadastrar/vincular.")
        else:
            print(f"  Pista: {record.pista}")
        print(f"  Posição: {record.posicao} | Jogador: {record.jogador}")
        print(f"  Carro: {record.carro} | Classe: {record.classe} | PI: {record.pi}")
        print(f"  Tempo: {record.tempo}")

        if self.save_dataset:
            ds_paths = self.storage.save_dataset_images(
                fresh_frame,
                track_roi,
                table_roi,
                dataset_dir=self.dataset_dir,
            )
            self.dataset_repo.insert_sample(
                run_id=self.run_id,
                telemetry_record_id=record_id,
                dataset_name=self.dataset_name,
                captured_at=record.data_hora,
                full_image_path=ds_paths["full_image_path"],
                track_roi_path=ds_paths["track_roi_path"],
                table_roi_path=ds_paths["table_roi_path"],
                labels=record.to_dict(),
                split="unassigned",
            )

        self.detector_service.report_ocr_status(success=True)
        return True
