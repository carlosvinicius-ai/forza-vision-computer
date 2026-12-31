"""Centralized SQLite repositories for experiments, telemetry, and datasets."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from src.persistence.database import DatabaseManager, utc_now_iso


def normalize_relative_path(path: str | None) -> str | None:
    """Normalize filesystem paths to portable forward-slash relative strings."""
    if path is None:
        return None
    cleaned = path.strip().replace("\\", "/")
    return cleaned or None


def normalize_car_text(text: str | None) -> str:
    """Normalize car names by stripping accents, lowercasing, and collapsing punctuation."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()


def compact_car_key(text: str | None) -> str:
    """Collapse spaces/punctuation for duplicate detection (e.g. LancerMR2004 == Lancer MR 2004)."""
    return normalize_car_text(text).replace(" ", "")


def slugify_car_name(name: str) -> str:
    """Generate a stable snake_case slug from a canonical car name."""
    return normalize_car_text(name).replace(" ", "_")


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
        difficulty_profile_id: int | None = None,
        best_lap_time: str | None = None,
        laps_count: int | None = None,
        car_id: int | None = None,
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
                    track_id, track_match_confidence, needs_track_review,
                    difficulty_profile_id, best_lap_time, laps_count, car_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    difficulty_profile_id,
                    best_lap_time,
                    laps_count,
                    car_id,
                ),
            )
            if ignore_duplicates and cursor.rowcount == 0:
                return None
            return int(cursor.lastrowid)

    _EDITABLE_COLUMNS = {
        "track_name",
        "track_id",
        "track_match_confidence",
        "needs_track_review",
        "position_raw",
        "position_int",
        "car_name",
        "car_id",
        "car_class",
        "pi",
        "final_time",
        "best_lap_time",
        "laps_count",
        "difficulty_profile_id",
    }

    def get_record(self, record_id: int) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM telemetry_records WHERE id = ?", (record_id,)).fetchone()
            return dict(row) if row else None

    def update_record(self, record_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        """Update whitelisted columns on a telemetry_records row inside a transaction."""
        updates = {k: v for k, v in fields.items() if k in self._EDITABLE_COLUMNS}
        if not updates:
            return self.get_record(record_id)
        set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
        params = list(updates.values()) + [record_id]
        with self.db.transaction() as conn:
            conn.execute(f"UPDATE telemetry_records SET {set_clause} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM telemetry_records WHERE id = ?", (record_id,)).fetchone()
            return dict(row) if row else None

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


class DifficultyProfileRepository:
    """Persists Forza driving difficulty presets and links them to races."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def upsert_profile(
        self,
        name: str,
        drivatar_difficulty: str,
        assist_preset: str,
        braking: str,
        steering: str,
        traction_control: str,
        stability_control: str,
        shifting: str,
        driving_line: str,
        damage_tire_wear: str,
        rewind: str,
        launch_control: str,
        cr_bonus_pct: int | None = None,
        is_active: bool = False,
    ) -> int:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            if is_active:
                conn.execute("UPDATE difficulty_profiles SET is_active = 0, updated_at = ?", (now,))
            conn.execute(
                """
                INSERT INTO difficulty_profiles (
                    name, drivatar_difficulty, assist_preset, braking, steering,
                    traction_control, stability_control, shifting, driving_line,
                    damage_tire_wear, rewind, launch_control, cr_bonus_pct,
                    is_active, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    drivatar_difficulty = excluded.drivatar_difficulty,
                    assist_preset = excluded.assist_preset,
                    braking = excluded.braking,
                    steering = excluded.steering,
                    traction_control = excluded.traction_control,
                    stability_control = excluded.stability_control,
                    shifting = excluded.shifting,
                    driving_line = excluded.driving_line,
                    damage_tire_wear = excluded.damage_tire_wear,
                    rewind = excluded.rewind,
                    launch_control = excluded.launch_control,
                    cr_bonus_pct = COALESCE(excluded.cr_bonus_pct, difficulty_profiles.cr_bonus_pct),
                    is_active = excluded.is_active,
                    updated_at = excluded.updated_at
                """,
                (
                    name,
                    drivatar_difficulty,
                    assist_preset,
                    braking,
                    steering,
                    traction_control,
                    stability_control,
                    shifting,
                    driving_line,
                    damage_tire_wear,
                    rewind,
                    launch_control,
                    cr_bonus_pct,
                    1 if is_active else 0,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT id FROM difficulty_profiles WHERE name = ?", (name,)).fetchone()
            return int(row["id"])

    def sync_active_from_config(self, difficulty_cfg: dict[str, Any] | None) -> int | None:
        """Ensure the active difficulty profile from config exists in SQLite and return its id."""
        if not difficulty_cfg or not difficulty_cfg.get("drivatar_difficulty"):
            active = self.get_active_profile()
            return int(active["id"]) if active else None
        name = str(
            difficulty_cfg.get("name")
            or f"{difficulty_cfg['drivatar_difficulty']} • {difficulty_cfg.get('steering', 'Padrão')}"
        )
        return self.upsert_profile(
            name=name,
            drivatar_difficulty=str(difficulty_cfg["drivatar_difficulty"]),
            assist_preset=str(difficulty_cfg.get("assist_preset", "Personalizada")),
            braking=str(difficulty_cfg.get("braking", "ABS Ligado")),
            steering=str(difficulty_cfg.get("steering", "Simulação")),
            traction_control=str(difficulty_cfg.get("traction_control", "Ligado")),
            stability_control=str(difficulty_cfg.get("stability_control", "Ligado")),
            shifting=str(difficulty_cfg.get("shifting", "Automático")),
            driving_line=str(difficulty_cfg.get("driving_line", "Somente Frenagem")),
            damage_tire_wear=str(difficulty_cfg.get("damage_tire_wear", "Estético")),
            rewind=str(difficulty_cfg.get("rewind", "Desligado")),
            launch_control=str(difficulty_cfg.get("launch_control", "Desligado")),
            cr_bonus_pct=difficulty_cfg.get("cr_bonus_pct"),
            is_active=True,
        )

    def get_active_profile(self) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM difficulty_profiles WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def list_profiles(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM difficulty_profiles ORDER BY id ASC").fetchall()
            return [dict(row) for row in rows]

    def assign_profile_to_unassigned_records(self, profile_id: int) -> int:
        """Backfill all telemetry_records that have no difficulty_profile_id yet."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE telemetry_records
                SET difficulty_profile_id = ?
                WHERE difficulty_profile_id IS NULL
                """,
                (profile_id,),
            )
            return int(cursor.rowcount)


INVALID_CAR_NAMES = {"", "desconhecido", "n/a", "unknown"}


class CarRepository:
    """Persists canonical garage cars, OCR aliases, duplicate resolution, and car merges."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def upsert_car(
        self,
        slug: str,
        name: str,
        car_class: str | None = None,
        pi: int | None = None,
        image_path: str | None = None,
        notes: str | None = None,
    ) -> int:
        now = utc_now_iso()
        norm_img = normalize_relative_path(image_path)
        norm_class = car_class.strip().upper() if car_class else None
        if norm_class == "N/A":
            norm_class = None
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cars (slug, name, car_class, pi, image_path, notes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    name = excluded.name,
                    car_class = COALESCE(excluded.car_class, cars.car_class),
                    pi = COALESCE(excluded.pi, cars.pi),
                    image_path = COALESCE(excluded.image_path, cars.image_path),
                    notes = COALESCE(excluded.notes, cars.notes),
                    updated_at = excluded.updated_at
                """,
                (slug, name.strip(), norm_class, pi, norm_img, notes, now),
            )
            row = conn.execute("SELECT id FROM cars WHERE slug = ?", (slug,)).fetchone()
            return int(row["id"])

    def update_car(
        self,
        slug: str,
        name: str | None = None,
        car_class: str | None = None,
        pi: int | None = None,
        image_path: str | None = None,
        notes: str | None = None,
        sync_records: bool = True,
    ) -> dict[str, Any] | None:
        existing = self.get_car_by_slug(slug)
        if existing is None:
            return None
        old_name = existing["name"]
        new_name = name.strip() if name else old_name
        new_class = car_class.strip().upper() if car_class is not None else existing["car_class"]
        if new_class in ("", "N/A"):
            new_class = None
        new_pi = pi if pi is not None else existing["pi"]
        new_img = normalize_relative_path(image_path) if image_path is not None else existing["image_path"]
        new_notes = notes if notes is not None else existing["notes"]
        now = utc_now_iso()

        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE cars
                SET name = ?, car_class = ?, pi = ?, image_path = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_name, new_class, new_pi, new_img, new_notes, now, existing["id"]),
            )
            if new_name != old_name:
                old_norm = normalize_car_text(old_name)
                if old_norm:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO car_aliases (car_id, alias_normalized, alias_raw, source, created_at)
                        VALUES (?, ?, ?, 'rename', ?)
                        """,
                        (existing["id"], old_norm, old_name, now),
                    )
            if sync_records:
                conn.execute(
                    """
                    UPDATE telemetry_records
                    SET car_name = ?,
                        car_class = COALESCE(?, car_class),
                        pi = COALESCE(?, pi)
                    WHERE car_id = ?
                    """,
                    (new_name, new_class, new_pi, existing["id"]),
                )
            row = conn.execute("SELECT * FROM cars WHERE id = ?", (existing["id"],)).fetchone()
            return dict(row) if row else None

    def get_car(self, car_id: int) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM cars WHERE id = ?", (car_id,)).fetchone()
            return dict(row) if row else None

    def get_car_by_slug(self, slug: str) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM cars WHERE slug = ?", (slug,)).fetchone()
            return dict(row) if row else None

    def list_cars(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT * FROM cars ORDER BY name COLLATE NOCASE ASC").fetchall()
            return [dict(row) for row in rows]

    def list_aliases(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT a.id, a.car_id, a.alias_normalized, a.alias_raw, a.source,
                       c.name AS car_name, c.slug AS car_slug
                FROM car_aliases a
                JOIN cars c ON c.id = a.car_id
                ORDER BY a.id ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def add_alias(self, car_id: int, alias_raw: str, source: str = "manual") -> int | None:
        norm = normalize_car_text(alias_raw)
        if not norm:
            return None
        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO car_aliases (car_id, alias_normalized, alias_raw, source, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (car_id, norm, alias_raw.strip(), source, utc_now_iso()),
            )
            if cursor.rowcount == 0:
                return None
            return int(cursor.lastrowid)

    def resolve_or_create_car(
        self,
        raw_name: str | None,
        car_class: str | None = None,
        pi: int | None = None,
    ) -> int | None:
        """Resolve an OCR car name via exact name, alias, or compact key; create if unseen."""
        cleaned = (raw_name or "").strip()
        norm = normalize_car_text(cleaned)
        if not norm or norm in INVALID_CAR_NAMES:
            return None
        compact = compact_car_key(cleaned)

        cars = self.list_cars()
        for c in cars:
            if normalize_car_text(c["name"]) == norm:
                self._backfill_car_specs(c, car_class, pi)
                return int(c["id"])

        for alias in self.list_aliases():
            if alias["alias_normalized"] == norm or compact_car_key(alias["alias_raw"]) == compact:
                return int(alias["car_id"])

        for c in cars:
            if compact_car_key(c["name"]) == compact:
                # Learn the compact OCR spelling as an alias automatically
                self.add_alias(int(c["id"]), cleaned, source="auto_compact")
                self._backfill_car_specs(c, car_class, pi)
                return int(c["id"])

        # Prefer a readable slug and handle rare slug collisions safely
        base_slug = slugify_car_name(cleaned) or "carro"
        slug = base_slug
        existing_slugs = {c["slug"] for c in cars}
        suffix = 2
        while slug in existing_slugs:
            slug = f"{base_slug}_{suffix}"
            suffix += 1
        return self.upsert_car(slug=slug, name=cleaned, car_class=car_class, pi=pi)

    def _backfill_car_specs(self, car: dict[str, Any], car_class: str | None, pi: int | None) -> None:
        norm_class = car_class.strip().upper() if car_class else None
        if norm_class in ("", "N/A"):
            norm_class = None
        need_class = not car.get("car_class") and norm_class is not None
        need_pi = car.get("pi") is None and pi is not None
        if need_class or need_pi:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE cars
                    SET car_class = COALESCE(car_class, ?),
                        pi = COALESCE(pi, ?),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (norm_class, pi, utc_now_iso(), car["id"]),
                )

    def sync_from_telemetry_records(self) -> int:
        """Link all telemetry_records with car_id IS NULL to canonical cars."""
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT id, car_name, car_class, pi
                FROM telemetry_records
                WHERE car_id IS NULL
                ORDER BY id ASC
                """
            ).fetchall()

        linked = 0
        for row in rows:
            car_id = self.resolve_or_create_car(row["car_name"], row["car_class"], row["pi"])
            if car_id is not None:
                with self.db.transaction() as conn:
                    conn.execute(
                        "UPDATE telemetry_records SET car_id = ? WHERE id = ?",
                        (car_id, row["id"]),
                    )
                linked += 1
        return linked

    def merge_cars(self, source_car_id: int, target_car_id: int) -> dict[str, Any]:
        """Atomically merge source car into target car, reassigning races and learning alias."""
        if source_car_id == target_car_id:
            raise ValueError("Cannot merge a car into itself.")
        now = utc_now_iso()
        with self.db.transaction() as conn:
            source = conn.execute("SELECT * FROM cars WHERE id = ?", (source_car_id,)).fetchone()
            target = conn.execute("SELECT * FROM cars WHERE id = ?", (target_car_id,)).fetchone()
            if source is None or target is None:
                raise ValueError("Source or target car not found.")

            src_name = str(source["name"])
            tgt_name = str(target["name"])
            tgt_class = target["car_class"] or source["car_class"]
            tgt_pi = target["pi"] if target["pi"] is not None else source["pi"]
            tgt_img = target["image_path"] or source["image_path"]

            cursor = conn.execute(
                """
                UPDATE telemetry_records
                SET car_id = ?,
                    car_name = ?,
                    car_class = COALESCE(car_class, ?),
                    pi = COALESCE(pi, ?)
                WHERE car_id = ?
                """,
                (target_car_id, tgt_name, tgt_class, tgt_pi, source_car_id),
            )
            moved_records = int(cursor.rowcount)

            conn.execute(
                "UPDATE car_aliases SET car_id = ? WHERE car_id = ?",
                (target_car_id, source_car_id),
            )
            src_norm = normalize_car_text(src_name)
            if src_norm:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO car_aliases (car_id, alias_normalized, alias_raw, source, created_at)
                    VALUES (?, ?, ?, 'merge', ?)
                    """,
                    (target_car_id, src_norm, src_name, now),
                )

            conn.execute(
                """
                UPDATE cars
                SET car_class = ?, pi = ?, image_path = ?, updated_at = ?
                WHERE id = ?
                """,
                (tgt_class, tgt_pi, tgt_img, now, target_car_id),
            )
            conn.execute("DELETE FROM cars WHERE id = ?", (source_car_id,))
            updated = conn.execute("SELECT * FROM cars WHERE id = ?", (target_car_id,)).fetchone()

        return {
            "merged_from": src_name,
            "target": dict(updated),
            "moved_records": moved_records,
        }
