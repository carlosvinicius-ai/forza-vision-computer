import cv2
import numpy as np
import os
from src.interfaces.image_preprocessor_service import ImagePreprocessorService

class OpenCVImagePreprocessor(ImagePreprocessorService):
    def preprocess(self, image_np):
        """
        Aplica escala de cinza e upscaling cúbico de 2x de alta qualidade,
        preservando a legibilidade suave das fontes para o EasyOCR.
        """
        gray = cv2.cvtColor(image_np, cv2.COLOR_BGR2GRAY)
        upscaled = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return upscaled

    def save_temp_images(self, track_bin, table_bin):
        """Salva cópias das ROIs processadas em disco para calibração visual."""
        try:
            cv2.imwrite("temp_track_bin.png", track_bin)
            cv2.imwrite("temp_table_bin.png", table_bin)
        except Exception as e:
            print(f"[Aviso] Falha ao salvar imagens temporárias: {e}")
