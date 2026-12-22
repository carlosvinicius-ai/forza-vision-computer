"""Lightweight experiment reproducibility helpers (device, seed, git commit)."""

from __future__ import annotations

import random
import subprocess
from pathlib import Path
from typing import Any


def detect_device(prefer_gpu: bool = False) -> str:
    """Return 'cuda' when GPU is requested and available in PyTorch, otherwise 'cpu'."""
    if not prefer_gpu:
        return "cpu"
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def get_git_commit(workspace_root: str | Path = ".") -> str | None:
    """Return the short Git commit hash if available, or None."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        commit = result.stdout.strip()
        return commit if result.returncode == 0 and commit else None
    except Exception:
        return None


def set_global_seed(seed: int | None) -> None:
    """Seed Python, NumPy, and PyTorch RNGs when a seed is provided."""
    if seed is None:
        return
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except ImportError:
        pass
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def collect_run_context(
    prefer_gpu: bool = False,
    seed: int | None = None,
    workspace_root: str | Path = ".",
) -> dict[str, Any]:
    """Collect lightweight execution metadata for experiment tracking."""
    set_global_seed(seed)
    return {
        "device": detect_device(prefer_gpu=prefer_gpu),
        "seed": seed,
        "git_commit": get_git_commit(workspace_root=workspace_root),
    }
