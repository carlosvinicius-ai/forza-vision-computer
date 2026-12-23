"""Read-only SQLite analytics queries for the CV Lab dashboard and progress tracking."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from src.persistence.database import DatabaseManager

_TIME_RE = re.compile(r"^(\d{1,2})[:\.](\d{2})[:\.,](\d{2,3})$")


def parse_time_to_seconds(time_str: str | None) -> float | None:
    """Convert Forza time strings like '02:42.496' or '02.16.30' to seconds."""
    if not time_str:
        return None
    match = _TIME_RE.match(time_str.strip())
    if not match:
        return None
    minutes = int(match.group(1))
    seconds = int(match.group(2))
    frac_str = match.group(3)
    if len(frac_str) == 2:
        frac = int(frac_str) / 100.0
    else:
        frac = int(frac_str) / 1000.0
    total = minutes * 60 + seconds + frac
    return round(total, 3) if total > 0 else None


class TelemetryAnalyticsRepository:
    """Centralized read-only analytics over telemetry_records, tracks, and experiment_runs."""

    def __init__(self, db: DatabaseManager, workspace_root: str | Path = ".") -> None:
        self.db = db
        self.workspace_root = Path(workspace_root)

    def get_dashboard_summary(self) -> dict[str, Any]:
        with self.db.transaction() as conn:
            race_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_races,
                    SUM(CASE WHEN is_valid = 1 THEN 1 ELSE 0 END) AS valid_races,
                    SUM(CASE WHEN is_valid = 1 AND position_int = 1 THEN 1 ELSE 0 END) AS total_wins,
                    SUM(CASE WHEN is_valid = 1 AND position_int IS NOT NULL AND position_int <= 3 THEN 1 ELSE 0 END) AS total_podiums,
                    SUM(CASE WHEN needs_track_review = 1 THEN 1 ELSE 0 END) AS pending_reviews,
                    COUNT(DISTINCT CASE WHEN car_name IS NOT NULL AND car_name != 'Desconhecido' THEN car_name END) AS distinct_cars
                FROM telemetry_records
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
                    car_name,
                    COUNT(*) AS races,
                    SUM(CASE WHEN position_int = 1 THEN 1 ELSE 0 END) AS wins,
                    AVG(CASE WHEN position_int IS NOT NULL THEN position_int END) AS avg_position,
                    MAX(car_class) AS car_class,
                    MAX(pi) AS pi
                FROM telemetry_records
                WHERE car_name IS NOT NULL AND car_name != 'Desconhecido'
                GROUP BY car_name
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
            clauses.append("(r.track_name LIKE ? OR COALESCE(t.name, '') LIKE ? OR r.car_name LIKE ?)")
            params.extend([like, like, like])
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
                    t.distance_km
                FROM telemetry_records r
                LEFT JOIN tracks t ON t.id = r.track_id
                {where_sql}
                ORDER BY r.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()

        enriched: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            seconds = parse_time_to_seconds(d.get("final_time"))
            d["time_seconds"] = seconds
            if seconds and d.get("distance_km"):
                d["avg_speed_kmh"] = round(float(d["distance_km"]) / (seconds / 3600.0), 1)
            else:
                d["avg_speed_kmh"] = None
            sp = d.get("screenshot_path")
            d["screenshot_exists"] = bool(sp and (self.workspace_root / sp).exists())
            enriched.append(d)
        return enriched
