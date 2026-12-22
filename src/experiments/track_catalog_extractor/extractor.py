"""Extracts 5x3 Forza menu track cards, circuit drawings, and status flags from screenshots."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from src.experiments.forza_telemetry.track_matcher import (
    TrackMatcher,
    normalize_track_text,
    slugify_track_name,
)
from src.models.ocr import EasyOCRProvider
from src.persistence import DatabaseManager, TrackRepository

# Proportional coordinates for the 5x3 card grid in Forza Horizon menu screenshots
GRID_X_START = 0.045
GRID_X_END = 0.978
GRID_Y_START = 0.190
GRID_Y_END = 0.962
GRID_COLS = 5
GRID_ROWS = 3

DISTANCE_PATTERN = re.compile(r"(\d+[.,]\d+)\s*km", re.IGNORECASE)


def _detect_card_visual_flags(drawing_bgr: np.ndarray) -> tuple[bool, bool]:
    """
    Analyze the circuit drawing ROI using HSV color masks:
    - is_unlocked: detects colored route pixels (blue road, red drag, orange dirt, green CC, purple street)
      while excluding the bottom-left 'H' badge area of locked cards.
    - has_trophy: detects golden trophy badge in the lower-center of the drawing area.
    """
    h_full, w_full = drawing_bgr.shape[:2]
    inner = drawing_bgr[int(h_full * 0.06) : int(h_full * 0.94), int(w_full * 0.06) : int(w_full * 0.94)]
    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    h_img, w_img = inner.shape[:2]

    # High-saturation mask captures all Forza route colors (blue, orange, green, purple, red)
    route_mask = cv2.inRange(hsv, np.array([0, 95, 70]), np.array([179, 255, 255]))
    # Exclude bottom-left corner where locked cards display the yellow '100 H' / '250 H' badge
    route_mask[int(h_img * 0.72) :, : int(w_img * 0.35)] = 0
    route_pixels = int(cv2.countNonZero(route_mask))
    total_pixels = max(1, h_img * w_img)
    is_unlocked = (route_pixels / total_pixels) >= 0.004

    # Golden trophy icon sits in bottom-center of the drawing box (y: 55%..98%, x: 25%..75%)
    trophy_roi = hsv[int(h_img * 0.55) : int(h_img * 0.98), int(w_img * 0.25) : int(w_img * 0.75)]
    gold_mask = cv2.inRange(trophy_roi, np.array([15, 90, 100]), np.array([35, 255, 255]))
    trophy_ratio = cv2.countNonZero(gold_mask) / max(1, trophy_roi.shape[0] * trophy_roi.shape[1])
    has_trophy = trophy_ratio >= 0.04

    return is_unlocked, has_trophy


def _parse_card_texts(
    drawing_texts: list[str],
    footer_texts: list[str],
) -> dict[str, Any]:
    """Extract distance_km, raw title, wristband, and whether this is a 'Vença ...' card."""
    distance_km: float | None = None
    for text in drawing_texts + footer_texts:
        match = DISTANCE_PATTERN.search(text)
        if match:
            try:
                distance_km = float(match.group(1).replace(",", "."))
                break
            except ValueError:
                pass

    cleaned_footer = []
    for line in footer_texts:
        s = line.strip()
        if len(s) < 4:
            continue
        if DISTANCE_PATTERN.search(s) or re.match(r"^\d+[.,]\d+\s*k", s, re.IGNORECASE):
            continue
        cleaned_footer.append(s)

    title_raw = cleaned_footer[0] if cleaned_footer else ""
    wristband = cleaned_footer[1] if len(cleaned_footer) > 1 else None

    norm_title = normalize_track_text(title_raw)
    is_win_card = norm_title.startswith(("venca ", "jenca "))
    base_title = re.sub(r"^[vj]en[cç]a\s+(?:o|a|0)\s+", "", title_raw, flags=re.IGNORECASE).strip()
    is_truncated = "..." in title_raw or title_raw.endswith((".", "_"))

    return {
        "title_raw": title_raw,
        "base_title": base_title,
        "wristband": wristband,
        "distance_km": distance_km,
        "is_win_card": is_win_card,
        "is_truncated": is_truncated,
    }


def extract_menu_cards(
    image_path: str | Path,
    race_type: str | None = None,
    output_tracks_dir: str | Path = "images/tracks",
    output_draft_dir: str | Path = "artifacts/extracted_cards",
    db_path: str | Path | None = "artifacts/db/cv_lab.sqlite",
    catalog_path: str | Path | None = "configs/tracks_catalog.json",
    ocr_provider: Any = None,
    apply_layouts_to_catalog: bool = True,
) -> list[dict[str, Any]]:
    """
    Slice a 5x3 Forza menu screenshot into cards, extract circuit layout drawings,
    read OCR metadata, and optionally attach layout_image_path to matching catalog tracks.
    """
    img_file = Path(image_path)
    frame = cv2.imread(str(img_file))
    if frame is None:
        raise FileNotFoundError(f"Não foi possível carregar imagem: {img_file}")

    h_img, w_img = frame.shape[:2]
    tracks_out = Path(output_tracks_dir)
    draft_out = Path(output_draft_dir)
    tracks_out.mkdir(parents=True, exist_ok=True)
    draft_out.mkdir(parents=True, exist_ok=True)

    ocr = ocr_provider or EasyOCRProvider(gpu=False)

    matcher: TrackMatcher | None = None
    track_repo: TrackRepository | None = None
    db: DatabaseManager | None = None
    if db_path and Path(db_path).exists():
        db = DatabaseManager(db_path)
        db.initialize()
        track_repo = TrackRepository(db)
        matcher = TrackMatcher(track_repo, fuzzy_threshold=0.72)

    cell_w = (GRID_X_END - GRID_X_START) * w_img / GRID_COLS
    cell_h = (GRID_Y_END - GRID_Y_START) * h_img / GRID_ROWS

    extracted: list[dict[str, Any]] = []
    layout_updates: dict[str, str] = {}

    for row in range(GRID_ROWS):
        for col in range(GRID_COLS):
            x1 = int(GRID_X_START * w_img + col * cell_w)
            y1 = int(GRID_Y_START * h_img + row * cell_h)
            x2 = int(x1 + cell_w)
            y2 = int(y1 + cell_h)

            # Trim outer cell gap/border slightly
            pad_x = int(cell_w * 0.025)
            pad_y = int(cell_h * 0.025)
            card = frame[y1 + pad_y : y2 - pad_y, x1 + pad_x : x2 - pad_x]
            ch, cw = card.shape[:2]

            drawing_roi = card[0 : int(ch * 0.74), 0:cw]
            footer_roi = card[int(ch * 0.75) : ch, 0:cw]

            is_unlocked, has_trophy = _detect_card_visual_flags(drawing_roi)

            footer_up = cv2.resize(cv2.cvtColor(footer_roi, cv2.COLOR_BGR2GRAY), None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            dist_roi = drawing_roi[int(drawing_roi.shape[0] * 0.75) :, int(drawing_roi.shape[1] * 0.55) :]
            dist_up = cv2.resize(cv2.cvtColor(dist_roi, cv2.COLOR_BGR2GRAY), None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)

            footer_texts = ocr.extract_text(footer_up)
            dist_texts = ocr.extract_text(dist_up)
            parsed = _parse_card_texts(dist_texts, footer_texts)

            matched_slug: str | None = None
            matched_name: str | None = None
            if matcher is not None and parsed["base_title"]:
                query = parsed["base_title"].rstrip(".")
                match = matcher.match(query)
                if match.matched:
                    matched_slug = match.slug
                    matched_name = match.canonical_name
                else:
                    # Prefix match for truncated menu titles ending with '...' or '_'
                    norm_prefix = normalize_track_text(query)
                    if len(norm_prefix) >= 10:
                        for t in track_repo.list_tracks():
                            if normalize_track_text(t["name"]).startswith(norm_prefix):
                                matched_slug = t["slug"]
                                matched_name = t["name"]
                                break

            saved_layout_path: str | None = None
            # Prefer clean base card (without trophy overlay) as the canonical circuit layout
            if is_unlocked and not parsed["is_win_card"] and not has_trophy:
                slug = matched_slug or slugify_track_name(parsed["base_title"] or f"card_r{row}_c{col}")
                layout_file = tracks_out / f"{slug}.png"
                cv2.imwrite(str(layout_file), drawing_roi)
                saved_layout_path = layout_file.as_posix()
                if matched_slug:
                    layout_updates[matched_slug] = saved_layout_path

            extracted.append(
                {
                    "row": row,
                    "col": col,
                    "race_type": race_type,
                    "matched_slug": matched_slug,
                    "matched_name": matched_name,
                    "is_unlocked": is_unlocked,
                    "has_trophy": has_trophy,
                    "layout_image_path": saved_layout_path,
                    **parsed,
                }
            )

    draft_path = draft_out / f"{img_file.stem}_cards.json"
    draft_path.write_text(json.dumps(extracted, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if apply_layouts_to_catalog and layout_updates:
        if track_repo is not None:
            for slug, lpath in layout_updates.items():
                existing = track_repo.get_track_by_slug(slug)
                if existing:
                    track_repo.upsert_track(
                        slug=slug,
                        name=existing["name"],
                        layout_image_path=lpath,
                    )
        if catalog_path and Path(catalog_path).exists():
            cat_file = Path(catalog_path)
            cat_data = json.loads(cat_file.read_text(encoding="utf-8"))
            for item in cat_data.get("tracks", []):
                if item.get("slug") in layout_updates:
                    item["layout_image_path"] = layout_updates[item["slug"]]
            cat_file.write_text(json.dumps(cat_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if db is not None:
        db.close()

    print(f"[Extractor] {len(extracted)} cards analisados | {len(layout_updates)} traçados vinculados ao catálogo.")
    print(f"[Extractor] Rascunho salvo em: {draft_path.as_posix()}")
    return extracted


def main() -> None:
    parser = argparse.ArgumentParser(description="Extrai cards e traçados das telas de menu do Forza")
    parser.add_argument("image", help="Caminho da imagem da tela de menu (grade 5x3)")
    parser.add_argument("--race-type", default=None, help="Categoria da tela (ex.: 'Corrida de Estrada')")
    parser.add_argument("--db", default="artifacts/db/cv_lab.sqlite")
    parser.add_argument("--catalog", default="configs/tracks_catalog.json")
    args = parser.parse_args()

    extract_menu_cards(
        image_path=args.image,
        race_type=args.race_type,
        db_path=args.db,
        catalog_path=args.catalog,
    )


if __name__ == "__main__":
    main()
