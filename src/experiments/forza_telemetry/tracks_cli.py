"""CLI for managing the Forza tracks catalog, pending OCR reviews, and progress."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.experiments.forza_telemetry.track_matcher import (
    normalize_track_text,
    slugify_track_name,
)
from src.persistence import DatabaseManager, TelemetryRepository, TrackRepository
from src.persistence.migrations.sync_tracks import (
    backfill_telemetry_tracks,
    sync_catalog_to_sqlite,
)

DEFAULT_LIVE_DB = "artifacts/db/cv_lab.sqlite"
DEFAULT_CATALOG = "configs/tracks_catalog.json"


def _cmd_list(args: argparse.Namespace) -> None:
    db = DatabaseManager(args.db)
    db.initialize()
    tracks = TrackRepository(db).list_tracks(race_type=args.race_type, wristband=args.wristband)
    db.close()

    if not tracks:
        print("Nenhuma pista encontrada.")
        return

    print(f"Total de pistas: {len(tracks)}\n")
    for t in tracks:
        status = "WIN" if t["won"] else ("OK" if t["completed"] else ("OPEN" if t["is_unlocked"] else "LOCKED"))
        dist = f"{t['distance_km']:.1f} km" if t["distance_km"] is not None else "-"
        wb = t["wristband"] or "-"
        rtype = t["race_type"] or "-"
        layout = "sim" if t["layout_image_path"] else "não"
        print(f"  [{status:6}] {t['name']} ({t['slug']}) | {rtype} | {wb} | {dist} | traçado: {layout}")


def _cmd_pending(args: argparse.Namespace) -> None:
    db = DatabaseManager(args.db)
    db.initialize()
    pending = TelemetryRepository(db).list_pending_track_reviews()
    db.close()

    if not pending:
        print("Nenhuma pista pendente de revisão!")
        return

    print(f"Corridas com pista pendente de revisão ({len(pending)}):\n")
    for row in pending:
        print(
            f"  record_id={row['id']} | {row['captured_at']} | OCR='{row['track_name']}' "
            f"| carro={row['car_name']} | tempo={row['final_time']}"
        )


def _cmd_link(args: argparse.Namespace) -> None:
    db = DatabaseManager(args.db)
    db.initialize()
    track_repo = TrackRepository(db)
    tel_repo = TelemetryRepository(db)

    track = track_repo.get_track_by_slug(args.slug)
    if track is None:
        print(f"[Erro] Pista com slug '{args.slug}' não encontrada no banco.")
        db.close()
        return

    records = [r for r in tel_repo.list_records() if r["id"] == args.record_id]
    if not records:
        print(f"[Erro] Registro de telemetria id={args.record_id} não encontrado.")
        db.close()
        return

    rec = records[0]
    raw_name = rec["track_name"]
    tel_repo.update_track_match(rec["id"], track["id"], confidence=1.0, needs_track_review=False)

    if args.learn_alias:
        norm = normalize_track_text(raw_name)
        track_repo.add_alias(track["id"], norm, raw_name, source="ocr_review")
        print(f"[Alias] Aprendido '{raw_name}' -> '{track['name']}'.")

    if rec["source_type"] == "live" and rec["is_valid"] == 1:
        track_repo.mark_progress(track["id"], completed=True, won=(rec["position_int"] == 1))

    db.close()
    print(f"[OK] Registro id={rec['id']} vinculado a '{track['name']}'.")


def _cmd_add(args: argparse.Namespace) -> None:
    name = args.name.strip()
    slug = (args.slug or slugify_track_name(name)).strip()

    db = DatabaseManager(args.db)
    db.initialize()
    track_repo = TrackRepository(db)
    tid = track_repo.upsert_track(
        slug=slug,
        name=name,
        race_type=args.race_type,
        wristband=args.wristband,
        distance_km=args.distance_km,
        layout_image_path=args.layout_image,
        is_unlocked=not args.locked,
        completed=args.completed,
        won=args.won,
    )
    db.close()

    catalog_file = Path(args.catalog)
    if catalog_file.exists():
        data = json.loads(catalog_file.read_text(encoding="utf-8"))
        tracks = data.setdefault("tracks", [])
        existing = next((t for t in tracks if t.get("slug") == slug), None)
        entry = {
            "slug": slug,
            "name": name,
            "race_type": args.race_type,
            "wristband": args.wristband,
            "distance_km": args.distance_km,
            "layout_image_path": args.layout_image,
            "is_unlocked": not args.locked,
            "completed": args.completed or args.won,
            "won": args.won,
            "aliases": existing.get("aliases", []) if existing else [],
        }
        if existing is not None:
            existing.update(entry)
        else:
            tracks.append(entry)
        catalog_file.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"[OK] Pista '{name}' (slug='{slug}', id={tid}) salva no SQLite e no catálogo.")


def _cmd_sync(args: argparse.Namespace) -> None:
    tracks_synced, aliases_added = sync_catalog_to_sqlite(args.catalog, args.db)
    total, matched, pending, ok = backfill_telemetry_tracks(
        args.db,
        update_progress=(not args.no_progress),
    )
    print(f"[Sync] Pistas: {tracks_synced} | Novos aliases: {aliases_added}")
    print(f"[Backfill] Vinculadas: {matched}/{total} | Pendentes: {pending} | Integridade: {'OK' if ok else 'FALHOU'}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Gerenciador do catálogo de pistas do Forza (SQLite)")
    parser.add_argument("--db", default=DEFAULT_LIVE_DB, help="Caminho do banco SQLite")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="Caminho do tracks_catalog.json")

    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="Lista pistas cadastradas e progresso")
    p_list.add_argument("--race-type", default=None)
    p_list.add_argument("--wristband", default=None)
    p_list.set_defaults(func=_cmd_list)

    p_pending = sub.add_parser("pending", help="Lista corridas com pista não identificada")
    p_pending.set_defaults(func=_cmd_pending)

    p_link = sub.add_parser("link", help="Vincula um registro pendente a uma pista existente")
    p_link.add_argument("--record-id", type=int, required=True)
    p_link.add_argument("--slug", required=True)
    p_link.add_argument("--no-alias", dest="learn_alias", action="store_false", default=True)
    p_link.set_defaults(func=_cmd_link)

    p_add = sub.add_parser("add", help="Cadastra ou atualiza uma pista no catálogo e no SQLite")
    p_add.add_argument("--name", required=True)
    p_add.add_argument("--slug", default=None)
    p_add.add_argument("--race-type", default=None)
    p_add.add_argument("--wristband", default=None)
    p_add.add_argument("--distance-km", type=float, default=None)
    p_add.add_argument("--layout-image", default=None)
    p_add.add_argument("--locked", action="store_true")
    p_add.add_argument("--completed", action="store_true")
    p_add.add_argument("--won", action="store_true")
    p_add.set_defaults(func=_cmd_add)

    p_sync = sub.add_parser("sync", help="Sincroniza tracks_catalog.json -> SQLite e roda backfill")
    p_sync.add_argument("--no-progress", action="store_true")
    p_sync.set_defaults(func=_cmd_sync)

    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
