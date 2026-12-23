"""Pure OpenCV detector for the highlighted player row in Forza race leaderboards."""

from __future__ import annotations

import cv2
import numpy as np


class PlayerRowDetector:
    """
    Locates the highlighted player row (dark bar + neon yellow-green border)
    inside the cropped leaderboard table ROI, returning (x, y, w, h) relative to table_roi.
    The returned box spans the full table width so the left position number is included.
    """

    def __init__(self, padding_y: int = 8) -> None:
        self.padding_y = padding_y

    def detect(self, table_roi: np.ndarray) -> tuple[int, int, int, int] | None:
        if table_roi is None or table_roi.size == 0 or table_roi.ndim != 3:
            return None

        h_tbl, w_tbl = table_roi.shape[:2]
        if h_tbl < 40 or w_tbl < 100:
            return None

        # Strategy 1: neon yellow-green border mask in HSV around the active player row
        hsv = cv2.cvtColor(table_roi, cv2.COLOR_BGR2HSV)
        # Skip leftmost 6% (trophy icons can have yellow hues) and inspect main bar width
        neon_mask = cv2.inRange(hsv, np.array([25, 110, 140]), np.array([50, 255, 255]))
        neon_mask[:, : int(w_tbl * 0.06)] = 0
        row_neon_ratio = (neon_mask > 0).mean(axis=1)

        # Horizontal border lines have very high neon ratio (> 45% of width)
        border_rows = np.where(row_neon_ratio >= 0.40)[0]
        if border_rows.size >= 2:
            # Find clusters of border rows (top and bottom borders of the highlighted row)
            clusters: list[tuple[int, int]] = []
            start = int(border_rows[0])
            prev = int(border_rows[0])
            for idx in border_rows[1:]:
                idx_i = int(idx)
                if idx_i <= prev + 5:
                    prev = idx_i
                else:
                    clusters.append((start, prev))
                    start = idx_i
                    prev = idx_i
            clusters.append((start, prev))

            best_pair: tuple[int, int] | None = None
            best_score = -1.0
            gray = cv2.cvtColor(table_roi, cv2.COLOR_BGR2GRAY)
            for i in range(len(clusters) - 1):
                y_top = clusters[i][0]
                for j in range(i + 1, len(clusters)):
                    y_bot = clusters[j][1]
                    band_h = y_bot - y_top
                    if 24 <= band_h <= int(h_tbl * 0.16):
                        # Validate dark interior (player bar is black, unlike white rows)
                        interior = gray[clusters[i][1] + 2 : max(clusters[i][1] + 3, clusters[j][0] - 2), int(w_tbl * 0.18) : int(w_tbl * 0.90)]
                        if interior.size == 0:
                            continue
                        dark_ratio = float((interior < 75).mean())
                        if dark_ratio >= 0.50 and dark_ratio > best_score:
                            best_score = dark_ratio
                            best_pair = (y_top, y_bot)

            if best_pair is not None:
                y1 = max(0, best_pair[0] - self.padding_y)
                y2 = min(h_tbl, best_pair[1] + self.padding_y)
                return (0, y1, w_tbl, y2 - y1)

        # Strategy 2: fallback purely by dark horizontal band spanning main table columns
        gray = cv2.cvtColor(table_roi, cv2.COLOR_BGR2GRAY)
        main_cols = gray[:, int(w_tbl * 0.18) : int(w_tbl * 0.92)]
        dark_ratio_per_row = (main_cols < 75).mean(axis=1)
        dark_rows = np.where(dark_ratio_per_row >= 0.65)[0]
        if dark_rows.size == 0:
            return None

        best_start = best_end = -1
        best_len = 0
        cur_start = cur_prev = int(dark_rows[0])
        for idx in dark_rows[1:]:
            idx_i = int(idx)
            if idx_i <= cur_prev + 3:
                cur_prev = idx_i
            else:
                cur_len = cur_prev - cur_start + 1
                if cur_len > best_len:
                    best_len = cur_len
                    best_start, best_end = cur_start, cur_prev
                cur_start = cur_prev = idx_i
        cur_len = cur_prev - cur_start + 1
        if cur_len > best_len:
            best_len = cur_len
            best_start, best_end = cur_start, cur_prev

        if 20 <= best_len <= int(h_tbl * 0.16):
            y1 = max(0, best_start - self.padding_y)
            y2 = min(h_tbl, best_end + 1 + self.padding_y)
            return (0, y1, w_tbl, y2 - y1)

        return None
