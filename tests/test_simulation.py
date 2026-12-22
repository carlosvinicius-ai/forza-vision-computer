"""Entrypoint for offline batch simulation of Forza Horizon telemetry."""

from __future__ import annotations

import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from src.experiments.forza_telemetry.runner import run_simulation

if __name__ == "__main__":
    run_simulation()
