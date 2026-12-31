"""Versioned SQLite schema definitions for the Computer Vision Lab."""

SCHEMA_VERSION = 4

SCHEMA_V1_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL,
        description TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS experiment_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        experiment_name TEXT NOT NULL,
        mode TEXT NOT NULL,
        model_name TEXT,
        config_json TEXT NOT NULL,
        device TEXT,
        seed INTEGER,
        git_commit TEXT,
        status TEXT NOT NULL DEFAULT 'running',
        started_at TEXT NOT NULL,
        finished_at TEXT,
        duration_seconds REAL,
        notes TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS telemetry_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL,
        source_type TEXT NOT NULL,
        captured_at TEXT NOT NULL,
        track_name TEXT NOT NULL,
        position_raw TEXT,
        position_int INTEGER,
        player_name TEXT NOT NULL,
        car_name TEXT NOT NULL,
        car_class TEXT,
        pi INTEGER,
        final_time TEXT,
        screenshot_path TEXT,
        is_valid INTEGER NOT NULL DEFAULT 1,
        raw_metadata_json TEXT,
        FOREIGN KEY (run_id) REFERENCES experiment_runs(id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_telemetry_unique_capture
    ON telemetry_records (source_type, captured_at, COALESCE(screenshot_path, ''))
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_run_id
    ON telemetry_records (run_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_source_type
    ON telemetry_records (source_type)
    """,
    """
    CREATE TABLE IF NOT EXISTS dataset_samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER,
        telemetry_record_id INTEGER,
        dataset_name TEXT NOT NULL DEFAULT 'forza_end_race',
        captured_at TEXT NOT NULL,
        full_image_path TEXT NOT NULL,
        track_roi_path TEXT,
        table_roi_path TEXT,
        labels_json TEXT NOT NULL,
        split TEXT NOT NULL DEFAULT 'unassigned',
        FOREIGN KEY (run_id) REFERENCES experiment_runs(id) ON DELETE RESTRICT,
        FOREIGN KEY (telemetry_record_id) REFERENCES telemetry_records(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_dataset_unique_sample
    ON dataset_samples (dataset_name, full_image_path)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dataset_run_id
    ON dataset_samples (run_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dataset_name_split
    ON dataset_samples (dataset_name, split)
    """,
    """
    CREATE TABLE IF NOT EXISTS run_metrics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL,
        metric_name TEXT NOT NULL,
        metric_value REAL NOT NULL,
        step INTEGER,
        recorded_at TEXT NOT NULL,
        FOREIGN KEY (run_id) REFERENCES experiment_runs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_run_metrics_run_name
    ON run_metrics (run_id, metric_name)
    """,
]

SCHEMA_V2_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS tracks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL UNIQUE,
        race_type TEXT,
        wristband TEXT,
        distance_km REAL,
        layout_image_path TEXT,
        is_unlocked INTEGER NOT NULL DEFAULT 1,
        completed INTEGER NOT NULL DEFAULT 0,
        won INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS track_aliases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        track_id INTEGER NOT NULL,
        alias_normalized TEXT NOT NULL UNIQUE,
        alias_raw TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'manual',
        created_at TEXT NOT NULL,
        FOREIGN KEY (track_id) REFERENCES tracks(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_track_aliases_track_id
    ON track_aliases (track_id)
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN track_id INTEGER REFERENCES tracks(id) ON DELETE SET NULL
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN track_match_confidence REAL
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN needs_track_review INTEGER NOT NULL DEFAULT 0
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_track_id
    ON telemetry_records (track_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_needs_review
    ON telemetry_records (needs_track_review)
    """,
]

SCHEMA_V3_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS difficulty_profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        drivatar_difficulty TEXT NOT NULL,
        assist_preset TEXT NOT NULL,
        braking TEXT NOT NULL,
        steering TEXT NOT NULL,
        traction_control TEXT NOT NULL,
        stability_control TEXT NOT NULL,
        shifting TEXT NOT NULL,
        driving_line TEXT NOT NULL,
        damage_tire_wear TEXT NOT NULL,
        rewind TEXT NOT NULL,
        launch_control TEXT NOT NULL,
        cr_bonus_pct INTEGER,
        is_active INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN difficulty_profile_id INTEGER REFERENCES difficulty_profiles(id) ON DELETE SET NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_difficulty_profile_id
    ON telemetry_records (difficulty_profile_id)
    """,
]

SCHEMA_V4_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS cars (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL UNIQUE,
        car_class TEXT,
        pi INTEGER,
        image_path TEXT,
        notes TEXT,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS car_aliases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        car_id INTEGER NOT NULL,
        alias_normalized TEXT NOT NULL UNIQUE,
        alias_raw TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'manual',
        created_at TEXT NOT NULL,
        FOREIGN KEY (car_id) REFERENCES cars(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_car_aliases_car_id
    ON car_aliases (car_id)
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN best_lap_time TEXT
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN laps_count INTEGER
    """,
    """
    ALTER TABLE telemetry_records
    ADD COLUMN car_id INTEGER REFERENCES cars(id) ON DELETE SET NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_telemetry_car_id
    ON telemetry_records (car_id)
    """,
]

MIGRATIONS = {
    1: (
        "Initial CV lab schema (experiment_runs, telemetry_records, dataset_samples, run_metrics)",
        SCHEMA_V1_STATEMENTS,
    ),
    2: (
        "Add tracks catalog, track_aliases, and telemetry track resolution columns",
        SCHEMA_V2_STATEMENTS,
    ),
    3: (
        "Add difficulty_profiles table and telemetry_records.difficulty_profile_id",
        SCHEMA_V3_STATEMENTS,
    ),
    4: (
        "Add cars catalog, car_aliases, and telemetry best_lap_time, laps_count, car_id columns",
        SCHEMA_V4_STATEMENTS,
    ),
}
