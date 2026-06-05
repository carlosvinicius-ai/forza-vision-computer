from abc import ABC, abstractmethod

class DetectorService(ABC):
    @property
    @abstractmethod
    def threshold(self):
        """Retorna o limiar de match configurado."""
        pass

    @abstractmethod
    def process_frame(self, frame):
        """
        Analisa o frame e determina se deve ativar o OCR.
        Retorna (should_trigger_ocr, anchor_coords).
        """
        pass

    @abstractmethod
    def detect_by_template(self, frame):
        """Executa template matching. Retorna (detected, score, max_loc, shape)."""
        pass

    @abstractmethod
    def report_ocr_status(self, success):
        """Informa se o processamento OCR terminou com sucesso ou se deve permitir nova tentativa."""
        pass
