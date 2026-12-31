"""TDD tests for the FastAPI web backend (Stage 2A)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.persistence import (
    DatabaseManager,
    ExperimentRunRepository,
    TelemetryRepository,
    TrackRepository,
)
from src.web.app import create_app

REAL_IMAGE_REL = "images/final_race/Captura de tela 2026-05-25 205555.png"


class TestWebAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.live_db_path = self.root / "artifacts" / "db" / "cv_lab.sqlite"
        self.sim_db_path = self.root / "artifacts" / "db" / "cv_lab_simulation.sqlite"
        self.catalog_path = self.root / "configs" / "tracks_catalog.json"
        self.catalog_path.parent.mkdir(parents=True, exist_ok=True)
        self.catalog_path.write_text(json.dumps({"version": 1, "tracks": []}), encoding="utf-8")

        # Seed live DB
        live_db = DatabaseManager(self.live_db_path)
        live_db.initialize()
        runs = ExperimentRunRepository(live_db)
        tracks = TrackRepository(live_db)
        telemetry = TelemetryRepository(live_db)

        self.live_run_id = runs.start_run("forza_telemetry", "live", {"ocr_provider": "rapidocr"}, model_name="rapidocr")
        runs.record_metric(self.live_run_id, "valid_records_saved", 2)
        runs.finish_run(self.live_run_id, status="completed", duration_seconds=12.5)

        t1 = tracks.upsert_track(
            slug="circuito_de_daikoku",
            name="Circuito de Daikoku",
            race_type="Corrida de Estrada",
            wristband="Pulseira Amarela",
            distance_km=2.7,
            is_unlocked=True,
            completed=True,
            won=True,
        )
        t2 = tracks.upsert_track(
            slug="trilha_do_aerodromo",
            name="Trilha do Aeródromo",
            race_type="Corrida de Terra",
            wristband="Evento Qualificatório",
            distance_km=6.7,
            is_unlocked=True,
            completed=True,
            won=False,
        )
        self.track_1_id = t1
        self.track_2_id = t2

        telemetry.insert_record(
            run_id=self.live_run_id,
            source_type="live",
            captured_at="2026-06-05 10:00:00",
            track_name="Circuito de Daikoku",
            position_raw="01",
            position_int=1,
            player_name="CarlinCarlinhus",
            car_name="Mazda MX-5 RF",
            car_class="B",
            pi=509,
            final_time="02:42.496",
            screenshot_path="images/captures/live/race_1.jpg",
            track_id=t1,
            track_match_confidence=1.0,
            needs_track_review=False,
        )
        self.pending_record_id = telemetry.insert_record(
            run_id=self.live_run_id,
            source_type="live",
            captured_at="2026-06-05 10:15:00",
            track_name="Trilha Aerodrom X",
            position_raw="02",
            position_int=2,
            player_name="CarlinCarlinhus",
            car_name="Toyota Celica 1994",
            car_class="C",
            pi=500,
            final_time="02:52.072",
            screenshot_path="images/captures/live/race_2.jpg",
            track_id=None,
            track_match_confidence=0.61,
            needs_track_review=True,
        )
        live_db.close()

        # Seed isolated simulation DB
        sim_db = DatabaseManager(self.sim_db_path)
        sim_db.initialize()
        sim_runs = ExperimentRunRepository(sim_db)
        sim_run_id = sim_runs.start_run("forza_telemetry", "simulation", {"ocr_provider": "rapidocr"}, model_name="rapidocr")
        sim_runs.record_metric(sim_run_id, "images_total", 12)
        sim_runs.record_metric(sim_run_id, "valid_records_saved", 10)
        sim_runs.finish_run(sim_run_id, status="completed", duration_seconds=4.2)
        sim_db.close()

        self.app = create_app(
            live_db_path=self.live_db_path,
            sim_db_path=self.sim_db_path,
            catalog_path=self.catalog_path,
            workspace_root=Path("."),
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dashboard_endpoint_returns_kpis_and_progress(self) -> None:
        resp = self.client.get("/api/dashboard")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["kpis"]["total_races"], 2)
        self.assertEqual(data["kpis"]["total_wins"], 1)
        self.assertEqual(data["kpis"]["total_tracks"], 2)
        self.assertEqual(data["kpis"]["pending_reviews"], 1)
        self.assertEqual(data["kpis"]["distinct_cars"], 2)
        self.assertAlmostEqual(data["kpis"]["win_rate_pct"], 50.0)
        self.assertEqual(len(data["progress_by_category"]), 2)
        self.assertEqual(len(data["car_stats"]), 2)
        self.assertEqual(len(data["recent_runs"]), 1)

    def test_tracks_crud_updates_sqlite_and_catalog_json(self) -> None:
        # List
        r_list = self.client.get("/api/tracks")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.json()["tracks"]), 2)

        # Create
        r_create = self.client.post(
            "/api/tracks",
            json={
                "name": "Sprint de Teste API",
                "race_type": "Corrida de Estrada",
                "wristband": "Pulseira Azul",
                "distance_km": 4.2,
                "is_unlocked": True,
                "completed": False,
                "won": False,
            },
        )
        self.assertEqual(r_create.status_code, 201)
        created = r_create.json()
        slug = created["slug"]
        self.assertEqual(slug, "sprint_de_teste_api")

        # Verify persisted in catalog JSON
        catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self.assertTrue(any(t["slug"] == slug for t in catalog["tracks"]))

        # Update
        r_upd = self.client.put(
            f"/api/tracks/{slug}",
            json={"distance_km": 4.5, "completed": True, "won": True},
        )
        self.assertEqual(r_upd.status_code, 200)
        updated = r_upd.json()
        self.assertAlmostEqual(updated["distance_km"], 4.5)
        self.assertEqual(updated["won"], 1)

        catalog_after = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        entry = next(t for t in catalog_after["tracks"] if t["slug"] == slug)
        self.assertAlmostEqual(entry["distance_km"], 4.5)
        self.assertTrue(entry["won"])

    def test_races_list_and_link_pending_track(self) -> None:
        r_pending = self.client.get("/api/races", params={"only_pending": "true"})
        self.assertEqual(r_pending.status_code, 200)
        pending = r_pending.json()["races"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["id"], self.pending_record_id)

        r_link = self.client.post(
            f"/api/races/{self.pending_record_id}/link-track",
            json={"slug": "trilha_do_aerodromo", "learn_alias": True},
        )
        self.assertEqual(r_link.status_code, 200)

        r_pending_after = self.client.get("/api/races", params={"only_pending": "true"})
        self.assertEqual(r_pending_after.status_code, 200)
        self.assertEqual(len(r_pending_after.json()["races"]), 0)

        db = DatabaseManager(self.live_db_path)
        aliases = TrackRepository(db).list_aliases()
        self.assertTrue(any(a["alias_raw"] == "Trilha Aerodrom X" for a in aliases))

    def test_inspector_run_returns_rois_trace_and_timings(self) -> None:
        resp = self.client.post(
            "/api/inspector/run",
            data={"image_rel_path": REAL_IMAGE_REL, "ocr_provider": "rapidocr", "compare_both": "false"},
        )
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        primary = payload["results"]["rapidocr"]
        self.assertTrue(primary["detected"])
        self.assertIn("rois", primary)
        self.assertIsNotNone(primary["rois"]["anchor"])
        self.assertIsNotNone(primary["rois"]["track_roi"])
        self.assertIsNotNone(primary["rois"]["table_roi"])
        self.assertIsInstance(primary["trace"], list)
        self.assertGreater(len(primary["trace"]), 0)
        self.assertGreaterEqual(primary["total_duration_ms"], 0.0)
        self.assertIn("telemetry", primary)

    def test_simulations_runs_endpoint_reads_isolated_sim_db(self) -> None:
        resp = self.client.get("/api/simulations/runs")
        self.assertEqual(resp.status_code, 200)
        runs = resp.json()["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["mode"], "simulation")
        self.assertEqual(runs[0]["metrics"]["images_total"], 12.0)

        # Confirm live DB dashboard only sees the live run
        dash = self.client.get("/api/dashboard").json()
        self.assertEqual(dash["recent_runs"][0]["mode"], "live")

    def test_static_design_system_assets_are_served(self) -> None:
        for path in (
            "/",
            "/static/assets/tokens.css",
            "/static/assets/background.css",
            "/static/assets/typography.css",
            "/static/assets/components.css",
            "/static/components.js",
            "/static/app.js",
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Static route failed: {path}")

        home_html = self.client.get("/").text
        self.assertIn("APEX TELEMETRY", home_html)
        self.assertIn("Box / Pit Wall", home_html)
        self.assertIn("view-landing", home_html)
        self.assertIn("Garagem", home_html)
        self.assertIn("race-edit-modal", home_html)

    def test_edit_race_and_difficulty_profiles_endpoints(self) -> None:
        r_diffs = self.client.get("/api/difficulty-profiles")
        self.assertEqual(r_diffs.status_code, 200)
        self.assertIn("profiles", r_diffs.json())

        r_edit = self.client.put(
            f"/api/races/{self.pending_record_id}",
            json={
                "track_slug": "trilha_do_aerodromo",
                "position_int": 1,
                "car_name": "Toyota Celica 1994",
                "car_class": "B",
                "pi": 620,
                "final_time": "04:00.000",
                "best_lap_time": "00:50.000",
                "learn_track_alias": True,
            },
        )
        self.assertEqual(r_edit.status_code, 200)
        race = r_edit.json()["race"]
        self.assertEqual(race["track_slug"], "trilha_do_aerodromo")
        self.assertEqual(race["position_int"], 1)
        self.assertEqual(race["laps_count"], 4)
        self.assertEqual(race["best_lap_time"], "00:50.000")
        # 6.7 km * 4 laps / (240 / 3600) h = 402.0 km/h
        self.assertAlmostEqual(race["avg_speed_kmh"], 402.0, places=1)

    def test_garage_cars_crud_and_merge_endpoints(self) -> None:
        r_list = self.client.get("/api/cars")
        self.assertEqual(r_list.status_code, 200)
        cars = r_list.json()["cars"]
        self.assertEqual(len(cars), 2)
        self.assertEqual(cars[0]["usage_rank"], 1)

        r_create = self.client.post(
            "/api/cars",
            json={"name": "Mazda MX5 RF", "car_class": "B", "pi": 509, "notes": "Duplicata"},
        )
        self.assertEqual(r_create.status_code, 201)
        dup_slug = r_create.json()["slug"]

        r_upd = self.client.put(f"/api/cars/{dup_slug}", json={"notes": "Atualizado"})
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["notes"], "Atualizado")

        # Merge duplicate into Mazda MX-5 RF
        canonical_slug = next(c["slug"] for c in cars if "MX-5" in c["name"])
        r_merge = self.client.post(
            f"/api/cars/{canonical_slug}/merge",
            json={"source_slug": dup_slug},
        )
        self.assertEqual(r_merge.status_code, 200)

        r_after = self.client.get("/api/cars")
        self.assertEqual(len(r_after.json()["cars"]), 2)


if __name__ == "__main__":
    unittest.main()
