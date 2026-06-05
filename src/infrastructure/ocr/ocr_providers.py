import cv2
import numpy as np
import os
from src.interfaces.ocr_service import OCRService

class EasyOCRProvider(OCRService):
    def __init__(self):
        try:
            import easyocr
            print("[Info] Carregando o EasyOCR (isso pode levar alguns segundos)...")
            self.reader = easyocr.Reader(['pt', 'en'], gpu=False)
            print("[Info] EasyOCR carregado com sucesso.")
        except ImportError:
            print("[Erro] easyocr não está instalado. Execute: pip install easyocr")
            self.reader = None

    def extract_text(self, image_np):
        if self.reader is None:
            return []
        try:
            results = self.reader.readtext(image_np)
            return [text for (_, text, _) in results]
        except Exception as e:
            print(f"[Erro] Falha ao extrair OCR com EasyOCR: {e}")
            return []

class GoogleVisionOCRProvider(OCRService):
    def __init__(self, credentials_path="credentials.json"):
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
            print(f"[Aviso] Arquivo de credenciais da Google Cloud Vision não encontrado em: {credentials_path}. Usando modo de simulação.")

    def extract_text(self, image_np):
        if self.client is None:
            print("[Simulação Google OCR] Retornando simulação pois o cliente da Google Vision API não está configurado.")
            return [
                "Resultados da Corrida",
                "Circuito de Daikoku",
                "1", "CarlinCarlinhus", "Mazda MX-5 RF", "B", "509", "02:42.496"
            ]

        try:
            from google.cloud import vision
            success, encoded_image = cv2.imencode('.png', image_np)
            if not success:
                return []
            
            content = encoded_image.tobytes()
            image = vision.Image(content=content)
            
            response = self.client.text_detection(image=image)
            texts = response.text_annotations
            
            if response.error.message:
                raise Exception(f"{response.error.message}")
                
            if texts:
                return texts[0].description.split('\n')
        except Exception as e:
            print(f"[Erro] Falha no Google Cloud Vision OCR: {e}")
        
        return []
