"""Multi-stage OpenCV detector for Forza end-of-race screens with reward/penalty adaptation."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from src.models.detectors.player_row_detector import PlayerRowDetector


class OpenCVRaceDetector:
    """
    Detects Forza Horizon leaderboard headers via:
      1. Multi-template grayscale normalized cross-correlation (Sprint + Circuit headers)
      2. Spatial ROI Gate restricting search to the screen band where the header lives
      3. Fast structural verification (< 3 ms, zero OCR): chartreuse header HSV ratio
         and highlighted player row presence
      4. Consecutive-frame confirmation (`confirm_frames`)
      5. Online reward/penalty score that dynamically raises threshold on false positives
         and slowly relaxes it back to base_threshold on confirmed true positives.
    """

    def __init__(
        self,
        template_path: str | Path | None = None,
        threshold: float = 0.55,
        cooldown_period: float = 10.0,
        min_retry_interval: float = 2.5,
        extra_template_paths: Sequence[str | Path] | None = None,
        structural_verification: bool = False,
        header_lime_min_ratio: float = 0.35,
        confirm_frames: int = 1,
        use_spatial_roi: bool = True,
        require_player_row: bool = False,
        reward_points: float = 1.0,
        penalty_points: float = 2.0,
        threshold_step_up: float = 0.02,
        threshold_step_down: float = 0.005,
        max_threshold: float = 0.88,
        player_row_detector: PlayerRowDetector | None = None,
    ) -> None:
        self._base_threshold = float(threshold)
        self._threshold = float(threshold)
        self.template: np.ndarray | None = None
        self.templates: list[np.ndarray] = []
        self.cooldown_period = float(cooldown_period)
        self.min_retry_interval = float(min_retry_interval)
        self.structural_verification = bool(structural_verification)
        self.header_lime_min_ratio = float(header_lime_min_ratio)
        self.confirm_frames = max(1, int(confirm_frames))
        self.use_spatial_roi = bool(use_spatial_roi)
        self.require_player_row = bool(require_player_row)
        self.player_row_detector = player_row_detector or PlayerRowDetector()

        # Reward / penalty adaptation state
        self.reward_points = float(reward_points)
        self.penalty_points = float(penalty_points)
        self.threshold_step_up = float(threshold_step_up)
        self.threshold_step_down = float(threshold_step_down)
        self.max_threshold = float(max_threshold)
        self.reward_score: float = 0.0
        self.true_positives: int = 0
        self.false_positives: int = 0
        self.structural_rejections: int = 0
        self._consecutive_hits: int = 0

        self.last_trigger_time = 0.0
        self.is_active = False

        if template_path:
            self.load_template(template_path)
        if extra_template_paths:
            for extra in extra_template_paths:
                self.add_extra_template(extra)

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def base_threshold(self) -> float:
        return self._base_threshold

    def _resolve_template_path(self, template_path: str | Path) -> Path | None:
        candidate = Path(template_path)
        if candidate.exists():
            return candidate

        filename = candidate.name
        fallback_candidates = [
            Path("images") / "templates" / filename,
            Path("images") / "final_race" / filename,
            Path("images") / "captures" / "live" / filename,
            Path("imagens") / filename,
            Path("imagens") / "Final Corrida" / filename,
        ]
        for alt in fallback_candidates:
            if alt.exists():
                print(f"[Info] Imagem de template localizada dinamicamente em: {alt.as_posix()}")
                return alt
        return None

    def _extract_header_template(self, full_template: np.ndarray) -> np.ndarray:
        h, w = full_template.shape[:2]
        if w in (1919, 1920) and h >= 275:
            return full_template[210:270, 280:1630]
        if w >= 1200 and h >= 700:
            y1 = int(h * (210 / 1080.0))
            y2 = int(h * (270 / 1080.0))
            x1 = int(w * (280 / 1920.0))
            x2 = int(w * (1630 / 1920.0))
            return full_template[y1:y2, x1:x2]
        return full_template

    def load_template(self, template_path: str | Path) -> None:
        """Load grayscale template image and crop leaderboard header when full screen."""
        resolved = self._resolve_template_path(template_path)
        full_template = cv2.imread(str(resolved), cv2.IMREAD_GRAYSCALE) if resolved else None

        if full_template is None:
            print(f"[Erro] Falha ao carregar imagem de template: {template_path}")
            return

        header = self._extract_header_template(full_template)
        self.template = header
        self.templates = [header]
        _, w = full_template.shape
        if w in (1919, 1920):
            print("[Info] Sub-template do cabeçalho verde recortado com sucesso do print de tela cheia.")
        else:
            print(f"[Info] Template carregado com sucesso ({header.shape[1]}x{header.shape[0]} px).")

    def add_extra_template(self, template_path: str | Path) -> bool:
        """Append an additional header template (e.g. Circuit 'Melhor Volta' variant)."""
        resolved = self._resolve_template_path(template_path)
        if resolved is None:
            return False
        full_template = cv2.imread(str(resolved), cv2.IMREAD_GRAYSCALE)
        if full_template is None:
            return False
        header = self._extract_header_template(full_template)
        self.templates.append(header)
        if self.template is None:
            self.template = header
        return True

    @staticmethod
    def header_lime_ratio(frame: np.ndarray, anchor: tuple[int, int, int, int]) -> float:
        """Return fraction of pixels inside the header anchor matching Forza's chartreuse bar."""
        x, y, w, h = anchor
        fh, fw = frame.shape[:2]
        x1, y1 = max(0, x), max(0, y)
        x2, y2 = min(fw, x + w), min(fh, y + h)
        patch = frame[y1:y2, x1:x2]
        if patch.size == 0:
            return 0.0
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        mask = (
            (hsv[:, :, 0] >= 22)
            & (hsv[:, :, 0] <= 62)
            & (hsv[:, :, 1] >= 80)
            & (hsv[:, :, 2] >= 100)
        )
        return float(np.mean(mask))

    def verify_structure(
        self,
        frame: np.ndarray,
        anchor: tuple[int, int, int, int],
    ) -> tuple[bool, str]:
        """Fast (< 3 ms) structural gate rejecting non-leaderboard frames before OCR."""
        x, y, w, h = anchor
        fh, fw = frame.shape[:2]
        if w < 40 or h < 8 or y + h >= fh:
            return False, "invalid_anchor_bounds"

        lime_ratio = self.header_lime_ratio(frame, anchor)
        if lime_ratio < self.header_lime_min_ratio:
            return False, f"low_header_lime:{lime_ratio:.3f}"

        if self.require_player_row:
            xtab = max(0, int(x - w * 0.12))
            ytab = max(0, int(y + h * 0.9))
            wtab = max(1, min(int(w * 1.25), fw - xtab))
            htab = max(1, min(int(h * 14.2), fh - ytab))
            table_crop = frame[ytab : ytab + htab, xtab : xtab + wtab]
            if self.player_row_detector.detect(table_crop) is None:
                return False, "missing_player_row"

        return True, "ok"

    def detect_by_template(
        self,
        frame: np.ndarray,
    ) -> tuple[bool, float, tuple[int, int] | None, tuple[int, int] | None]:
        """Run multi-template normalized cross-correlation with optional spatial ROI gating."""
        active_templates = self.templates if self.templates else ([self.template] if self.template is not None else [])
        if not active_templates:
            return False, 0.0, None, None

        gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h_frame, w_frame = gray_frame.shape

        # Restrict search to the known upper-left band on full-screen frames
        offset_x, offset_y = 0, 0
        search_gray = gray_frame
        if self.use_spatial_roi and w_frame >= 960 and h_frame >= 540:
            sx1 = int(w_frame * 0.04)
            sy1 = int(h_frame * 0.10)
            sx2 = int(w_frame * 0.96)
            sy2 = int(h_frame * 0.36)
            search_gray = gray_frame[sy1:sy2, sx1:sx2]
            offset_x, offset_y = sx1, sy1

        sh, sw = search_gray.shape
        scale_x = w_frame / 1920.0
        scale_y = h_frame / 1080.0

        best_val = -1.0
        best_loc: tuple[int, int] | None = None
        best_shape: tuple[int, int] | None = None

        for tpl in active_templates:
            h_temp, w_temp = tpl.shape[:2]
            new_w = max(1, min(int(w_temp * scale_x), sw - 1))
            new_h = max(1, min(int(h_temp * scale_y), sh - 1))
            if new_w <= 1 or new_h <= 1:
                continue

            resized_tpl = cv2.resize(tpl, (new_w, new_h), interpolation=cv2.INTER_AREA)
            res = cv2.matchTemplate(search_gray, resized_tpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            if float(max_val) > best_val:
                best_val = float(max_val)
                best_loc = (int(max_loc[0] + offset_x), int(max_loc[1] + offset_y))
                best_shape = (int(resized_tpl.shape[0]), int(resized_tpl.shape[1]))

        if best_loc is None or best_shape is None:
            return False, 0.0, None, None

        detected = best_val >= self._threshold
        return detected, float(best_val), best_loc, best_shape

    def process_frame(
        self,
        frame: np.ndarray,
    ) -> tuple[bool, tuple[int, int, int, int] | None]:
        """Evaluate frame with structural gating, confirmation count, and cooldown."""
        current_time = time.time()
        detected, score, max_loc, t_shape = self.detect_by_template(frame)

        if self.is_active:
            if not detected and (current_time - self.last_trigger_time > self.cooldown_period):
                self.is_active = False
            return False, None

        if not detected or max_loc is None or t_shape is None:
            self._consecutive_hits = 0
            return False, None

        anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])

        if self.structural_verification:
            ok, reason = self.verify_structure(frame, anchor)
            if not ok:
                # Reject silently without activating cooldown so the next real frame isn't lost
                self.structural_rejections += 1
                self._consecutive_hits = 0
                return False, None

        self._consecutive_hits += 1
        if self._consecutive_hits < self.confirm_frames:
            return False, None

        if current_time - self.last_trigger_time < self.min_retry_interval:
            return False, None

        self.is_active = True
        self._consecutive_hits = 0
        self.last_trigger_time = current_time
        print("\n[GATILHO] Tela de classificação final detectada!")
        print(f"  - Score de template matching: {score:.4f} (mínimo ativo: {self._threshold:.2f})")
        return True, anchor

    def report_ocr_status(self, success: bool) -> None:
        """Apply reward (+pts) on confirmed race or penalty (-pts) + threshold raise on false alarm."""
        if success:
            self.true_positives += 1
            self.reward_score = round(self.reward_score + self.reward_points, 2)
            self._threshold = round(
                max(self._base_threshold, self._threshold - self.threshold_step_down),
                4,
            )
        else:
            self.false_positives += 1
            self.reward_score = round(self.reward_score - self.penalty_points, 2)
            self._threshold = round(
                min(self.max_threshold, self._threshold + self.threshold_step_up),
                4,
            )
            self._consecutive_hits = 0
            print(
                f"[Detector] Falso positivo punido (-{self.penalty_points:.0f} pts | "
                f"pontuação: {self.reward_score:.1f} | meta ajustada: {self._threshold:.2f})."
            )
            self.is_active = False

    def get_metrics(self) -> dict[str, Any]:
        return {
            "reward_score": round(self.reward_score, 2),
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "structural_rejections": self.structural_rejections,
            "base_threshold": round(self._base_threshold, 4),
            "effective_threshold": round(self._threshold, 4),
            "templates_loaded": len(self.templates),
        }
