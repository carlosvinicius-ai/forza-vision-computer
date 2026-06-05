from abc import ABC, abstractmethod

class CaptureService(ABC):
    @abstractmethod
    def capture(self):
        """Captura o frame da tela da janela do jogo e retorna imagem BGR (numpy array) ou None."""
        pass
