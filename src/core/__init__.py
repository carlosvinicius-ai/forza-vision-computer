"""Reusable Computer Vision and experimentation core utilities."""

from src.core.config import DEFAULT_CONFIG_PATH, load_experiment_config
from src.core.contracts import Detector, FrameSource, ImagePreprocessor, OCRProvider
from src.core.preprocessing import OpenCVImagePreprocessor
from src.core.reproducibility import collect_run_context, detect_device, get_git_commit, set_global_seed
from src.core.storage import ArtifactStorage

__all__ = [
    "DEFAULT_CONFIG_PATH",
    "load_experiment_config",
    "FrameSource",
    "Detector",
    "ImagePreprocessor",
    "OCRProvider",
    "OpenCVImagePreprocessor",
    "ArtifactStorage",
    "collect_run_context",
    "detect_device",
    "get_git_commit",
    "set_global_seed",
]
