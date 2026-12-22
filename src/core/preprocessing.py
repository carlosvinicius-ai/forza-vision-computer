"""Pure OpenCV image preprocessing transformations (no disk I/O)."""

from __future__ import annotations

import cv2
import numpy as np


class OpenCVImagePreprocessor:
    """Converts BGR frames to grayscale and applies 2x bicubic upscaling for OCR."""

    def __init__(self, scale_factor: float = 2.0) -> None:
        self.scale_factor = scale_factor

    def preprocess(self, image_np: np.ndarray) -> np.ndarray:
        """Apply grayscale conversion and bicubic upscaling preserving font legibility."""
        gray = cv2.cvtColor(image_np, cv2.COLOR_BGR2GRAY)
        return cv2.resize(
            gray,
            None,
            fx=self.scale_factor,
            fy=self.scale_factor,
            interpolation=cv2.INTER_CUBIC,
        )
