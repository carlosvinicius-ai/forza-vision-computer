from abc import ABC, abstractmethod

class OCRService(ABC):
    @abstractmethod
    def extract_text(self, image_np):
        """Retorna uma lista de strings extraídas da imagem."""
        pass
