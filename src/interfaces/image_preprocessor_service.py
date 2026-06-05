from abc import ABC, abstractmethod

class ImagePreprocessorService(ABC):
    @abstractmethod
    def preprocess(self, image_np):
        """Aplica binarização e upscaling à imagem de entrada e retorna a imagem tratada."""
        pass

    @abstractmethod
    def save_temp_images(self, track_bin, table_bin):
        """Salva cópias temporárias das ROIs processadas para auxílio e calibração visual."""
        pass
