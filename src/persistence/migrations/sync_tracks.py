"""Sync configs/tracks_catalog.json to SQLite and backfill existing telemetry records."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.experiments.forza_telemetry.track_matcher import (
    TrackMatcher,
    normalize_track_text,
    slugify_track_name,
)
from src.persistence import DatabaseManager, TelemetryRepository, TrackRepository


@dataclass
class BackfillSummary:
    db_path: str
    tracks_synced: int
    aliases_added: int
    records_total: int
    records_matched: int
    records_pending_review: int
    integrity_ok: bool


def sync_catalog_to_sqlite(
    catalog_path: str | Path,
    db_path: str | Path,
) -> tuple[int, int]:
    """Idempotently upsert all tracks and aliases from JSON catalog into SQLite."""
    catalog_file = Path(catalog_path)
    if not catalog_file.exists():
        raise FileNotFoundError(f"Tracks catalog not found: {catalog_file}")

    with catalog_file.open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    db = DatabaseManager(db_path)
    db.initialize()
    track_repo = TrackRepository(db)

    tracks_count = 0
    aliases_added = 0

    for item in data.get("tracks", []):
        name = item["name"].strip()
        slug = (item.get("slug") or slugify_track_name(name)).strip()
        track_id = track_repo.upsert_track(
            slug=slug,
            name=name,
            race_type=item.get("race_type"),
            wristband=item.get("wristband"),
            distance_km=item.get("distance_km"),
            layout_image_path=item.get("layout_image_path"),
            is_unlocked=bool(item.get("is_unlocked", True)),
            completed=bool(item.get("completed", False)),
            won=bool(item.get("won", False)),
        )
        tracks_count += 1

        for alias in item.get("aliases", []):
            norm = normalize_track_text(alias)
            if norm and track_repo.add_alias(track_id, norm, alias, source="catalog") is not None:
                aliases_added += 1

    db.close()
    return tracks_count, aliases_added


def backfill_telemetry_tracks(
    db_path: str | Path,
    fuzzy_threshold: float = 0.78,
    update_progress: bool = True,
) -> tuple[int, int, int, bool]:
    """Link existing telemetry_records to canonical tracks and flag unrecognized ones."""
    db = DatabaseManager(db_path)
    db.initialize()
    track_repo = TrackRepository(db)
    telemetry_repo = TelemetryRepository(db)
    matcher = TrackMatcher(track_repo, fuzzy_threshold=fuzzy_threshold)

    records = telemetry_repo.list_records()
    matched_count = 0
    pending_count = 0

    for rec in records:
        result = matcher.match(rec["track_name"])
        if result.matched and result.track_id is not None:
            telemetry_repo.update_track_match(
                record_id=int(rec["id"]),
                track_id=result.track_id,
                confidence=result.confidence,
                needs_track_review=False,
            )
            matched_count += 1
            if update_progress and rec["is_valid"] == 1:
                won = rec["position_int"] == 1
                track_repo.mark_progress(result.track_id, completed=True, won=won)
        else:
            telemetry_repo.update_track_match(
                record_id=int(rec["id"]),
                track_id=None,
                confidence=result.confidence if result.confidence > 0 else None,
                needs_track_review=True,
            )
            pending_count += 1

    integrity_ok = bool(db.check_integrity()["ok"])
    db.close()
    return len(records), matched_count, pending_count, integrity_ok


def sync_and_backfill_all(
    workspace_root: str | Path = ".",
    catalog_rel_path: str = "configs/tracks_catalog.json",
) -> list[BackfillSummary]:
    """Sync catalog and run backfill on both live and simulation SQLite databases."""
    root = Path(workspace_root)
    catalog_path = root / catalog_rel_path
    targets = [
        (root / "artifacts" / "db" / "cv_lab.sqlite", True),
        (root / "artifacts" / "db" / "cv_lab_simulation.sqlite", False),
    ]

    summaries: list[BackfillSummary] = []
    for db_path, update_progress in targets:
        if not db_path.exists():
            continue
        tracks_synced, aliases_added = sync_catalog_to_sqlite(catalog_path, db_path)
        total, matched, pending, ok = backfill_telemetry_tracks(
            db_path,
            update_progress=update_progress,
        )
        summaries.append(
            BackfillSummary(
                db_path=db_path.as_posix(),
                tracks_synced=tracks_synced,
                aliases_added=aliases_added,
                records_total=total,
                records_matched=matched,
                records_pending_review=pending,
                integrity_ok=ok,
            )
        )
    return summaries


if __name__ == "__main__":
    for s in sync_and_backfill_all("."):
        print(f"\n[{s.db_path}]")
        print(f"  Pistas sincronizadas: {s.tracks_synced} | Novos aliases: {s.aliases_added}")
        print(f"  Corridas: {s.records_matched}/{s.records_total} vinculadas | Pendentes de revisão: {s.records_pending_review}")
        print(f"  Integridade SQLite: {'OK' if s.integrity_ok else 'FALHOU'}")
