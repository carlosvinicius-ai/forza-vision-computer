"""Centralized SQLite repositories for experiments, telemetry, and datasets."""

from __future__ import annotations

import json
from typing import Any

from src.persistence.database import DatabaseManager, utc_now_iso


def normalize_relative_path(path: str | None) -> str | None:
    """Normalize filesystem paths to portable forward-slash relative strings."""
    if path is None:
        return None
    cleaned = path.strip().replace("\\", "/")
    return cleaned or None


class ExperimentRunRepository:
    """Persists experiment executions and their scalar metrics."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def start_run(
        self,
        experiment_name: str,
        mode: str,
        config: dict[str, Any],
        model_name: str | None = None,
        device: str | None = None,
        seed: int | None = None,
        git_commit: str | None = None,
        notes: str | None = None,
        started_at: str | None = None,
    ) -> int:
        started = started_at or utc_now_iso()
        config_json = json.dumps(config, ensure_ascii=False, sort_keys=True)
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO experiment_runs (
                    experiment_name, mode, model_name, config_json,
                    device, seed, git_commit, status, started_at, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'running', ?, ?)
                """,
                (
                    experiment_name,
                    mode,
                    model_name,
                    config_json,
                    device,
                    seed,
                    git_commit,
                    started,
                    notes,
                ),
            )
            return int(cursor.lastrowid)

    def finish_run(
        self,
        run_id: int,
        status: str = "completed",
        duration_seconds: float | None = None,
        notes: str | None = None,
        finished_at: str | None = None,
    ) -> None:
        finished = finished_at or utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE experiment_runs
                SET status = ?,
                    finished_at = ?,
                    duration_seconds = ?,
                    notes = COALESCE(?, notes)
                WHERE id = ?
                """,
                (status, finished, duration_seconds, notes, run_id),
            )

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM experiment_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_runs(
        self,
        experiment_name: str | None = None,
        mode: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if experiment_name is not None:
            clauses.append("experiment_name = ?")
            params.append(experiment_name)
        if mode is not None:
            clauses.append("mode = ?")
            params.append(mode)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM experiment_runs {where_sql} ORDER BY id ASC",
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def record_metric(
        self,
        run_id: int,
        metric_name: str,
        metric_value: float,
        step: int | None = None,
        recorded_at: str | None = None,
    ) -> int:
        recorded = recorded_at or utc_now_iso()
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO run_metrics (run_id, metric_name, metric_value, step, recorded_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, metric_name, float(metric_value), step, recorded),
            )
            return int(cursor.lastrowid)

    def get_metrics(self, run_id: int) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM run_metrics WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
            return [dict(row) for row in rows]


class TelemetryRepository:
    """Persists Forza race telemetry records in SQLite."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def insert_record(
        self,
        run_id: int,
        source_type: str,
        captured_at: str,
        track_name: str,
        player_name: str,
        car_name: str,
        position_raw: str | None = None,
        position_int: int | None = None,
        car_class: str | None = None,
        pi: int | None = None,
        final_time: str | None = None,
        screenshot_path: str | None = None,
        is_valid: bool = True,
        raw_metadata: dict[str, Any] | None = None,
        ignore_duplicates: bool = False,
        track_id: int | None = None,
        track_match_confidence: float | None = None,
        needs_track_review: bool = False,
    ) -> int | None:
        metadata_json = (
            json.dumps(raw_metadata, ensure_ascii=False, sort_keys=True)
            if raw_metadata is not None
            else None
        )
        normalized_path = normalize_relative_path(screenshot_path)
        insert_verb = "INSERT OR IGNORE" if ignore_duplicates else "INSERT"

        with self.db.transaction() as conn:
            cursor = conn.execute(
                f"""
                {insert_verb} INTO telemetry_records (
                    run_id, source_type, captured_at, track_name,
                    position_raw, position_int, player_name, car_name,
                    car_class, pi, final_time, screenshot_path,
                    is_valid, raw_metadata_json,
                    track_id, track_match_confidence, needs_track_review
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    source_type,
                    captured_at,
                    track_name,
                    position_raw,
                    position_int,
                    player_name,
                    car_name,
                    car_class,
                    pi,
                    final_time,
                    normalized_path,
                    1 if is_valid else 0,
                    metadata_json,
                    track_id,
                    track_match_confidence,
                    1 if needs_track_review else 0,
                ),
            )
            if ignore_duplicates and cursor.rowcount == 0:
                return None
            return int(cursor.lastrowid)

    def update_track_match(
        self,
        record_id: int,
        track_id: int | None,
        confidence: float | None,
        needs_track_review: bool,
    ) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE telemetry_records
                SET track_id = ?,
                    track_match_confidence = ?,
                    needs_track_review = ?
                WHERE id = ?
                """,
                (track_id, confidence, 1 if needs_track_review else 0, record_id),
            )

    def list_pending_track_reviews(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT id, captured_at, source_type, track_name, position_int, car_name, final_time, screenshot_path
                FROM telemetry_records
                WHERE needs_track_review = 1
                ORDER BY id ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def list_records(
        self,
        run_id: int | None = None,
        source_type: str | None = None,
        only_valid: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if only_valid:
            clauses.append("is_valid = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM telemetry_records {where_sql} ORDER BY id ASC",
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def count_records(
        self,
        source_type: str | None = None,
        only_valid: bool = False,
    ) -> int:
        clauses: list[str] = []
        params: list[Any] = []
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)
        if only_valid:
            clauses.append("is_valid = 1")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS total FROM telemetry_records {where_sql}",
                params,
            ).fetchone()
            return int(row["total"])


class DatasetRepository:
    """Persists labeled dataset sample metadata and image references in SQLite."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def insert_sample(
        self,
        captured_at: str,
        full_image_path: str,
        labels: dict[str, Any],
        dataset_name: str = "forza_end_race",
        run_id: int | None = None,
        telemetry_record_id: int | None = None,
        track_roi_path: str | None = None,
        table_roi_path: str | None = None,
        split: str = "unassigned",
        ignore_duplicates: bool = False,
    ) -> int | None:
        labels_json = json.dumps(labels, ensure_ascii=False, sort_keys=True)
        insert_verb = "INSERT OR IGNORE" if ignore_duplicates else "INSERT"

        with self.db.transaction() as conn:
            cursor = conn.execute(
                f"""
                {insert_verb} INTO dataset_samples (
                    run_id, telemetry_record_id, dataset_name, captured_at,
                    full_image_path, track_roi_path, table_roi_path,
                    labels_json, split
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    telemetry_record_id,
                    dataset_name,
                    captured_at,
                    normalize_relative_path(full_image_path),
                    normalize_relative_path(track_roi_path),
                    normalize_relative_path(table_roi_path),
                    labels_json,
                    split,
                ),
            )
            if ignore_duplicates and cursor.rowcount == 0:
                return None
            return int(cursor.lastrowid)

    def list_samples(
        self,
        dataset_name: str | None = None,
        split: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if dataset_name is not None:
            clauses.append("dataset_name = ?")
            params.append(dataset_name)
        if split is not None:
            clauses.append("split = ?")
            params.append(split)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM dataset_samples {where_sql} ORDER BY id ASC",
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def count_samples(self, dataset_name: str | None = None) -> int:
        if dataset_name is None:
            sql = "SELECT COUNT(*) AS total FROM dataset_samples"
            params: list[Any] = []
        else:
            sql = "SELECT COUNT(*) AS total FROM dataset_samples WHERE dataset_name = ?"
            params = [dataset_name]

        with self.db.transaction() as conn:
            row = conn.execute(sql, params).fetchone()
            return int(row["total"])


class TrackRepository:
    """Persists canonical tracks, OCR aliases, and player completion/victory progress."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def upsert_track(
        self,
        slug: str,
        name: str,
        race_type: str | None = None,
        wristband: str | None = None,
        distance_km: float | None = None,
        layout_image_path: str | None = None,
        is_unlocked: bool = True,
        completed: bool = False,
        won: bool = False,
    ) -> int:
        now = utc_now_iso()
        norm_layout = normalize_relative_path(layout_image_path)
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO tracks (
                    slug, name, race_type, wristband, distance_km,
                    layout_image_path, is_unlocked, completed, won, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    name = excluded.name,
                    race_type = COALESCE(excluded.race_type, tracks.race_type),
                    wristband = COALESCE(excluded.wristband, tracks.wristband),
                    distance_km = COALESCE(excluded.distance_km, tracks.distance_km),
                    layout_image_path = COALESCE(excluded.layout_image_path, tracks.layout_image_path),
                    is_unlocked = MAX(tracks.is_unlocked, excluded.is_unlocked),
                    completed = MAX(tracks.completed, excluded.completed),
                    won = MAX(tracks.won, excluded.won),
                    updated_at = excluded.updated_at
                """,
                (
                    slug,
                    name,
                    race_type,
                    wristband,
                    distance_km,
                    norm_layout,
                    1 if is_unlocked else 0,
                    1 if (completed or won) else 0,
                    1 if won else 0,
                    now,
                ),
            )
            row = conn.execute("SELECT id FROM tracks WHERE slug = ?", (slug,)).fetchone()
            return int(row["id"])

    def add_alias(
        self,
        track_id: int,
        alias_normalized: str,
        alias_raw: str,
        source: str = "manual",
    ) -> int | None:
        if not alias_normalized:
            return None
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO track_aliases (
                    track_id, alias_normalized, alias_raw, source, created_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (track_id, alias_normalized, alias_raw, source, utc_now_iso()),
            )
            if cursor.rowcount == 0:
                return None
            return int(cursor.lastrowid)

    def mark_progress(
        self,
        track_id: int,
        completed: bool = True,
        won: bool = False,
    ) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE tracks
                SET is_unlocked = 1,
                    completed = MAX(completed, ?),
                    won = MAX(won, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (1 if (completed or won) else 0, 1 if won else 0, utc_now_iso(), track_id),
            )

    def get_track(self, track_id: int) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
            return dict(row) if row else None

    def get_track_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM tracks WHERE slug = ?", (slug,)).fetchone()
            return dict(row) if row else None

    def list_tracks(
        self,
        race_type: str | None = None,
        wristband: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if race_type is not None:
            clauses.append("race_type = ?")
            params.append(race_type)
        if wristband is not None:
            clauses.append("wristband = ?")
            params.append(wristband)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM tracks {where_sql} ORDER BY id ASC",
                params,
            ).fetchall()
            return [dict(row) for row in rows]

    def list_aliases(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT a.id, a.track_id, a.alias_normalized, a.alias_raw, a.source, t.name AS track_name, t.slug AS track_slug
                FROM track_aliases a
                JOIN tracks t ON t.id = a.track_id
                ORDER BY a.id ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]
