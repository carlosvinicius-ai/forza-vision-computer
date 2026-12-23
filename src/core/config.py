"""Centralized JSON configuration loading with safe defaults and legacy fallback."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = "configs/forza_telemetry.json"
LEGACY_CONFIG_PATH = "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "experiment_name": "forza_telemetry",
    "window_title": "Xbox",
    "target_player": "CarlinCarlinhus",
    "target_player_aliases": ["carlin", "carlinhus"],
    "detection_threshold": 0.55,
    "table_height_multiplier": 14.2,
    "use_extraction_graph": True,
    "template_path": "images/final_race/Captura de tela 2026-05-25 205555.png",
    "ocr_provider": "rapidocr",
    "ocr_gpu": False,
    "google_credentials_path": "credentials.json",
    "debug_dir": "artifacts/debug",
    "save_debug_images": True,
    "live": {
        "db_path": "artifacts/db/cv_lab.sqlite",
        "captures_dir": "images/captures/live",
        "dataset_dir": "dataset",
        "dataset_name": "forza_end_race",
        "save_dataset": True,
    },
    "simulation": {
        "db_path": "artifacts/db/cv_lab_simulation.sqlite",
        "captures_dir": "images/captures/simulation",
        "dataset_dir": "artifacts/datasets/simulation",
        "dataset_name": "forza_simulation",
        "save_dataset": True,
        "input_images_dir": "images/final_race",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_experiment_config(
    config_path: str | Path | None = None,
    fallback_path: str | Path = LEGACY_CONFIG_PATH,
) -> dict[str, Any]:
    """Load experiment config from primary path, falling back to legacy config.json or defaults."""
    candidates: list[Path] = []
    if config_path is not None:
        candidates.append(Path(config_path))
    else:
        candidates.append(Path(DEFAULT_CONFIG_PATH))
        candidates.append(Path(fallback_path))

    for candidate in candidates:
        if candidate.exists():
            try:
                with candidate.open("r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict):
                    return _deep_merge(DEFAULT_CONFIG, loaded)
            except Exception as exc:
                print(f"[Erro] Falha ao carregar {candidate}: {exc}")

    return copy.deepcopy(DEFAULT_CONFIG)
