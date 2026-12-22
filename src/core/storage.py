"""Artifact and image file storage returning portable relative paths."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np


class ArtifactStorage:
    """Handles saving captures, dataset image crops, and debug artifacts to disk."""

    def __init__(self, workspace_root: str | Path = ".") -> None:
        self.workspace_root = Path(workspace_root).resolve()

    def _to_portable_path(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(self.workspace_root).as_posix()
        except ValueError:
            return path.as_posix()

    def save_capture(
        self,
        frame: np.ndarray,
        captures_dir: str | Path,
        prefix: str = "race",
        extension: str = "jpg",
        timestamp: str | None = None,
    ) -> str:
        """Save a captured frame and return its portable relative path."""
        target_dir = Path(captures_dir)
        if not target_dir.is_absolute():
            target_dir = self.workspace_root / target_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        stamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
        filepath = target_dir / f"{prefix}_{stamp}.{extension}"
        cv2.imwrite(str(filepath), frame)
        return self._to_portable_path(filepath)

    def save_dataset_images(
        self,
        frame: np.ndarray,
        track_roi: np.ndarray,
        table_roi: np.ndarray,
        dataset_dir: str | Path,
        timestamp: str | None = None,
    ) -> dict[str, str]:
        """Save full frame and ROI crops for a dataset sample and return relative paths."""
        base_dir = Path(dataset_dir)
        if not base_dir.is_absolute():
            base_dir = self.workspace_root / base_dir

        img_dir = base_dir / "imagens"
        roi_track_dir = base_dir / "rois_pista"
        roi_table_dir = base_dir / "rois_tabela"
        for directory in (img_dir, roi_track_dir, roi_table_dir):
            directory.mkdir(parents=True, exist_ok=True)

        stamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
        full_path = img_dir / f"race_{stamp}.png"
        track_path = roi_track_dir / f"track_{stamp}.png"
        table_path = roi_table_dir / f"table_{stamp}.png"

        cv2.imwrite(str(full_path), frame)
        cv2.imwrite(str(track_path), track_roi)
        cv2.imwrite(str(table_path), table_roi)

        return {
            "full_image_path": self._to_portable_path(full_path),
            "track_roi_path": self._to_portable_path(track_path),
            "table_roi_path": self._to_portable_path(table_path),
        }

    def save_debug_images(
        self,
        images: dict[str, np.ndarray],
        debug_dir: str | Path = "artifacts/debug",
    ) -> dict[str, str]:
        """Save temporary debug/calibration images into the designated debug directory."""
        target_dir = Path(debug_dir)
        if not target_dir.is_absolute():
            target_dir = self.workspace_root / target_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        saved: dict[str, str] = {}
        for filename, img in images.items():
            filepath = target_dir / filename
            try:
                cv2.imwrite(str(filepath), img)
                saved[filename] = self._to_portable_path(filepath)
            except Exception as exc:
                print(f"[Aviso] Falha ao salvar imagem de debug '{filename}': {exc}")
        return saved
