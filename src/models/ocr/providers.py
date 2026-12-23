"""OCR model providers (RapidOCR/ONNX, EasyOCR/PyTorch, and optional Google Cloud Vision)."""

from __future__ import annotations

import os
from typing import Sequence

import cv2
import numpy as np


class RapidOCRProvider:
    """Fast local OCR provider powered by RapidOCR (ONNXRuntime CPU backend)."""

    def __init__(self) -> None:
        self.reader = None
        try:
            from rapidocr_onnxruntime import RapidOCR

            print("[Info] Carregando o RapidOCR (ONNXRuntime)...")
            self.reader = RapidOCR()
            print("[Info] RapidOCR carregado com sucesso.")
        except ImportError:
            print("[Erro] rapidocr-onnxruntime não está instalado. Execute: pip install rapidocr-onnxruntime")
            self.reader = None

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        if self.reader is None or image_np is None or image_np.size == 0:
            return []
        try:
            results, _ = self.reader(image_np)
            if not results:
                return []
            return [str(item[1]) for item in results if len(item) >= 2 and str(item[1]).strip()]
        except Exception as exc:
            print(f"[Erro] Falha ao extrair OCR com RapidOCR: {exc}")
            return []


class EasyOCRProvider:
    """Local OCR provider powered by EasyOCR (PyTorch backend)."""

    def __init__(self, languages: Sequence[str] = ("pt", "en"), gpu: bool = False) -> None:
        self.languages = list(languages)
        self.gpu = gpu
        self.reader = None
        try:
            import easyocr

            print(f"[Info] Carregando o EasyOCR (gpu={self.gpu}, langs={self.languages})...")
            self.reader = easyocr.Reader(self.languages, gpu=self.gpu)
            print("[Info] EasyOCR carregado com sucesso.")
        except ImportError:
            print("[Erro] easyocr não está instalado. Execute: pip install easyocr")
            self.reader = None

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        if self.reader is None or image_np is None or image_np.size == 0:
            return []
        try:
            results = self.reader.readtext(image_np)
            return [text for (_, text, _) in results]
        except Exception as exc:
            print(f"[Erro] Falha ao extrair OCR com EasyOCR: {exc}")
            return []


class GoogleVisionOCRProvider:
    """Cloud OCR provider using Google Cloud Vision API (with offline simulation fallback)."""

    def __init__(self, credentials_path: str = "credentials.json") -> None:
        self.client = None
        if os.path.exists(credentials_path):
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = credentials_path
            try:
                from google.cloud import vision

                self.client = vision.ImageAnnotatorClient()
                print("[Info] Google Cloud Vision API inicializada com sucesso.")
            except ImportError:
                print("[Erro] google-cloud-vision não instalado. Execute: pip install google-cloud-vision")
        else:
            print(
                f"[Aviso] Arquivo de credenciais da Google Cloud Vision não encontrado em: "
                f"{credentials_path}. Usando modo de simulação."
            )

    def extract_text(self, image_np: np.ndarray) -> list[str]:
        if self.client is None:
            print("[Simulação Google OCR] Retornando simulação pois o cliente da Google Vision API não está configurado.")
            return [
                "Resultados da Corrida",
                "Circuito de Daikoku",
                "1",
                "CarlinCarlinhus",
                "Mazda MX-5 RF",
                "B",
                "509",
                "02:42.496",
            ]

        try:
            from google.cloud import vision

            success, encoded_image = cv2.imencode(".png", image_np)
            if not success:
                return []

            image = vision.Image(content=encoded_image.tobytes())
            response = self.client.text_detection(image=image)
            texts = response.text_annotations

            if response.error.message:
                raise RuntimeError(response.error.message)

            if texts:
                return texts[0].description.split("\n")
        except Exception as exc:
            print(f"[Erro] Falha no Google Cloud Vision OCR: {exc}")

        return []
