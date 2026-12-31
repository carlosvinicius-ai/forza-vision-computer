"""FastAPI application serving the CV Lab dashboard, CRUD APIs, and visual pipeline inspector."""

from __future__ import annotations

import base64
import json
import shutil
import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from src.core.config import load_experiment_config
from src.core.preprocessing import OpenCVImagePreprocessor
from src.experiments.forza_agent_graph import ForzaExtractionGraph
from src.experiments.forza_telemetry.parser import ForzaTelemetryParser, estimate_laps_count
from src.experiments.forza_telemetry.track_matcher import (
    TrackMatcher,
    normalize_track_text,
    slugify_track_name,
)
from src.models.detectors import OpenCVRaceDetector, PlayerRowDetector
from src.models.ocr import EasyOCRProvider, RapidOCRProvider
from src.persistence import (
    CarRepository,
    DatabaseManager,
    DifficultyProfileRepository,
    TelemetryRepository,
    TrackRepository,
)
from src.persistence.analytics import TelemetryAnalyticsRepository
from src.persistence.repositories import slugify_car_name
from src.web.live_monitor import LiveMonitorManager
from src.web.schemas import (
    CarCreateRequest,
    CarMergeRequest,
    CarUpdateRequest,
    LinkTrackRequest,
    MonitorStartRequest,
    RaceUpdateRequest,
    SimulationRunRequest,
    TrackCreateRequest,
    TrackUpdateRequest,
)


def _load_catalog(catalog_path: Path) -> dict[str, Any]:
    if catalog_path.exists():
        return json.loads(catalog_path.read_text(encoding="utf-8"))
    return {"version": 1, "tracks": []}


