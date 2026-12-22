"""Unit tests for the SQLite persistence layer (Stage 1)."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.persistence import (
    SCHEMA_VERSION,
    DatabaseManager,
    DatasetRepository,
    ExperimentRunRepository,
    TelemetryRepository,
)


class TestSQLitePersistence(unittest.TestCase):
    def setUp(self) -> None:
        self.db = DatabaseManager(":memory:")
        self.db.initialize()
        self.runs = ExperimentRunRepository(self.db)
        self.telemetry = TelemetryRepository(self.db)
        self.dataset = DatasetRepository(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_initialize_is_idempotent_and_tracks_schema_version(self) -> None:
        self.assertEqual(self.db.get_schema_version(), SCHEMA_VERSION)
        second_version = self.db.initialize()
        self.assertEqual(second_version, SCHEMA_VERSION)
        integrity = self.db.check_integrity()
        self.assertTrue(integrity["ok"])

    def test_foreign_key_constraint_is_enforced(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.telemetry.insert_record(
                run_id=9999,
                source_type="live",
                captured_at="2026-06-25 22:04:52",
                track_name="Trilha de Kinkaku-ji",
                player_name="CarlinCarlinhus",
                car_name="Mit. Evo. TME",
            )

    def test_transaction_rolls_back_on_exception(self) -> None:
        run_id = self.runs.start_run(
            experiment_name="forza_telemetry",
            mode="live",
            config={"threshold": 0.55},
        )
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO run_metrics (run_id, metric_name, metric_value, recorded_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (run_id, "avg_match_score", 0.88, "2026-06-25 22:00:00"),
                )
                raise RuntimeError("Simulated failure")

        self.assertEqual(self.runs.get_metrics(run_id), [])

    def test_experiment_run_lifecycle_and_metrics(self) -> None:
        run_id = self.runs.start_run(
            experiment_name="forza_telemetry",
            mode="simulation",
            model_name="template_matching+easyocr",
            config={"detection_threshold": 0.55, "ocr_provider": "easyocr"},
            device="cpu",
            seed=42,
            git_commit="88b7e53",
        )
        self.runs.record_metric(run_id, "frames_processed", 12)
        self.runs.record_metric(run_id, "avg_match_score", 0.79, step=1)
        self.runs.finish_run(run_id, status="completed", duration_seconds=3.45, notes="OK")

        run = self.runs.get_run(run_id)
        self.assertIsNotNone(run)
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["device"], "cpu")
        self.assertEqual(run["seed"], 42)
        self.assertAlmostEqual(run["duration_seconds"], 3.45)
        self.assertEqual(json.loads(run["config_json"])["ocr_provider"], "easyocr")

        metrics = self.runs.get_metrics(run_id)
        self.assertEqual(len(metrics), 2)
        self.assertEqual(metrics[0]["metric_name"], "frames_processed")
        self.assertEqual(metrics[1]["step"], 1)

    def test_telemetry_insert_deduplication_and_invalid_record_preservation(self) -> None:
        run_id = self.runs.start_run("forza_telemetry", "live", {})

        rec_id = self.telemetry.insert_record(
            run_id=run_id,
            source_type="live",
            captured_at="2026-06-25 22:04:52",
            track_name="Trilha de Kinkaku-ji",
            position_raw="03",
            position_int=3,
            player_name="CarlinCarlinhus",
            car_name="Mit. Evo. TME",
            car_class="B",
            pi=574,
            final_time="02.49.87",
            screenshot_path=r"capturas_fim\race_20260625_220452.jpg",
            is_valid=True,
        )
        self.assertIsNotNone(rec_id)

        # Duplicate should be ignored when ignore_duplicates=True
        dup_id = self.telemetry.insert_record(
            run_id=run_id,
            source_type="live",
            captured_at="2026-06-25 22:04:52",
            track_name="Trilha de Kinkaku-ji",
            player_name="CarlinCarlinhus",
            car_name="Mit. Evo. TME",
            screenshot_path="capturas_fim/race_20260625_220452.jpg",
            ignore_duplicates=True,
        )
        self.assertIsNone(dup_id)

        # Preserve historical invalid row without discarding it
        self.telemetry.insert_record(
            run_id=run_id,
            source_type="simulation",
            captured_at="2026-05-25 23:17:59",
            track_name="Jprasanta",
            position_raw="N/A",
            position_int=None,
            player_name="CarlinCarlinhus",
            car_name="Desconhecido",
            car_class=None,
            pi=None,
            final_time="--:--.---",
            screenshot_path="capturas_simuladas/race_20260525_231724.jpg",
            is_valid=False,
            raw_metadata={"missing_image_on_disk": True},
        )

        self.assertEqual(self.telemetry.count_records(), 2)
        self.assertEqual(self.telemetry.count_records(only_valid=True), 1)
        live_rows = self.telemetry.list_records(source_type="live")
        self.assertEqual(live_rows[0]["screenshot_path"], "capturas_fim/race_20260625_220452.jpg")

    def test_dataset_samples_isolation_and_linkage(self) -> None:
        run_id = self.runs.start_run("forza_telemetry", "live", {})
        rec_id = self.telemetry.insert_record(
            run_id=run_id,
            source_type="live",
            captured_at="2026-06-05 00:32:34",
            track_name="Trilha do Aeródromo",
            player_name="CarlinCarlinhus",
            car_name="Toyota Celica 1994",
        )
        sample_id = self.dataset.insert_sample(
            run_id=run_id,
            telemetry_record_id=rec_id,
            dataset_name="forza_end_race",
            captured_at="2026-06-05 00:32:34",
            full_image_path=r"dataset\imagens\race_20260605_003234.png",
            track_roi_path=r"dataset\rois_pista\track_20260605_003234.png",
            table_roi_path=r"dataset\rois_tabela\table_20260605_003234.png",
            labels={"pista": "Trilha do Aeródromo", "pi": 500},
            split="train",
        )
        self.assertIsNotNone(sample_id)

        # Duplicate sample ignored
        dup_sample = self.dataset.insert_sample(
            run_id=run_id,
            dataset_name="forza_end_race",
            captured_at="2026-06-05 00:32:34",
            full_image_path="dataset/imagens/race_20260605_003234.png",
            labels={"pista": "Trilha do Aeródromo"},
            ignore_duplicates=True,
        )
        self.assertIsNone(dup_sample)

        samples = self.dataset.list_samples(dataset_name="forza_end_race", split="train")
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["telemetry_record_id"], rec_id)
        self.assertEqual(samples[0]["full_image_path"], "dataset/imagens/race_20260605_003234.png")

    def test_file_backed_database_creates_parent_dirs_and_passes_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "nested" / "cv_lab.sqlite"
            file_db = DatabaseManager(db_path)
            version = file_db.initialize()
            self.assertEqual(version, SCHEMA_VERSION)
            self.assertTrue(db_path.exists())
            self.assertTrue(file_db.check_integrity()["ok"])


if __name__ == "__main__":
    unittest.main()
