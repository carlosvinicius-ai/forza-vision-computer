"""Schema v4 migration backfill: sync cars catalog, recover circuit best_lap_time & laps_count."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.experiments.forza_telemetry.parser import (  # noqa: E402
    estimate_laps_count,
    is_circuit_track_name,
    parse_time_str_to_seconds,
)
from src.models.ocr import RapidOCRProvider  # noqa: E402
from src.persistence import CarRepository, DatabaseManager, TelemetryRepository  # noqa: E402
from src.persistence.analytics import TelemetryAnalyticsRepository  # noqa: E402

TIME_RE = re.compile(r"(\d{1,2}[:\.]\d{2}[\.,]\d{3}|\d{1,2}[:\.]\d{2}[\.,]\d{2})")


def _extract_best_lap_from_full_frame(ocr: RapidOCRProvider, frame, target_final_time: str | None) -> str | None:
    """Locate the player's row in the full screenshot and pick the paired best lap time."""
    texts = ocr.extract_text(frame)
    # Only lap-based screens contain the "Melhor Volta" header
    joined_low = " ".join(texts).lower().replace(" ", "")
    if "melhorvolta" not in joined_low:
        return None

    target_s = parse_time_str_to_seconds(target_final_time)
    times_found: list[str] = []
    for line in texts:
        for raw_t in TIME_RE.findall(line):
            times_found.append(raw_t.replace(",", "."))

    # Strategy 1: find exact/nearest final time and read the immediately preceding time as best lap
    if target_s is not None:
        best_idx = -1
        best_diff = 999.0
        for idx, t in enumerate(times_found):
            sec = parse_time_str_to_seconds(t)
            if sec is None:
                continue
            diff = abs(sec - target_s)
            if diff < best_diff:
                best_diff = diff
                best_idx = idx
        if best_idx > 0 and best_diff <= 1.5:
            candidate = times_found[best_idx - 1]
            cand_s = parse_time_str_to_seconds(candidate)
            if cand_s and target_s >= cand_s * 1.75:
                return candidate

    # Strategy 2: locate player alias and take first two times after it
    player_idx = -1
    for i, line in enumerate(texts):
        low = line.lower()
        if "carlin" in low:
            player_idx = i
            break
    if player_idx != -1:
        after_times: list[str] = []
        for line in texts[player_idx : player_idx + 10]:
            for raw_t in TIME_RE.findall(line):
                after_times.append(raw_t.replace(",", "."))
                if len(after_times) >= 2:
                    break
            if len(after_times) >= 2:
                break
        if len(after_times) >= 2:
            s0 = parse_time_str_to_seconds(after_times[0])
            s1 = parse_time_str_to_seconds(after_times[1])
            if s0 and s1 and s1 >= s0 * 1.75:
                return after_times[0]

    return None


def run_backfill(db_path: str | Path = "artifacts/db/cv_lab.sqlite", workspace_root: str | Path = ".") -> None:
    root = Path(workspace_root)
    db = DatabaseManager(db_path)
    version = db.initialize()
    car_repo = CarRepository(db)
    tel_repo = TelemetryRepository(db)

    linked_cars = car_repo.sync_from_telemetry_records()
    print(f"[Schema v{version}] Carros sincronizados em `cars`: {linked_cars} corridas vinculadas.")

    # Auto-check any remaining compact duplicates
    cars = car_repo.list_cars()
    print(f"Total de carros canônicos na Garagem: {len(cars)}")

    with db.transaction() as conn:
        races = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.id, r.track_name, t.name AS canonical_track, t.distance_km,
                       r.final_time, r.best_lap_time, r.laps_count, r.screenshot_path
                FROM telemetry_records r
                LEFT JOIN tracks t ON t.id = r.track_id
                ORDER BY r.id ASC
                """
            ).fetchall()
        ]

    ocr: RapidOCRProvider | None = None
    updated_circuits = 0
    updated_sprints = 0
    missing_lap: list[tuple[int, str]] = []

    for race in races:
        rid = int(race["id"])
        track_label = race.get("canonical_track") or race.get("track_name") or ""
        is_circ = is_circuit_track_name(track_label)

        if race.get("laps_count") is not None:
            continue

        if not is_circ:
            tel_repo.update_record(rid, {"laps_count": 1})
            updated_sprints += 1
            continue

        sp = race.get("screenshot_path")
        img_path = (root / sp) if sp else None
        if img_path is None or not img_path.exists():
            missing_lap.append((rid, f"{track_label} (sem screenshot em disco)"))
            continue

        if ocr is None:
            ocr = RapidOCRProvider()
        frame = cv2.imread(str(img_path))
        if frame is None:
            missing_lap.append((rid, f"{track_label} (falha ao ler imagem)"))
            continue

        best_lap = _extract_best_lap_from_full_frame(ocr, frame, race.get("final_time"))
        if best_lap:
            laps = estimate_laps_count(race.get("final_time"), best_lap, track_label)
            tel_repo.update_record(rid, {"best_lap_time": best_lap, "laps_count": laps})
            updated_circuits += 1
            print(
                f"  [OK] #{rid} {track_label} | final={race['final_time']} | "
                f"melhor_volta={best_lap} | voltas={laps}"
            )
        else:
            missing_lap.append((rid, f"{track_label} (melhor volta não identificada)"))

    print(f"\nResumo: {updated_circuits} circuitos atualizados | {updated_sprints} sprints marcados (1v)")
    if missing_lap:
        print(f"Circuitos pendentes para revisão manual ({len(missing_lap)}):")
        for rid, msg in missing_lap:
            print(f"  - #{rid}: {msg}")

    analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
    enriched = analytics.list_races_enriched(limit=200)
    print("\nAmostra de velocidades recalculadas (circuitos):")
    for r in enriched:
        if r.get("is_circuit") and r.get("avg_speed_kmh") is not None:
            print(
                f"  #{r['id']} {r.get('canonical_track_name') or r['track_name']} | "
                f"{r.get('laps_count')}v | dist={r.get('total_distance_km')}km | "
                f"tempo={r.get('final_time')} | vel={r.get('avg_speed_kmh')} km/h"
            )

    print("\nIntegridade SQLite:", db.check_integrity())
    db.close()


if __name__ == "__main__":
    run_backfill(workspace_root=ROOT)