def _save_catalog(catalog_path: Path, data: dict[str, Any]) -> None:
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def create_app(
    live_db_path: str | Path = "artifacts/db/cv_lab.sqlite",
    sim_db_path: str | Path = "artifacts/db/cv_lab_simulation.sqlite",
    catalog_path: str | Path = "configs/tracks_catalog.json",
    workspace_root: str | Path = ".",
    monitor_manager: LiveMonitorManager | None = None,
) -> FastAPI:
    root = Path(workspace_root).resolve()
    live_db_file = Path(live_db_path)
    sim_db_file = Path(sim_db_path)
    catalog_file = Path(catalog_path)
    static_dir = Path(__file__).resolve().parent / "static"
    monitor = monitor_manager or LiveMonitorManager(
        live_db_path=live_db_file,
        catalog_path=catalog_file,
        workspace_root=root,
    )

    app = FastAPI(
        title="APEX TELEMETRY — Plataforma de Telemetria Automotiva",
        version="2.0.0",
        description="Painel pessoal de telemetria, captura automática Box / Pit Wall, circuitos e análise de capturas.",
    )

    @app.middleware("http")
    async def no_stale_static_cache(request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        return response

    # Lazy-cached models so startup is instant and inspector runs reuse loaded weights
    _model_lock = threading.Lock()
    _ocr_cache: dict[str, Any] = {}
    _detector_cache: dict[str, OpenCVRaceDetector] = {}
    _sim_state: dict[str, Any] = {"running": False, "last_run_id": None, "last_error": None}

    def get_config() -> dict[str, Any]:
        return load_experiment_config()

    def get_db(source: str = "live") -> DatabaseManager:
        path = sim_db_file if source == "simulation" else live_db_file
        db = DatabaseManager(path)
        db.initialize()
        return db

    def get_detector() -> OpenCVRaceDetector:
        cfg = get_config()
        tpl = str(cfg.get("template_path", "images/final_race/Captura de tela 2026-05-25 205555.png"))
        threshold = float(cfg.get("detection_threshold", 0.55))
        key = f"{tpl}|{threshold}"
        with _model_lock:
            if key not in _detector_cache:
                tpl_path = Path(tpl)
                if not tpl_path.is_absolute():
                    tpl_path = root / tpl_path
                _detector_cache[key] = OpenCVRaceDetector(template_path=tpl_path, threshold=threshold)
            return _detector_cache[key]

    def get_ocr(provider_name: str) -> Any:
        name = provider_name.lower().strip()
        with _model_lock:
            if name not in _ocr_cache:
                if name == "rapidocr":
                    _ocr_cache[name] = RapidOCRProvider()
                elif name == "easyocr":
                    _ocr_cache[name] = EasyOCRProvider(gpu=False)
                else:
                    raise HTTPException(status_code=400, detail=f"Provedor OCR não suportado: {provider_name}")
            return _ocr_cache[name]

    def _safe_media_url(rel_path: str | None) -> str | None:
        if not rel_path:
            return None
        clean = rel_path.replace("\\", "/").lstrip("/")
        if clean.startswith("images/tracks/"):
            return f"/media/tracks/{clean.removeprefix('images/tracks/')}"
        if clean.startswith("images/cars/"):
            return f"/media/cars/{clean.removeprefix('images/cars/')}"
        if clean.startswith("images/final_race/"):
            return f"/media/final_race/{clean.removeprefix('images/final_race/')}"
        if clean.startswith("images/captures/"):
            return f"/media/captures/{clean.removeprefix('images/captures/')}"
        if clean.startswith("dataset/"):
            return f"/media/dataset/{clean.removeprefix('dataset/')}"
        return None

    # Safe static mounts for media directories that exist
    for mount_name, rel_dir in (
        ("tracks", "images/tracks"),
        ("cars", "images/cars"),
        ("final_race", "images/final_race"),
        ("captures", "images/captures"),
        ("dataset", "dataset"),
    ):
        target = root / rel_dir
        target.mkdir(parents=True, exist_ok=True)
        app.mount(f"/media/{mount_name}", StaticFiles(directory=str(target)), name=f"media_{mount_name}")

    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        index_file = static_dir / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Front-end static/index.html ainda não criado.")
        return FileResponse(str(index_file))

    @app.get("/api/dashboard")
    def api_dashboard() -> dict[str, Any]:
        db = get_db("live")
        try:
            analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
            return analytics.get_dashboard_summary()
        finally:
            db.close()

    @app.get("/api/tracks")
    def api_list_tracks(
        race_type: str | None = Query(default=None),
        wristband: str | None = Query(default=None),
        status: str | None = Query(default=None),
        q: str | None = Query(default=None),
    ) -> dict[str, Any]:
        db = get_db("live")
        try:
            repo = TrackRepository(db)
            tracks = repo.list_tracks(
                race_type=race_type or None,
                wristband=wristband or None,
            )
            filtered: list[dict[str, Any]] = []
            query_norm = (q or "").strip().lower()
            for t in tracks:
                st = "won" if t["won"] else ("completed" if t["completed"] else ("unlocked" if t["is_unlocked"] else "locked"))
                if status and status != "all" and st != status:
                    continue
                if query_norm and query_norm not in t["name"].lower() and query_norm not in (t["slug"] or "").lower():
                    continue
                t["status"] = st
                t["layout_url"] = _safe_media_url(t.get("layout_image_path"))
                filtered.append(t)

            categories = sorted({t["race_type"] for t in tracks if t.get("race_type")})
            wristbands = sorted({t["wristband"] for t in tracks if t.get("wristband")})
            return {"tracks": filtered, "categories": categories, "wristbands": wristbands}
        finally:
            db.close()

    @app.post("/api/tracks", status_code=201)
    def api_create_track(payload: TrackCreateRequest) -> dict[str, Any]:
        name = payload.name.strip()
        slug = (payload.slug or slugify_track_name(name)).strip()
        db = get_db("live")
        try:
            repo = TrackRepository(db)
            tid = repo.upsert_track(
                slug=slug,
                name=name,
                race_type=payload.race_type,
                wristband=payload.wristband,
                distance_km=payload.distance_km,
                layout_image_path=payload.layout_image_path,
                is_unlocked=payload.is_unlocked,
                completed=payload.completed or payload.won,
                won=payload.won,
            )
            for alias in payload.aliases:
                norm = normalize_track_text(alias)
                if norm:
                    repo.add_alias(tid, norm, alias, source="manual")

            track = repo.get_track(tid)
        finally:
            db.close()

        cat = _load_catalog(catalog_file)
        tracks_list = cat.setdefault("tracks", [])
        existing = next((item for item in tracks_list if item.get("slug") == slug), None)
        entry = {
            "slug": slug,
            "name": name,
            "race_type": payload.race_type,
            "wristband": payload.wristband,
            "distance_km": payload.distance_km,
            "layout_image_path": payload.layout_image_path,
            "is_unlocked": payload.is_unlocked,
            "completed": payload.completed or payload.won,
            "won": payload.won,
            "aliases": existing.get("aliases", payload.aliases) if existing else payload.aliases,
        }
        if existing is not None:
            existing.update(entry)
        else:
            tracks_list.append(entry)
        _save_catalog(catalog_file, cat)

        assert track is not None
        track["layout_url"] = _safe_media_url(track.get("layout_image_path"))
        return track

    @app.put("/api/tracks/{slug}")
    def api_update_track(slug: str, payload: TrackUpdateRequest) -> dict[str, Any]:
        db = get_db("live")
        try:
            repo = TrackRepository(db)
            existing = repo.get_track_by_slug(slug)
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Pista '{slug}' não encontrada.")

            new_name = payload.name.strip() if payload.name else existing["name"]
            new_race_type = payload.race_type if payload.race_type is not None else existing["race_type"]
            new_wristband = payload.wristband if payload.wristband is not None else existing["wristband"]
            new_distance = payload.distance_km if payload.distance_km is not None else existing["distance_km"]
            new_layout = payload.layout_image_path if payload.layout_image_path is not None else existing["layout_image_path"]
            new_unlocked = payload.is_unlocked if payload.is_unlocked is not None else bool(existing["is_unlocked"])
            new_won = payload.won if payload.won is not None else bool(existing["won"])
            new_completed = payload.completed if payload.completed is not None else bool(existing["completed"])
            if new_won:
                new_completed = True
                new_unlocked = True

            # Direct update so web edits can also toggle flags explicitly if needed
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE tracks
                    SET name = ?, race_type = ?, wristband = ?, distance_km = ?,
                        layout_image_path = ?, is_unlocked = ?, completed = ?, won = ?
                    WHERE slug = ?
                    """,
                    (
                        new_name,
                        new_race_type,
                        new_wristband,
                        new_distance,
                        new_layout,
                        1 if new_unlocked else 0,
                        1 if new_completed else 0,
                        1 if new_won else 0,
                        slug,
                    ),
                )
            updated = repo.get_track_by_slug(slug)
        finally:
            db.close()

        cat = _load_catalog(catalog_file)
        tracks_list = cat.setdefault("tracks", [])
        cat_item = next((item for item in tracks_list if item.get("slug") == slug), None)
        entry = {
            "slug": slug,
            "name": new_name,
            "race_type": new_race_type,
            "wristband": new_wristband,
            "distance_km": new_distance,
            "layout_image_path": new_layout,
            "is_unlocked": new_unlocked,
            "completed": new_completed,
            "won": new_won,
            "aliases": cat_item.get("aliases", []) if cat_item else [],
        }
        if cat_item is not None:
            cat_item.update(entry)
        else:
            tracks_list.append(entry)
        _save_catalog(catalog_file, cat)

        assert updated is not None
        updated["layout_url"] = _safe_media_url(updated.get("layout_image_path"))
        return updated

    @app.post("/api/tracks/{slug}/layout")
    async def api_upload_track_layout(slug: str, file: UploadFile = File(...)) -> dict[str, Any]:
        tracks_dir = root / "images" / "tracks"
        tracks_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(file.filename or "layout.png").suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
            suffix = ".png"
        out_file = tracks_dir / f"{slug}{suffix}"
        with out_file.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        rel_path = f"images/tracks/{out_file.name}"
        return api_update_track(slug, TrackUpdateRequest(layout_image_path=rel_path, is_unlocked=True))

    @app.get("/api/races")
    def api_list_races(
        source: str = Query(default="live", pattern="^(live|simulation)$"),
        only_pending: bool = Query(default=False),
        q: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=500),
    ) -> dict[str, Any]:
        db = get_db(source)
        try:
            analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
            races = analytics.list_races_enriched(only_pending=only_pending, query=q, limit=limit)
            for r in races:
                r["screenshot_url"] = _safe_media_url(r.get("screenshot_path"))
            return {"source": source, "races": races}
        finally:
            db.close()

    @app.post("/api/races/{record_id}/link-track")
    def api_link_race_track(record_id: int, payload: LinkTrackRequest) -> dict[str, Any]:
        db = get_db("live")
        try:
            track_repo = TrackRepository(db)
            tel_repo = TelemetryRepository(db)
            track = track_repo.get_track_by_slug(payload.slug)
            if track is None:
                raise HTTPException(status_code=404, detail=f"Pista '{payload.slug}' não encontrada.")

            with db.transaction() as conn:
                row = conn.execute("SELECT * FROM telemetry_records WHERE id = ?", (record_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail=f"Corrida id={record_id} não encontrada.")

            rec = dict(row)
            tel_repo.update_track_match(record_id, track["id"], confidence=1.0, needs_track_review=False)
            if payload.learn_alias:
                norm = normalize_track_text(rec["track_name"])
                if norm:
                    track_repo.add_alias(track["id"], norm, rec["track_name"], source="web_review")
            if rec["is_valid"] == 1:
                track_repo.mark_progress(track["id"], completed=True, won=(rec["position_int"] == 1))

            return {"ok": True, "record_id": record_id, "track_slug": track["slug"], "track_name": track["name"]}
        finally:
            db.close()

    @app.get("/api/difficulty-profiles")
    def api_list_difficulty_profiles() -> dict[str, Any]:
        db = get_db("live")
        try:
            repo = DifficultyProfileRepository(db)
            return {"profiles": repo.list_profiles()}
        finally:
            db.close()

    @app.put("/api/races/{record_id}")
    def api_update_race(record_id: int, payload: RaceUpdateRequest) -> dict[str, Any]:
        db = get_db("live")
        try:
            tel_repo = TelemetryRepository(db)
            track_repo = TrackRepository(db)
            car_repo = CarRepository(db)
            existing = tel_repo.get_record(record_id)
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Corrida id={record_id} não encontrada.")

            fields: dict[str, Any] = {}
            resolved_track_name = existing["track_name"]

            if payload.track_slug:
                track = track_repo.get_track_by_slug(payload.track_slug)
                if track is None:
                    raise HTTPException(status_code=404, detail=f"Circuito '{payload.track_slug}' não encontrado.")
                fields["track_id"] = track["id"]
                fields["track_match_confidence"] = 1.0
                fields["needs_track_review"] = 0
                resolved_track_name = track["name"]
                if payload.learn_track_alias and existing["track_name"]:
                    norm = normalize_track_text(existing["track_name"])
                    if norm:
                        track_repo.add_alias(track["id"], norm, existing["track_name"], source="web_edit")

            if payload.position_int is not None:
                fields["position_int"] = payload.position_int
                fields["position_raw"] = f"{payload.position_int:02d}"

            if payload.car_class is not None:
                cls_val = payload.car_class.strip().upper()
                fields["car_class"] = None if cls_val in ("", "N/A") else cls_val

            if payload.pi is not None:
                fields["pi"] = payload.pi

            if payload.car_name is not None and payload.car_name.strip():
                car_name = payload.car_name.strip()
                fields["car_name"] = car_name
                car_id = car_repo.resolve_or_create_car(
                    car_name,
                    car_class=fields.get("car_class", existing.get("car_class")),
                    pi=fields.get("pi", existing.get("pi")),
                )
                fields["car_id"] = car_id

            if payload.final_time is not None:
                fields["final_time"] = payload.final_time.strip() or existing["final_time"]

            if payload.best_lap_time is not None:
                fields["best_lap_time"] = payload.best_lap_time.strip() or None

            if payload.laps_count is not None:
                fields["laps_count"] = payload.laps_count
            elif payload.best_lap_time is not None or payload.final_time is not None or payload.track_slug:
                est_laps = estimate_laps_count(
                    fields.get("final_time", existing.get("final_time")),
                    fields.get("best_lap_time", existing.get("best_lap_time")),
                    resolved_track_name,
                )
                if est_laps is not None:
                    fields["laps_count"] = est_laps

            if payload.difficulty_profile_id is not None:
                fields["difficulty_profile_id"] = payload.difficulty_profile_id

            updated = tel_repo.update_record(record_id, fields)
            assert updated is not None

            target_track_id = updated.get("track_id")
            if target_track_id and updated.get("is_valid") == 1:
                track_repo.mark_progress(
                    int(target_track_id),
                    completed=True,
                    won=(updated.get("position_int") == 1),
                )

            analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
            enriched = next(
                (r for r in analytics.list_races_enriched(limit=500) if r["id"] == record_id),
                updated,
            )
            enriched["screenshot_url"] = _safe_media_url(enriched.get("screenshot_path"))
            return {"ok": True, "race": enriched}
        finally:
            db.close()

    # ================= GARAGE / CARS =================
    @app.get("/api/cars")
    def api_list_cars(
        q: str | None = Query(default=None),
        car_class: str | None = Query(default=None),
    ) -> dict[str, Any]:
        db = get_db("live")
        try:
            car_repo = CarRepository(db)
            car_repo.sync_from_telemetry_records()
            analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
            cars = analytics.list_garage_cars(query=q, car_class=car_class)
            for c in cars:
                c["image_url"] = _safe_media_url(c.get("image_path"))
            all_classes = sorted({c["car_class"] for c in car_repo.list_cars() if c.get("car_class")})
            return {"cars": cars, "classes": all_classes}
        finally:
            db.close()

    @app.post("/api/cars", status_code=201)
    def api_create_car(payload: CarCreateRequest) -> dict[str, Any]:
        name = payload.name.strip()
        slug = slugify_car_name(name) or "carro"
        db = get_db("live")
        try:
            repo = CarRepository(db)
            if repo.get_car_by_slug(slug) is not None:
                raise HTTPException(status_code=409, detail=f"O carro '{name}' já está cadastrado.")
            repo.upsert_car(
                slug=slug,
                name=name,
                car_class=payload.car_class,
                pi=payload.pi,
                notes=payload.notes,
            )
            created = repo.get_car_by_slug(slug)
            assert created is not None
            created["image_url"] = _safe_media_url(created.get("image_path"))
            return created
        finally:
            db.close()

    @app.put("/api/cars/{slug}")
    def api_update_car(slug: str, payload: CarUpdateRequest) -> dict[str, Any]:
        db = get_db("live")
        try:
            repo = CarRepository(db)
            updated = repo.update_car(
                slug=slug,
                name=payload.name,
                car_class=payload.car_class,
                pi=payload.pi,
                notes=payload.notes,
                sync_records=True,
            )
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Carro '{slug}' não encontrado.")
            updated["image_url"] = _safe_media_url(updated.get("image_path"))
            return updated
        finally:
            db.close()

    @app.post("/api/cars/{slug}/image")
    async def api_upload_car_image(slug: str, file: UploadFile = File(...)) -> dict[str, Any]:
        cars_dir = root / "images" / "cars"
        cars_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(file.filename or "car.png").suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
            suffix = ".png"
        out_file = cars_dir / f"{slug}{suffix}"
        with out_file.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        rel_path = f"images/cars/{out_file.name}"
        db = get_db("live")
        try:
            repo = CarRepository(db)
            updated = repo.update_car(slug=slug, image_path=rel_path, sync_records=False)
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Carro '{slug}' não encontrado.")
            updated["image_url"] = _safe_media_url(updated.get("image_path"))
            return updated
        finally:
            db.close()

    @app.post("/api/cars/{slug}/merge")
    def api_merge_cars(slug: str, payload: CarMergeRequest) -> dict[str, Any]:
        db = get_db("live")
        try:
            repo = CarRepository(db)
            target = repo.get_car_by_slug(slug)
            source = repo.get_car_by_slug(payload.source_slug)
            if target is None:
                raise HTTPException(status_code=404, detail=f"Carro destino '{slug}' não encontrado.")
            if source is None:
                raise HTTPException(status_code=404, detail=f"Carro origem '{payload.source_slug}' não encontrado.")
            try:
                result = repo.merge_cars(int(source["id"]), int(target["id"]))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            result["target"]["image_url"] = _safe_media_url(result["target"].get("image_path"))
            return result
        finally:
            db.close()

    @app.get("/api/inspector/images")
    def api_inspector_images() -> dict[str, Any]:
        items: list[dict[str, str]] = []
        for group, rel_dir, exts in (
            ("final_race", "images/final_race", (".png", ".jpg", ".jpeg")),
            ("live", "images/captures/live", (".jpg", ".jpeg", ".png")),
        ):
            folder = root / rel_dir
            if not folder.exists():
                continue
            files = sorted((p for p in folder.iterdir() if p.suffix.lower() in exts), reverse=(group == "live"))
            for p in files[:40]:
                rel = f"{rel_dir}/{p.name}"
                items.append(
                    {
                        "group": group,
                        "name": p.name,
                        "rel_path": rel,
                        "url": _safe_media_url(rel) or "",
                    }
                )
        return {"images": items}

    @app.post("/api/inspector/run")
    async def api_inspector_run(
        image_rel_path: str | None = Form(default=None),
        ocr_provider: str = Form(default="rapidocr"),
        compare_both: bool = Form(default=False),
        file: UploadFile | None = File(default=None),
    ) -> dict[str, Any]:
        frame: np.ndarray | None = None
        image_url: str | None = None
        image_name = ""

        if file is not None:
            raw_bytes = await file.read()
            arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            image_name = file.filename or "upload.png"
        elif image_rel_path:
            candidate = (root / image_rel_path).resolve()
            if not str(candidate).startswith(str(root)) or not candidate.exists():
                raise HTTPException(status_code=404, detail="Imagem não encontrada ou caminho inválido.")
            frame = cv2.imread(str(candidate))
            image_url = _safe_media_url(image_rel_path)
            image_name = candidate.name
        else:
            raise HTTPException(status_code=400, detail="Envie um arquivo ou informe image_rel_path.")

        if frame is None:
            raise HTTPException(status_code=400, detail="Não foi possível decodificar a imagem.")

        cfg = get_config()
        detector = get_detector()
        parser = ForzaTelemetryParser(
            target_player=cfg.get("target_player", "CarlinCarlinhus"),
            aliases=cfg.get("target_player_aliases", ["carlin", "carlinhus"]),
        )
        preprocessor = OpenCVImagePreprocessor(mode="baseline")
        row_detector = PlayerRowDetector()

        db = get_db("live")
        try:
            matcher = TrackMatcher(
                TrackRepository(db),
                fuzzy_threshold=float(cfg.get("track_match_threshold", 0.78)),
            )
            providers_to_run = ["rapidocr", "easyocr"] if compare_both else [ocr_provider.lower().strip()]
            results: dict[str, Any] = {}
            for prov_name in providers_to_run:
                ocr = get_ocr(prov_name)
                graph = ForzaExtractionGraph(
                    detector_service=detector,
                    ocr_service=ocr,
                    preprocessor=preprocessor,
                    parser=parser,
                    player_row_detector=row_detector,
                    track_matcher=matcher,
                    table_height_multiplier=float(cfg.get("table_height_multiplier", 14.2)),
                    max_retries=1,
                )
                graph_res = graph.run(frame)
                results[prov_name] = graph_res.to_api_dict()
        finally:
            db.close()

        return {
            "image_name": image_name,
            "image_url": image_url,
            "frame_width": int(frame.shape[1]),
            "frame_height": int(frame.shape[0]),
            "results": results,
        }

    def _run_sim_task(req: SimulationRunRequest) -> None:
        _sim_state["running"] = True
        _sim_state["last_error"] = None
        try:
            from src.experiments.forza_telemetry.runner import run_simulation

            tmp_cfg = get_config()
            tmp_cfg["ocr_provider"] = req.ocr_provider
            tmp_cfg["use_extraction_graph"] = req.use_extraction_graph
            tmp_cfg["detection_threshold"] = req.detection_threshold
            tmp_cfg["simulation"]["db_path"] = str(sim_db_file)
            cfg_out = root / "artifacts" / "debug" / "web_sim_config.json"
            cfg_out.parent.mkdir(parents=True, exist_ok=True)
            cfg_out.write_text(json.dumps(tmp_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
            run_id = run_simulation(config_path=cfg_out)
            _sim_state["last_run_id"] = run_id
        except Exception as exc:
            _sim_state["last_error"] = str(exc)
        finally:
            _sim_state["running"] = False

    @app.get("/api/simulations/runs")
    def api_simulation_runs() -> dict[str, Any]:
        db = get_db("simulation")
        try:
            analytics = TelemetryAnalyticsRepository(db, workspace_root=root)
            return {
                "state": dict(_sim_state),
                "runs": analytics.list_runs_with_metrics(limit=25),
            }
        finally:
            db.close()

    @app.post("/api/simulations/run", status_code=202)
    def api_trigger_simulation(payload: SimulationRunRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
        if _sim_state["running"]:
            raise HTTPException(status_code=409, detail="Já existe uma simulação em execução.")
        background_tasks.add_task(_run_sim_task, payload)
        return {"accepted": True, "message": "Simulação iniciada no banco isolado.", "config": payload.model_dump()}

    # ================= LIVE MONITOR =================
    @app.get("/api/monitor/status")
    def api_monitor_status() -> dict[str, Any]:
        return monitor.get_status()

    @app.post("/api/monitor/start")
    def api_monitor_start(payload: MonitorStartRequest) -> dict[str, Any]:
        try:
            return monitor.start(
                window_title=payload.window_title,
                ocr_provider=payload.ocr_provider,
                detection_threshold=payload.detection_threshold,
                use_extraction_graph=payload.use_extraction_graph,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/monitor/stop")
    def api_monitor_stop() -> dict[str, Any]:
        return monitor.stop()

    @app.get("/api/monitor/last-frame")
    def api_monitor_last_frame() -> Response:
        jpg = monitor.get_last_frame_jpeg(max_width=1024)
        if jpg is None:
            raise HTTPException(status_code=404, detail="Nenhum frame capturado ainda.")
        return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/monitor/snapshot-to-inspector")
    def api_monitor_snapshot_to_inspector(
        window_title: str = Form(default="Xbox"),
        ocr_provider: str = Form(default="rapidocr"),
    ) -> dict[str, Any]:
        frame = monitor.capture_single_frame(window_title=window_title)
        if frame is None:
            raise HTTPException(status_code=404, detail=f"Janela '{window_title}' não encontrada ou minimizada.")

        cfg = get_config()
        detector = get_detector()
        ocr = get_ocr(ocr_provider)
        parser = ForzaTelemetryParser(
            target_player=cfg.get("target_player", "CarlinCarlinhus"),
            aliases=cfg.get("target_player_aliases", ["carlin", "carlinhus"]),
        )
        db = get_db("live")
        try:
            matcher = TrackMatcher(
                TrackRepository(db),
                fuzzy_threshold=float(cfg.get("track_match_threshold", 0.78)),
            )
            graph = ForzaExtractionGraph(
                detector_service=detector,
                ocr_service=ocr,
                preprocessor=OpenCVImagePreprocessor(mode="baseline"),
                parser=parser,
                player_row_detector=PlayerRowDetector(),
                track_matcher=matcher,
                table_height_multiplier=float(cfg.get("table_height_multiplier", 14.2)),
                max_retries=1,
            )
            graph_res = graph.run(frame)
        finally:
            db.close()

        ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        data_url = f"data:image/jpeg;base64,{base64.b64encode(enc.tobytes()).decode('ascii')}" if ok else None

        return {
            "image_name": f"live_snapshot_{window_title}.jpg",
            "image_url": data_url,
            "frame_width": int(frame.shape[1]),
            "frame_height": int(frame.shape[0]),
            "results": {ocr_provider.lower().strip(): graph_res.to_api_dict()},
        }

    return app


app = create_app()
