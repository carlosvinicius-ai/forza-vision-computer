"""Pure OpenCV image preprocessing transformations (no disk I/O)."""

from __future__ import annotations

import cv2
import numpy as np


class OpenCVImagePreprocessor:
    """Converts BGR frames to grayscale with configurable enhancement and upscaling for OCR."""

    def __init__(self, scale_factor: float = 2.0, mode: str = "baseline") -> None:
        if mode not in ("baseline", "clahe", "sharpen"):
            raise ValueError(f"Unsupported preprocessing mode: {mode!r}")
        self.scale_factor = scale_factor
        self.mode = mode

    def preprocess(self, image_np: np.ndarray, mode: str | None = None) -> np.ndarray:
        """Apply grayscale conversion, optional contrast/sharpen enhancement, and bicubic upscaling."""
        active_mode = mode or self.mode
        if active_mode not in ("baseline", "clahe", "sharpen"):
            raise ValueError(f"Unsupported preprocessing mode: {active_mode!r}")

        if image_np.ndim == 3:
            gray = cv2.cvtColor(image_np, cv2.COLOR_BGR2GRAY)
        else:
            gray = image_np

        if active_mode == "clahe":
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            gray = clahe.apply(gray)

        upscaled = cv2.resize(
            gray,
            None,
            fx=self.scale_factor,
            fy=self.scale_factor,
            interpolation=cv2.INTER_CUBIC,
        )

        if active_mode == "sharpen":
            blurred = cv2.GaussianBlur(upscaled, (0, 0), sigmaX=1.2)
            upscaled = cv2.addWeighted(upscaled, 1.5, blurred, -0.5, 0)

        return upscaled
