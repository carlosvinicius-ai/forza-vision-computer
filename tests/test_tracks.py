"""Unit tests for tracks schema v2, TrackRepository, TrackMatcher, and backfill."""

import json
import tempfile
import unittest
from pathlib import Path

from src.experiments.forza_telemetry.track_matcher import (
    TrackMatcher,
    normalize_track_text,
    slugify_track_name,
)
from src.persistence import (
    SCHEMA_VERSION,
    DatabaseManager,
    ExperimentRunRepository,
    TelemetryRepository,
    TrackRepository,
)
from src.persistence.migrations.sync_tracks import (
    backfill_telemetry_tracks,
    sync_catalog_to_sqlite,
)


class TestTracksCatalogAndMatcher(unittest.TestCase):
    def setUp(self) -> None:
        self.db = DatabaseManager(":memory:")
        self.db.initialize()
        self.runs = ExperimentRunRepository(self.db)
        self.telemetry = TelemetryRepository(self.db)
        self.tracks = TrackRepository(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_schema_v2_and_track_progress_never_downgrades(self) -> None:
        self.assertEqual(self.db.get_schema_version(), SCHEMA_VERSION)
        tid = self.tracks.upsert_track(
            slug="circuito_de_daikoku",
            name="Circuito de Daikoku",
            race_type="Corrida de Estrada",
            wristband="Pulseira Amarela",
            distance_km=2.7,
            completed=True,
            won=True,
        )
        # Re-upsert with won=False must NOT downgrade won=1
        self.tracks.upsert_track(
            slug="circuito_de_daikoku",
            name="Circuito de Daikoku",
            completed=False,
            won=False,
        )
        track = self.tracks.get_track(tid)
        self.assertEqual(track["won"], 1)
        self.assertEqual(track["completed"], 1)
        self.assertAlmostEqual(track["distance_km"], 2.7)

    def test_track_matcher_exact_alias_fuzzy_and_unmatched(self) -> None:
        tid = self.tracks.upsert_track(
            slug=slugify_track_name("Circuito de Shimanoyama"),
            name="Circuito de Shimanoyama",
            race_type="Corrida de Estrada",
            wristband="Pulseira Verde",
            distance_km=1.1,
        )
        self.tracks.add_alias(tid, normalize_track_text("Circuito de Shimanovama"), "Circuito de Shimanovama")

        matcher = TrackMatcher(self.tracks, fuzzy_threshold=0.78)

        exact = matcher.match("circuito de shimanoyama")
        self.assertTrue(exact.matched)
        self.assertEqual(exact.match_type, "exact")
        self.assertEqual(exact.track_id, tid)

        alias = matcher.match("Circuito de Shimanovama")
        self.assertTrue(alias.matched)
        self.assertEqual(alias.match_type, "alias")
        self.assertEqual(alias.track_id, tid)

        fuzzy = matcher.match("Circuito de Shimanoyam")
        self.assertTrue(fuzzy.matched)
        self.assertEqual(fuzzy.match_type, "fuzzy")
        self.assertEqual(fuzzy.track_id, tid)

        miss = matcher.match("Jprasanta")
        self.assertFalse(miss.matched)
        self.assertIsNone(miss.track_id)

        # Tracks that only share generic prefix "Circuito de ..." must NEVER false-match
        self.tracks.upsert_track(
            slug="circuito_de_daikoku",
            name="Circuito de Daikoku",
            race_type="Corrida de Estrada",
        )
        matcher.reload()
        edo_miss = matcher.match("Circuito de Edo")
        self.assertFalse(edo_miss.matched)

    def test_sync_catalog_and_backfill_links_known_and_flags_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "test.sqlite"
            catalog_path = root / "tracks.json"
            catalog_path.write_text(
                json.dumps({
                    "tracks": [
                        {
                            "slug": "circuito_de_daikoku",
                            "name": "Circuito de Daikoku",
                            "race_type": "Corrida de Estrada",
                            "wristband": "Pulseira Amarela",
                            "distance_km": 2.7,
                            "aliases": ["Circuitode Daikoku"],
                        }
                    ]
                }),
                encoding="utf-8",
            )

            db = DatabaseManager(db_path)
            db.initialize()
            run_id = ExperimentRunRepository(db).start_run("forza_telemetry", "live", {})
            tel = TelemetryRepository(db)
            tel.insert_record(
                run_id=run_id,
                source_type="live",
                captured_at="2026-06-05 10:00:00",
                track_name="Circuitode Daikoku",
                position_raw="01",
                position_int=1,
                player_name="CarlinCarlinhus",
                car_name="Mazda MX-5 RF",
            )
            tel.insert_record(
                run_id=run_id,
                source_type="live",
                captured_at="2026-06-05 10:10:00",
                track_name="Pista Totalmente Desconhecida",
                position_raw="04",
                position_int=4,
                player_name="CarlinCarlinhus",
                car_name="Supra",
            )

            tracks_synced, aliases_added = sync_catalog_to_sqlite(catalog_path, db_path)
            self.assertEqual(tracks_synced, 1)
            self.assertEqual(aliases_added, 1)

            total, matched, pending, ok = backfill_telemetry_tracks(db_path, update_progress=True)
            self.assertTrue(ok)
            self.assertEqual((total, matched, pending), (2, 1, 1))

            track = TrackRepository(db).get_track_by_slug("circuito_de_daikoku")
            self.assertEqual(track["completed"], 1)
            self.assertEqual(track["won"], 1)
            self.assertEqual(len(tel.list_pending_track_reviews()), 1)


if __name__ == "__main__":
    unittest.main()
