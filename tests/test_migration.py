"""Unit tests for safe, idempotent CSV and labels.json migration (Stage 2)."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from src.persistence import DatabaseManager, DatasetRepository, TelemetryRepository
from src.persistence.migrations.csv_to_sqlite import (
    migrate_csv_to_sqlite,
    migrate_labels_json_to_sqlite,
)


class TestCSVToSQLiteMigration(unittest.TestCase):
    def test_csv_migration_preserves_anomalies_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            captures_dir = root / "capturas_fim"
            captures_dir.mkdir()
            (captures_dir / "race_1.jpg").write_bytes(b"fake-jpg")

            csv_path = root / "telemetria.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Data_Hora", "Pista", "Posicao", "Jogador",
                    "Carro", "Classe", "PI", "Tempo_Final", "Imagem_Arquivo",
                ])
                # Normal row with class/PI mismatch (B vs 529 -> C)
                writer.writerow([
                    "2026-06-05 10:34:12", "Subida de Matsumi", "01", "CarlinCarlinhus",
                    "Toyota Supra 1998", "B", "529", "03.15.82", "race_1.jpg",
                ])
                # Invalid time + missing image + out-of-range position
                writer.writerow([
                    "2026-05-25 23:17:59", "Jprasanta", "13", "CarlinCarlinhus",
                    "Desconhecido", "N/A", "N/A", "--:--.---", "missing.jpg",
                ])

            db_path = root / "artifacts" / "db" / "test.sqlite"
            first = migrate_csv_to_sqlite(
                csv_path=csv_path,
                db_path=db_path,
                source_type="live",
                screenshot_dir="capturas_fim",
                workspace_root=root,
            )
            self.assertTrue(first.integrity_ok)
            self.assertEqual(first.total_source_rows, 2)
            self.assertEqual(first.inserted_rows, 2)
            self.assertEqual(first.skipped_duplicates, 0)
            self.assertEqual(first.invalid_rows_preserved, 1)
            self.assertEqual(first.missing_images, 1)
            self.assertEqual(first.class_pi_mismatches, 1)

            # Re-run must be idempotent
            second = migrate_csv_to_sqlite(
                csv_path=csv_path,
                db_path=db_path,
                source_type="live",
                screenshot_dir="capturas_fim",
                workspace_root=root,
            )
            self.assertEqual(second.inserted_rows, 0)
            self.assertEqual(second.skipped_duplicates, 2)

            db = DatabaseManager(db_path)
            repo = TelemetryRepository(db)
            rows = repo.list_records()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["position_int"], 1)
            self.assertEqual(rows[0]["is_valid"], 1)
            self.assertEqual(rows[1]["position_raw"], "13")
            self.assertIsNone(rows[1]["position_int"])
            self.assertEqual(rows[1]["is_valid"], 0)
            meta = json.loads(rows[1]["raw_metadata_json"])
            self.assertTrue(meta["missing_image_on_disk"])
            self.assertEqual(meta["position_out_of_range"], 13)

    def test_labels_json_migration_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dataset" / "imagens").mkdir(parents=True)
            (root / "dataset" / "imagens" / "race_1.png").write_bytes(b"png")
            labels_path = root / "dataset" / "labels.json"
            labels_path.write_text(
                json.dumps([
                    {
                        "timestamp": "2026-06-05 00:32:34",
                        "imagem_completa": "dataset/imagens/race_1.png",
                        "roi_pista": "dataset/rois_pista/track_1.png",
                        "roi_tabela": "dataset/rois_tabela/table_1.png",
                        "telemetria": {"pista": "Trilha do Aeródromo", "pi": "500"},
                    }
                ]),
                encoding="utf-8",
            )

            db_path = root / "artifacts" / "db" / "test.sqlite"
            first = migrate_labels_json_to_sqlite(labels_path, db_path, workspace_root=root)
            self.assertTrue(first.integrity_ok)
            self.assertEqual(first.inserted_rows, 1)
            self.assertEqual(first.missing_images, 2)

            second = migrate_labels_json_to_sqlite(labels_path, db_path, workspace_root=root)
            self.assertEqual(second.inserted_rows, 0)
            self.assertEqual(second.skipped_duplicates, 1)

            db = DatabaseManager(db_path)
            repo = DatasetRepository(db)
            self.assertEqual(repo.count_samples("forza_end_race"), 1)


if __name__ == "__main__":
    unittest.main()
