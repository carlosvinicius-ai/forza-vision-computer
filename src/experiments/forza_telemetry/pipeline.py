"""Modular end-of-race telemetry extraction pipeline backed by SQLite."""

from __future__ import annotations

import time
from typing import Any

from src.core.contracts import Detector, FrameSource, ImagePreprocessor, OCRProvider
from src.core.storage import ArtifactStorage
from src.experiments.forza_telemetry.entities import TelemetryRecord
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser
from src.experiments.forza_telemetry.track_matcher import TrackMatcher
from src.persistence.repositories import DatasetRepository, TelemetryRepository, TrackRepository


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

    @staticmethod
    def _crop_rois(frame: Any, anchor: tuple[int, int, int, int]) -> tuple[Any, Any]:
        """Compute proportional track and leaderboard ROIs relative to the header anchor."""
        x, y, w, h = anchor
        h_frame, w_frame, _ = frame.shape

        x_track = max(0, int(x - w * 0.08))
        y_track = max(0, int(y - h * 2.2))
        w_track = int(w * 0.85)
        h_track = int(h * 2.0)

        x_track = min(x_track, w_frame - 1)
        y_track = min(y_track, h_frame - 1)
        w_track = min(w_track, w_frame - x_track)
        h_track = min(h_track, h_frame - y_track)
        track_roi = frame[y_track : y_track + h_track, x_track : x_track + w_track]

        x_table = max(0, int(x - w * 0.12))
        y_table = int(y + h * 0.9)
        w_table = int(w * 1.25)
        h_table = int(h * 13.0)

        x_table = min(x_table, w_frame - 1)
        y_table = min(y_table, h_frame - 1)
        w_table = min(w_table, w_frame - x_table)
        h_table = min(h_table, h_frame - y_table)
        table_roi = frame[y_table : y_table + h_table, x_table : x_table + w_table]

        return track_roi, table_roi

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

        _, _, max_loc, t_shape = self.detector_service.detect_by_template(fresh_frame)
        if max_loc is not None and t_shape is not None:
            active_anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])
        else:
            active_anchor = anchor

        track_roi, table_roi = self._crop_rois(fresh_frame, active_anchor)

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
        record = TelemetryRecord(
            pista=telemetry_data["pista"],
            posicao=telemetry_data["posicao"],
            jogador=telemetry_data["jogador"],
            carro=telemetry_data["carro"],
            classe=telemetry_data["classe"],
            pi=telemetry_data["pi"],
            tempo=telemetry_data["tempo"],
            screenshot_path=screenshot_path,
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
