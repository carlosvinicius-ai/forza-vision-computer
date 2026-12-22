"""Safe, idempotent migration of legacy CSV telemetry and labels.json to SQLite."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.persistence import (
    DatabaseManager,
    DatasetRepository,
    ExperimentRunRepository,
    TelemetryRepository,
)

INVALID_TIMES = {"", "N/A", "--:--.---"}


@dataclass
class MigrationSummary:
    source_file: str
    db_path: str
    total_source_rows: int
    inserted_rows: int
    skipped_duplicates: int
    invalid_rows_preserved: int
    missing_images: int
    class_pi_mismatches: int
    integrity_ok: bool


def infer_class_from_pi(pi_val: int | None) -> str | None:
    """Infer Forza car class from numeric PI according to docs/features.md."""
    if pi_val is None:
        return None
    if 100 <= pi_val <= 500:
        return "D"
    if 501 <= pi_val <= 600:
        return "C"
    if 601 <= pi_val <= 700:
        return "B"
    if 701 <= pi_val <= 800:
        return "A"
    if 801 <= pi_val <= 900:
        return "S1"
    if 901 <= pi_val <= 999:
        return "S2"
    if pi_val > 999:
        return "X"
    return None


def _parse_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.upper() == "N/A":
        return None
    return cleaned


def _parse_optional_int(value: str | None) -> int | None:
    cleaned = _parse_optional_str(value)
    if cleaned is None:
        return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def migrate_csv_to_sqlite(
    csv_path: str | Path,
    db_path: str | Path,
    source_type: str,
    screenshot_dir: str | Path,
    workspace_root: str | Path = ".",
    experiment_name: str = "forza_telemetry",
) -> MigrationSummary:
    """Import a legacy telemetry CSV file into SQLite without modifying the CSV."""
    csv_file = Path(csv_path)
    root = Path(workspace_root)
    screenshot_base = Path(screenshot_dir)

    if not csv_file.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_file}")

    db = DatabaseManager(db_path)
    db.initialize()
    runs_repo = ExperimentRunRepository(db)
    telemetry_repo = TelemetryRepository(db)

    with csv_file.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    run_id = runs_repo.start_run(
        experiment_name=experiment_name,
        mode="csv_migration",
        model_name="legacy_csv_import",
        config={
            "source_csv": csv_file.as_posix(),
            "source_type": source_type,
            "screenshot_dir": screenshot_base.as_posix(),
        },
        device="cpu",
        notes=f"Migration from {csv_file.name}",
    )

    inserted = 0
    skipped = 0
    invalid_count = 0
    missing_images = 0
    class_pi_mismatches = 0

    for row in rows:
        captured_at = (row.get("Data_Hora") or "").strip()
        track_name = (row.get("Pista") or "Desconhecido").strip() or "Desconhecido"
        position_raw = (row.get("Posicao") or "").strip() or None
        player_name = (row.get("Jogador") or "").strip() or "Desconhecido"
        car_name = (row.get("Carro") or "Desconhecido").strip() or "Desconhecido"
        car_class = _parse_optional_str(row.get("Classe"))
        pi_val = _parse_optional_int(row.get("PI"))
        final_time = (row.get("Tempo_Final") or "").strip() or None
        image_filename = (row.get("Imagem_Arquivo") or "").strip()

        metadata: dict[str, Any] = {}

        position_int = _parse_optional_int(position_raw)
        if position_int is not None and not (1 <= position_int <= 12):
            metadata["position_out_of_range"] = position_int
            position_int = None

        is_valid = (final_time or "") not in INVALID_TIMES
        if not is_valid:
            invalid_count += 1
            metadata["invalid_final_time"] = final_time

        inferred_class = infer_class_from_pi(pi_val)
        if car_class and inferred_class and car_class.upper() != inferred_class:
            class_pi_mismatches += 1
            metadata["class_pi_mismatch"] = {
                "csv_class": car_class,
                "inferred_class": inferred_class,
                "pi": pi_val,
            }

        screenshot_rel: str | None = None
        if image_filename:
            rel_candidate = screenshot_base / image_filename
            screenshot_rel = rel_candidate.as_posix()
            disk_candidate = root / rel_candidate if not rel_candidate.is_absolute() else rel_candidate
            if not disk_candidate.exists():
                missing_images += 1
                metadata["missing_image_on_disk"] = True

        rec_id = telemetry_repo.insert_record(
            run_id=run_id,
            source_type=source_type,
            captured_at=captured_at,
            track_name=track_name,
            position_raw=position_raw,
            position_int=position_int,
            player_name=player_name,
            car_name=car_name,
            car_class=car_class.upper() if car_class else None,
            pi=pi_val,
            final_time=final_time,
            screenshot_path=screenshot_rel,
            is_valid=is_valid,
            raw_metadata=metadata or None,
            ignore_duplicates=True,
        )
        if rec_id is None:
            skipped += 1
        else:
            inserted += 1

    runs_repo.record_metric(run_id, "source_rows", len(rows))
    runs_repo.record_metric(run_id, "inserted_rows", inserted)
    runs_repo.record_metric(run_id, "skipped_duplicates", skipped)
    runs_repo.record_metric(run_id, "invalid_rows_preserved", invalid_count)
    runs_repo.record_metric(run_id, "missing_images", missing_images)
    runs_repo.finish_run(run_id, status="completed")

    integrity = db.check_integrity()
    db.close()

    return MigrationSummary(
        source_file=csv_file.as_posix(),
        db_path=str(db_path),
        total_source_rows=len(rows),
        inserted_rows=inserted,
        skipped_duplicates=skipped,
        invalid_rows_preserved=invalid_count,
        missing_images=missing_images,
        class_pi_mismatches=class_pi_mismatches,
        integrity_ok=bool(integrity["ok"]),
    )


def migrate_labels_json_to_sqlite(
    labels_json_path: str | Path,
    db_path: str | Path,
    dataset_name: str = "forza_end_race",
    workspace_root: str | Path = ".",
) -> MigrationSummary:
    """Import dataset/labels.json entries into SQLite dataset_samples."""
    json_file = Path(labels_json_path)
    root = Path(workspace_root)

    if not json_file.exists():
        raise FileNotFoundError(f"labels.json not found: {json_file}")

    db = DatabaseManager(db_path)
    db.initialize()
    runs_repo = ExperimentRunRepository(db)
    dataset_repo = DatasetRepository(db)

    with json_file.open("r", encoding="utf-8") as handle:
        entries = json.load(handle)

    run_id = runs_repo.start_run(
        experiment_name="forza_telemetry",
        mode="dataset_migration",
        model_name="legacy_labels_json_import",
        config={"source_json": json_file.as_posix(), "dataset_name": dataset_name},
        device="cpu",
        notes=f"Migration from {json_file.name}",
    )

    inserted = 0
    skipped = 0
    missing_images = 0

    for entry in entries:
        captured_at = (entry.get("timestamp") or "").strip()
        full_img = (entry.get("imagem_completa") or "").strip().replace("\\", "/")
        track_roi = (entry.get("roi_pista") or "").strip().replace("\\", "/") or None
        table_roi = (entry.get("roi_tabela") or "").strip().replace("\\", "/") or None
        labels = entry.get("telemetria") or {}

        for rel_path in (full_img, track_roi, table_roi):
            if rel_path and not (root / rel_path).exists():
                missing_images += 1

        sample_id = dataset_repo.insert_sample(
            run_id=run_id,
            dataset_name=dataset_name,
            captured_at=captured_at,
            full_image_path=full_img,
            track_roi_path=track_roi,
            table_roi_path=table_roi,
            labels=labels,
            split="unassigned",
            ignore_duplicates=True,
        )
        if sample_id is None:
            skipped += 1
        else:
            inserted += 1

    runs_repo.record_metric(run_id, "source_samples", len(entries))
    runs_repo.record_metric(run_id, "inserted_samples", inserted)
    runs_repo.record_metric(run_id, "skipped_duplicates", skipped)
    runs_repo.finish_run(run_id, status="completed")

    integrity = db.check_integrity()
    db.close()

    return MigrationSummary(
        source_file=json_file.as_posix(),
        db_path=str(db_path),
        total_source_rows=len(entries),
        inserted_rows=inserted,
        skipped_duplicates=skipped,
        invalid_rows_preserved=0,
        missing_images=missing_images,
        class_pi_mismatches=0,
        integrity_ok=bool(integrity["ok"]),
    )


def run_full_migration(workspace_root: str | Path = ".") -> dict[str, MigrationSummary]:
    """Run the full migration separating live data from simulation data."""
    root = Path(workspace_root)
    live_db = root / "artifacts" / "db" / "cv_lab.sqlite"
    sim_db = root / "artifacts" / "db" / "cv_lab_simulation.sqlite"

    results: dict[str, MigrationSummary] = {}

    live_csv = root / "telemetria_forza.csv"
    if live_csv.exists():
        results["live_telemetry"] = migrate_csv_to_sqlite(
            csv_path=live_csv,
            db_path=live_db,
            source_type="live",
            screenshot_dir="capturas_fim",
            workspace_root=root,
        )

    labels_json = root / "dataset" / "labels.json"
    if labels_json.exists():
        results["live_dataset"] = migrate_labels_json_to_sqlite(
            labels_json_path=labels_json,
            db_path=live_db,
            dataset_name="forza_end_race",
            workspace_root=root,
        )

    sim_csv = root / "telemetria_simulada.csv"
    if sim_csv.exists():
        results["simulation_telemetry"] = migrate_csv_to_sqlite(
            csv_path=sim_csv,
            db_path=sim_db,
            source_type="simulation",
            screenshot_dir="capturas_simuladas",
            workspace_root=root,
        )

    return results


if __name__ == "__main__":
    summaries = run_full_migration(".")
    for key, summary in summaries.items():
        print(f"\n[{key}]")
        print(f"  Origem: {summary.source_file}")
        print(f"  Destino SQLite: {summary.db_path}")
        print(f"  Linhas origem: {summary.total_source_rows}")
        print(f"  Inseridas: {summary.inserted_rows} | Duplicatas ignoradas: {summary.skipped_duplicates}")
        print(f"  Inválidas preservadas: {summary.invalid_rows_preserved}")
        print(f"  Imagens ausentes em disco: {summary.missing_images}")
        print(f"  Divergências Classe/PI anotadas: {summary.class_pi_mismatches}")
        print(f"  Integridade SQLite: {'OK' if summary.integrity_ok else 'FALHOU'}")
