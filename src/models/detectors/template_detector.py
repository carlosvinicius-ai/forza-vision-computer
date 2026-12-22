"""OpenCV template-matching detector for Forza end-of-race screens."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np


class OpenCVRaceDetector:
    """Detects leaderboard headers via multi-resolution grayscale template matching."""

    def __init__(
        self,
        template_path: str | Path | None = None,
        threshold: float = 0.55,
        cooldown_period: float = 10.0,
        min_retry_interval: float = 2.5,
    ) -> None:
        self._threshold = threshold
        self.template: np.ndarray | None = None
        self.cooldown_period = cooldown_period
        self.min_retry_interval = min_retry_interval
        self.last_trigger_time = 0.0
        self.is_active = False

        if template_path:
            self.load_template(template_path)

    @property
    def threshold(self) -> float:
        return self._threshold

    def _resolve_template_path(self, template_path: str | Path) -> Path | None:
        candidate = Path(template_path)
        if candidate.exists():
            return candidate

        filename = candidate.name
        fallback_candidates = [
            Path("images") / "templates" / filename,
            Path("images") / "final_race" / filename,
            Path("imagens") / filename,
            Path("imagens") / "Final Corrida" / filename,
        ]
        for alt in fallback_candidates:
            if alt.exists():
                print(f"[Info] Imagem de template localizada dinamicamente em: {alt.as_posix()}")
                return alt
        return None

    def load_template(self, template_path: str | Path) -> None:
        """Load grayscale template image and crop leaderboard header when 1080p full screen."""
        resolved = self._resolve_template_path(template_path)
        full_template = cv2.imread(str(resolved), cv2.IMREAD_GRAYSCALE) if resolved else None

        if full_template is None:
            print(f"[Erro] Falha ao carregar imagem de template: {template_path}")
            return

        _, w = full_template.shape
        if w in (1919, 1920):
            self.template = full_template[210:270, 280:1630]
            print("[Info] Sub-template do cabeçalho verde recortado com sucesso do print de tela cheia.")
        else:
            self.template = full_template
            print(f"[Info] Template carregado com sucesso ({self.template.shape[1]}x{self.template.shape[0]} px).")

    def detect_by_template(
        self,
        frame: np.ndarray,
    ) -> tuple[bool, float, tuple[int, int] | None, tuple[int, int] | None]:
        """Run normalized cross-correlation template matching scaled to the active frame resolution."""
        if self.template is None:
            return False, 0.0, None, None

        gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h_frame, w_frame = gray_frame.shape

        h_temp, w_temp = self.template.shape
        scale_x = w_frame / 1920.0
        scale_y = h_frame / 1080.0

        new_w = max(1, min(int(w_temp * scale_x), w_frame - 1))
        new_h = max(1, min(int(h_temp * scale_y), h_frame - 1))

        resized_template = cv2.resize(self.template, (new_w, new_h), interpolation=cv2.INTER_AREA)

        res = cv2.matchTemplate(gray_frame, resized_template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)

        detected = max_val >= self._threshold
        return detected, float(max_val), max_loc, resized_template.shape

    def process_frame(
        self,
        frame: np.ndarray,
    ) -> tuple[bool, tuple[int, int, int, int] | None]:
        """Evaluate frame and manage cooldown for single-trigger OCR activation."""
        current_time = time.time()
        detected, score, max_loc, t_shape = self.detect_by_template(frame)

        if self.is_active:
            if not detected and (current_time - self.last_trigger_time > self.cooldown_period):
                self.is_active = False
            return False, None

        if detected and max_loc is not None and t_shape is not None:
            if current_time - self.last_trigger_time < self.min_retry_interval:
                return False, None
            self.is_active = True
            self.last_trigger_time = current_time
            print("\n[GATILHO] Tela de classificação final detectada!")
            print(f"  - Score de template matching: {score:.4f} (mínimo configurado: {self._threshold})")
            return True, (max_loc[0], max_loc[1], t_shape[1], t_shape[0])

        return False, None

    def report_ocr_status(self, success: bool) -> None:
        """Reset active state on incomplete OCR extraction so a retry is allowed."""
        if not success:
            print("[Detector] Telemetria vazia ou incompleta detectada. Permitindo nova captura em breve...")
            self.is_active = False
