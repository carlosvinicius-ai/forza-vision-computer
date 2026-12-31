"""Read-only SQLite analytics queries for the APEX TELEMETRY dashboard, garage, and race history."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

from src.experiments.forza_telemetry.parser import (
    estimate_laps_count,
    is_circuit_track_name,
    parse_time_str_to_seconds,
)
from src.persistence.database import DatabaseManager
from src.persistence.repositories import compact_car_key, normalize_car_text


def parse_time_to_seconds(time_str: str | None) -> float | None:
    """Convert Forza time strings like '02:42.496' or '02.16.30' to seconds."""
    return parse_time_str_to_seconds(time_str)


class TelemetryAnalyticsRepository:
    """Centralized read-only analytics over telemetry_records, tracks, cars, and experiment_runs."""

    def __init__(self, db: DatabaseManager, workspace_root: str | Path = ".") -> None:
        self.db = db
        self.workspace_root = Path(workspace_root)

    def get_dashboard_summary(self) -> dict[str, Any]:
        with self.db.transaction() as conn:
            race_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_races,
                    SUM(CASE WHEN r.is_valid = 1 THEN 1 ELSE 0 END) AS valid_races,
                    SUM(CASE WHEN r.is_valid = 1 AND r.position_int = 1 THEN 1 ELSE 0 END) AS total_wins,
                    SUM(CASE WHEN r.is_valid = 1 AND r.position_int IS NOT NULL AND r.position_int <= 3 THEN 1 ELSE 0 END) AS total_podiums,
                    SUM(CASE WHEN r.needs_track_review = 1 THEN 1 ELSE 0 END) AS pending_reviews,
                    COUNT(DISTINCT CASE
                        WHEN r.car_id IS NOT NULL THEN 'id:' || r.car_id
                        WHEN r.car_name IS NOT NULL AND r.car_name != 'Desconhecido' THEN 'name:' || LOWER(r.car_name)
                    END) AS distinct_cars
                FROM telemetry_records r
                """
            ).fetchone()

            track_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_tracks,
                    SUM(CASE WHEN is_unlocked = 1 THEN 1 ELSE 0 END) AS unlocked_tracks,
                    SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS completed_tracks,
                    SUM(CASE WHEN won = 1 THEN 1 ELSE 0 END) AS won_tracks
                FROM tracks
                """
            ).fetchone()

            layout_rows = conn.execute(
                "SELECT layout_image_path FROM tracks WHERE layout_image_path IS NOT NULL"
            ).fetchall()
            tracks_with_layout = sum(
                1 for r in layout_rows if r["layout_image_path"] and (self.workspace_root / r["layout_image_path"]).exists()
            )

        total_races = int(race_row["total_races"] or 0)
        valid_races = int(race_row["valid_races"] or 0)
        total_wins = int(race_row["total_wins"] or 0)
        total_podiums = int(race_row["total_podiums"] or 0)
        pending_reviews = int(race_row["pending_reviews"] or 0)
        distinct_cars = int(race_row["distinct_cars"] or 0)
        win_rate_pct = round((total_wins / valid_races) * 100.0, 1) if valid_races > 0 else 0.0

        return {
            "kpis": {
                "total_races": total_races,
                "valid_races": valid_races,
                "total_wins": total_wins,
                "total_podiums": total_podiums,
                "win_rate_pct": win_rate_pct,
                "pending_reviews": pending_reviews,
                "distinct_cars": distinct_cars,
                "total_tracks": int(track_row["total_tracks"] or 0),
                "unlocked_tracks": int(track_row["unlocked_tracks"] or 0),
                "completed_tracks": int(track_row["completed_tracks"] or 0),
                "won_tracks": int(track_row["won_tracks"] or 0),
                "tracks_with_layout": tracks_with_layout,
            },
            "progress_by_category": self.get_progress_by_category(),
            "progress_by_wristband": self.get_progress_by_wristband(),
            "car_stats": self.get_car_stats(),
            "recent_runs": self.list_runs_with_metrics(limit=12),
        }

    def get_progress_by_category(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    COALESCE(race_type, 'Não classificada') AS category,
                    COUNT(*) AS total,
                    SUM(CASE WHEN is_unlocked = 1 THEN 1 ELSE 0 END) AS unlocked,
                    SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS completed,
                    SUM(CASE WHEN won = 1 THEN 1 ELSE 0 END) AS won,
                    SUM(CASE WHEN layout_image_path IS NOT NULL THEN 1 ELSE 0 END) AS with_layout
                FROM tracks
                GROUP BY COALESCE(race_type, 'Não classificada')
                ORDER BY total DESC, category ASC
                """
            ).fetchall()
            result = []
            for row in rows:
                total = int(row["total"] or 0)
                won = int(row["won"] or 0)
                completed = int(row["completed"] or 0)
                result.append(
                    {
                        "category": row["category"],
                        "total": total,
                        "unlocked": int(row["unlocked"] or 0),
                        "completed": completed,
                        "won": won,
                        "with_layout": int(row["with_layout"] or 0),
                        "completion_pct": round((completed / total) * 100.0, 1) if total else 0.0,
                        "win_pct": round((won / total) * 100.0, 1) if total else 0.0,
                    }
                )
            return result

    def get_progress_by_wristband(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    COALESCE(wristband, 'Não definida') AS wristband,
                    COUNT(*) AS total,
                    SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS completed,
                    SUM(CASE WHEN won = 1 THEN 1 ELSE 0 END) AS won
                FROM tracks
                GROUP BY COALESCE(wristband, 'Não definida')
                ORDER BY total DESC, wristband ASC
                """
            ).fetchall()
            return [
                {
                    "wristband": row["wristband"],
                    "total": int(row["total"] or 0),
                    "completed": int(row["completed"] or 0),
                    "won": int(row["won"] or 0),
                }
                for row in rows
            ]

    def get_car_stats(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT
                    COALESCE(c.name, r.car_name) AS car_name,
                    COUNT(*) AS races,
                    SUM(CASE WHEN r.position_int = 1 THEN 1 ELSE 0 END) AS wins,
                    AVG(CASE WHEN r.position_int IS NOT NULL THEN r.position_int END) AS avg_position,
                    COALESCE(MAX(c.car_class), MAX(r.car_class)) AS car_class,
                    COALESCE(MAX(c.pi), MAX(r.pi)) AS pi
                FROM telemetry_records r
                LEFT JOIN cars c ON c.id = r.car_id
                WHERE COALESCE(c.name, r.car_name) IS NOT NULL
                  AND COALESCE(c.name, r.car_name) != 'Desconhecido'
                GROUP BY COALESCE(c.name, r.car_name)
                ORDER BY races DESC, wins DESC, car_name ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                {
                    "car_name": row["car_name"],
                    "races": int(row["races"] or 0),
                    "wins": int(row["wins"] or 0),
                    "avg_position": round(float(row["avg_position"]), 2) if row["avg_position"] is not None else None,
                    "car_class": row["car_class"],
                    "pi": row["pi"],
                }
                for row in rows
            ]

    def list_runs_with_metrics(self, limit: int = 25) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            runs = conn.execute(
                """
                SELECT id, experiment_name, mode, model_name, device, seed, git_commit,
                       status, started_at, finished_at, duration_seconds, notes
                FROM experiment_runs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for run in runs:
                metrics_rows = conn.execute(
                    "SELECT metric_name, metric_value, step FROM run_metrics WHERE run_id = ? ORDER BY id ASC",
                    (run["id"],),
                ).fetchall()
                metrics: dict[str, float] = {}
                for m in metrics_rows:
                    metrics[m["metric_name"]] = float(m["metric_value"])
                entry = dict(run)
                entry["metrics"] = metrics
                result.append(entry)
            return result

    def _enrich_race_row(self, row_dict: dict[str, Any]) -> dict[str, Any]:
        seconds = parse_time_to_seconds(row_dict.get("final_time"))
        track_label = row_dict.get("canonical_track_name") or row_dict.get("track_name")
        laps = row_dict.get("laps_count")
        if laps is None or int(laps) < 1:
            laps = estimate_laps_count(row_dict.get("final_time"), row_dict.get("best_lap_time"), track_label)
        else:
            laps = int(laps)

        is_circuit = bool((laps is not None and laps > 1) or is_circuit_track_name(track_label))
        dist_km = row_dict.get("distance_km")
        total_distance_km: float | None = None
        avg_speed_kmh: float | None = None

        if dist_km is not None and laps is not None and laps >= 1:
            total_distance_km = round(float(dist_km) * laps, 2)
            if seconds and seconds > 0:
                avg_speed_kmh = round(total_distance_km / (seconds / 3600.0), 1)
        elif dist_km is not None and not is_circuit and seconds and seconds > 0:
            total_distance_km = round(float(dist_km), 2)
            avg_speed_kmh = round(total_distance_km / (seconds / 3600.0), 1)

        row_dict["time_seconds"] = seconds
        row_dict["laps_count"] = laps
        row_dict["is_circuit"] = is_circuit
        row_dict["total_distance_km"] = total_distance_km
        row_dict["avg_speed_kmh"] = avg_speed_kmh
        sp = row_dict.get("screenshot_path")
        row_dict["screenshot_exists"] = bool(sp and (self.workspace_root / sp).exists())
        return row_dict

    def list_races_enriched(
        self,
        only_pending: bool = False,
        query: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if only_pending:
            clauses.append("r.needs_track_review = 1")
        if query:
            like = f"%{query.strip()}%"
            clauses.append(
                "(r.track_name LIKE ? OR COALESCE(t.name, '') LIKE ? OR r.car_name LIKE ? OR COALESCE(c.name, '') LIKE ?)"
            )
            params.extend([like, like, like, like])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)

        with self.db.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    r.*,
                    t.name AS canonical_track_name,
                    t.slug AS track_slug,
                    t.race_type,
                    t.wristband,
                    t.distance_km,
                    c.name AS canonical_car_name,
                    c.slug AS car_slug,
                    c.image_path AS car_image_path,
                    dp.name AS difficulty_profile_name,
                    dp.drivatar_difficulty
                FROM telemetry_records r
                LEFT JOIN tracks t ON t.id = r.track_id
                LEFT JOIN cars c ON c.id = r.car_id
                LEFT JOIN difficulty_profiles dp ON dp.id = r.difficulty_profile_id
                {where_sql}
                ORDER BY r.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()

        return [self._enrich_race_row(dict(row)) for row in rows]

    def list_garage_cars(
        self,
        query: str | None = None,
        car_class: str | None = None,
    ) -> list[dict[str, Any]]:
        """Aggregate rich per-car garage statistics, usage rank, recent races, and duplicate hints."""
        with self.db.transaction() as conn:
            car_rows = [dict(r) for r in conn.execute("SELECT * FROM cars ORDER BY id ASC").fetchall()]
            race_rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT
                        r.id, r.captured_at, r.car_id, r.car_name, r.car_class, r.pi,
                        r.position_int, r.final_time, r.best_lap_time, r.laps_count,
                        t.name AS canonical_track_name, r.track_name, t.distance_km,
                        dp.drivatar_difficulty
                    FROM telemetry_records r
                    LEFT JOIN tracks t ON t.id = r.track_id
                    LEFT JOIN difficulty_profiles dp ON dp.id = r.difficulty_profile_id
                    ORDER BY r.id DESC
                    """
                ).fetchall()
            ]

        races_by_car: dict[int, list[dict[str, Any]]] = {}
        for raw_race in race_rows:
            cid = raw_race.get("car_id")
            if cid is None:
                continue
            races_by_car.setdefault(int(cid), []).append(self._enrich_race_row(raw_race))

        garage: list[dict[str, Any]] = []
        for car in car_rows:
            cid = int(car["id"])
            car_races = races_by_car.get(cid, [])
            total_races = len(car_races)
            wins = sum(1 for r in car_races if r.get("position_int") == 1)
            podiums = sum(1 for r in car_races if r.get("position_int") is not None and int(r["position_int"]) <= 3)
            positions = [int(r["position_int"]) for r in car_races if r.get("position_int") is not None]
            avg_pos = round(sum(positions) / len(positions), 2) if positions else None
            total_time_s = round(sum(float(r["time_seconds"]) for r in car_races if r.get("time_seconds")), 2)

            speed_dist = 0.0
            speed_time_s = 0.0
            for r in car_races:
                if r.get("total_distance_km") and r.get("time_seconds"):
                    speed_dist += float(r["total_distance_km"])
                    speed_time_s += float(r["time_seconds"])
            avg_speed = round(speed_dist / (speed_time_s / 3600.0), 1) if speed_time_s > 0 else None

            win_rate = round((wins / total_races) * 100.0, 1) if total_races > 0 else 0.0
            garage.append(
                {
                    **car,
                    "races": total_races,
                    "wins": wins,
                    "podiums": podiums,
                    "win_rate_pct": win_rate,
                    "avg_position": avg_pos,
                    "total_time_seconds": total_time_s,
                    "avg_speed_kmh": avg_speed,
                    "recent_races": [
                        {
                            "id": r["id"],
                            "track": r.get("canonical_track_name") or r.get("track_name"),
                            "position_int": r.get("position_int"),
                            "final_time": r.get("final_time"),
                            "avg_speed_kmh": r.get("avg_speed_kmh"),
                            "laps_count": r.get("laps_count"),
                            "drivatar_difficulty": r.get("drivatar_difficulty"),
                        }
                        for r in car_races[:6]
                    ],
                }
            )

        # Rank by usage (races DESC, wins DESC, name ASC)
        garage.sort(key=lambda c: (-c["races"], -c["wins"], c["name"].lower()))
        for idx, item in enumerate(garage, start=1):
            item["usage_rank"] = idx

        # Detect possible duplicate cars to help the user merge them easily
        for i, item in enumerate(garage):
            norm_a = normalize_car_text(item["name"])
            comp_a = compact_car_key(item["name"])
            dups: list[dict[str, Any]] = []
            for j, other in enumerate(garage):
                if i == j:
                    continue
                norm_b = normalize_car_text(other["name"])
                comp_b = compact_car_key(other["name"])
                ratio = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
                if comp_a == comp_b or ratio >= 0.72:
                    dups.append({"id": other["id"], "slug": other["slug"], "name": other["name"]})
            item["possible_duplicates"] = dups

        q_norm = (query or "").strip().lower()
        cls_norm = (car_class or "").strip().upper()
        filtered = []
        for item in garage:
            if cls_norm and cls_norm != "ALL" and (item.get("car_class") or "").upper() != cls_norm:
                continue
            if q_norm and q_norm not in item["name"].lower() and q_norm not in item["slug"].lower():
                continue
            filtered.append(item)
        return filtered
