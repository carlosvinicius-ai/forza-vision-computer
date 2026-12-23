"""Windows window capture service producing OpenCV BGR frames."""

from __future__ import annotations

import ctypes
import sys

import cv2
import numpy as np
import pygetwindow as gw
from PIL import ImageGrab

_DPI_AWARENESS_INITIALIZED = False


def enable_windows_dpi_awareness() -> bool:
    """Enable per-monitor DPI awareness on Windows to prevent 125%/150% capture cropping."""
    global _DPI_AWARENESS_INITIALIZED
    if _DPI_AWARENESS_INITIALIZED:
        return True
    if sys.platform != "win32":
        return False

    try:
        shcore = ctypes.windll.shcore
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        result = shcore.SetProcessDpiAwareness(2)
        if result == 0:
            _DPI_AWARENESS_INITIALIZED = True
            return True
    except Exception:
        pass

    try:
        user32 = ctypes.windll.user32
        if user32.SetProcessDPIAware():
            _DPI_AWARENESS_INITIALIZED = True
            return True
    except Exception:
        pass

    return False


class WindowCapture:
    """Captures a target Windows application window, handling UWP focus/cloaking and DPI scaling."""

    def __init__(self, window_title: str = "Xbox") -> None:
        self.window_title = window_title
        self.last_logged_window: str | None = None
        enable_windows_dpi_awareness()

    def get_window_rect(self) -> tuple[int, int, int, int] | None:
        """Locate the best matching window and return (left, top, right, bottom)."""
        try:
            active_win = gw.getActiveWindow()
            if active_win and active_win.title and (self.window_title.lower() in active_win.title.lower()):
                rect = (
                    active_win.left,
                    active_win.top,
                    active_win.left + active_win.width,
                    active_win.top + active_win.height,
                )
                status_str = f"'{active_win.title}' (Focalizada, {active_win.width}x{active_win.height} px)"
                if self.last_logged_window != status_str:
                    print(f"\n[Captura] Janela selecionada (Foco Ativo): {status_str}")
                    self.last_logged_window = status_str
                return rect

            windows = gw.getWindowsWithTitle(self.window_title)
            if windows:
                valid_windows = [w for w in windows if w.width > 200 and w.height > 200]
                if valid_windows:
                    valid_windows.sort(
                        key=lambda w: (not w.isMinimized, len(w.title), w.width * w.height),
                        reverse=True,
                    )
                    selected_win = valid_windows[0]
                    if selected_win.isMinimized:
                        selected_win.restore()

                    rect = (
                        selected_win.left,
                        selected_win.top,
                        selected_win.left + selected_win.width,
                        selected_win.top + selected_win.height,
                    )
                    status_str = f"'{selected_win.title}' ({selected_win.width}x{selected_win.height} px)"
                    if self.last_logged_window != status_str:
                        print(f"\n[Captura] Janela selecionada com sucesso: {status_str}")
                        self.last_logged_window = status_str
                    return rect
        except Exception as exc:
            print(f"[Aviso] Erro ao buscar e validar janela: {exc}")
        return None

    def capture(self) -> np.ndarray | None:
        """Capture the target window and convert RGB to OpenCV BGR."""
        rect = self.get_window_rect()
        if rect:
            try:
                screenshot = ImageGrab.grab(bbox=rect, all_screens=True)
                frame = np.array(screenshot)
                return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            except Exception as exc:
                print(f"[Erro] Falha ao capturar frame da janela: {exc}")
        return None
