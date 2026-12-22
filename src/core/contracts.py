"""Lightweight typing Protocols defining reusable component contracts."""

from __future__ import annotations

from typing import Any, Protocol


class FrameSource(Protocol):
    """Provides BGR image frames (numpy ndarray) or None."""

    def capture(self) -> Any:
        ...


class Detector(Protocol):
    """Detects target visual layouts/screens in a BGR frame."""

    @property
    def threshold(self) -> float:
        ...

    def process_frame(self, frame: Any) -> tuple[bool, tuple[int, int, int, int] | None]:
        ...

    def detect_by_template(self, frame: Any) -> tuple[bool, float, Any, Any]:
        ...

    def report_ocr_status(self, success: bool) -> None:
        ...


class ImagePreprocessor(Protocol):
    """Applies pure image transformations before inference/OCR."""

    def preprocess(self, image_np: Any) -> Any:
        ...


class OCRProvider(Protocol):
    """Extracts text lines from a preprocessed image."""

    def extract_text(self, image_np: Any) -> list[str]:
        ...
