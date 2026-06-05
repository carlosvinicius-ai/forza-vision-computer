import cv2
import numpy as np
import pygetwindow as gw
from PIL import ImageGrab
import os
from src.interfaces.capture_service import CaptureService

class WindowCapture(CaptureService):
    def __init__(self, window_title="Xbox"):
        self.window_title = window_title
        self.last_logged_window = None

    def get_window_rect(self):
        """
        Localiza a melhor janela correspondente e retorna suas coordenadas (left, top, right, bottom).
        Prioriza a janela ativa se ela contiver o título procurado (evita UWP cloaking).
        """
        try:
            # 1. Verifica se a janela em foco é a procurada
            active_win = gw.getActiveWindow()
            if active_win and active_win.title and (self.window_title.lower() in active_win.title.lower()):
                rect = (active_win.left, active_win.top, active_win.left + active_win.width, active_win.top + active_win.height)
                status_str = f"'{active_win.title}' (Focalizada, {active_win.width}x{active_win.height} px)"
                if self.last_logged_window != status_str:
                    print(f"\n[Captura] Janela selecionada (Foco Ativo): {status_str}")
                    self.last_logged_window = status_str
                return rect

            # 2. Busca na lista geral de janelas
            windows = gw.getWindowsWithTitle(self.window_title)
            if windows:
                valid_windows = [w for w in windows if w.width > 200 and w.height > 200]
                if valid_windows:
                    valid_windows.sort(
                        key=lambda w: (
                            not w.isMinimized,
                            len(w.title),
                            w.width * w.height
                        ),
                        reverse=True
                    )
                    selected_win = valid_windows[0]
                    if selected_win.isMinimized:
                        selected_win.restore()
                        
                    rect = (selected_win.left, selected_win.top, selected_win.left + selected_win.width, selected_win.top + selected_win.height)
                    status_str = f"'{selected_win.title}' ({selected_win.width}x{selected_win.height} px)"
                    if self.last_logged_window != status_str:
                        print(f"\n[Captura] Janela selecionada com sucesso: {status_str}")
                        self.last_logged_window = status_str
                    return rect
                    
        except Exception as e:
            print(f"[Aviso] Erro ao buscar e validar janela: {e}")
        return None

    def capture(self):
        """Captura a janela em foco e a converte para BGR."""
        rect = self.get_window_rect()
        if rect:
            try:
                screenshot = ImageGrab.grab(bbox=rect, all_screens=True)
                frame = np.array(screenshot)
                frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                return frame
            except Exception as e:
                print(f"[Erro] Falha ao capturar frame da janela: {e}")
        return None

    def get_mock_frame(self, image_path):
        """Retorna uma imagem estática local para propósitos de simulação/teste."""
        if os.path.exists(image_path):
            return cv2.imread(image_path)
        print(f"[Erro] Imagem de mock não encontrada: {image_path}")
        return None
