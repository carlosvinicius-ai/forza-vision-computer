import cv2
import numpy as np
import time
import os
from src.interfaces.detector_service import DetectorService

class OpenCVRaceDetector(DetectorService):
    def __init__(self, template_path=None, threshold=0.55):
        self._threshold = threshold
        self.template = None
        self.cooldown_period = 10.0  # Cooldown em segundos para evitar disparos consecutivos
        self.min_retry_interval = 2.5  # Intervalo mínimo de espera entre OCRs (evita loop rápido)
        self.last_trigger_time = 0.0
        self.is_active = False

        if template_path:
            self.load_template(template_path)

    @property
    def threshold(self):
        return self._threshold

    def load_template(self, template_path):
        """Carrega a imagem de template no formato de escala de cinza."""
        full_template = cv2.imread(template_path, cv2.IMREAD_GRAYSCALE)
        if full_template is None:
            filename = os.path.basename(template_path)
            alternative_paths = [
                os.path.join("imagens", filename),
                os.path.join("imagens", "Final Corrida", filename),
                os.path.join("d:/Forza/codigo/imagens", filename),
                os.path.join("d:/Forza/codigo/imagens/Final Corrida", filename)
            ]
            for alt_path in alternative_paths:
                alt_path = os.path.normpath(alt_path)
                if os.path.exists(alt_path):
                    full_template = cv2.imread(alt_path, cv2.IMREAD_GRAYSCALE)
                    if full_template is not None:
                        print(f"[Info] Imagem de template localizada dinamicamente em: {alt_path}")
                        break
            
        if full_template is None:
            print(f"[Erro] Falha ao carregar imagem de template: {template_path}")
            return
            
        h, w = full_template.shape
        if w == 1919 or w == 1920:
            self.template = full_template[210:270, 280:1630]
            print("[Info] Sub-template do cabeçalho verde recortado com sucesso do print de tela cheia.")
        else:
            self.template = full_template
            print(f"[Info] Template carregado com sucesso ({self.template.shape[1]}x{self.template.shape[0]} px).")

    def detect_by_template(self, frame):
        """
        Detecta a presença do template na tela usando cv2.matchTemplate.
        Redimensiona o template dinamicamente para a escala ativa da janela.
        Retorna (detected, score, max_loc, resized_template_shape) contendo a localização e dimensões da âncora.
        """
        if self.template is None:
            return False, 0.0, None, None

        gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h_frame, w_frame = gray_frame.shape
        
        h_temp, w_temp = self.template.shape
        scale_x = w_frame / 1920.0
        scale_y = h_frame / 1080.0
        
        new_w = int(w_temp * scale_x)
        new_h = int(h_temp * scale_y)
        
        new_w = max(1, min(new_w, w_frame - 1))
        new_h = max(1, min(new_h, h_frame - 1))
        
        resized_template = cv2.resize(self.template, (new_w, new_h), interpolation=cv2.INTER_AREA)

        res = cv2.matchTemplate(gray_frame, resized_template, cv2.TM_CCOEFF_NORMED)
        min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)

        detected = max_val >= self._threshold
        return detected, max_val, max_loc, resized_template.shape

    def process_frame(self, frame):
        """
        Analisa o frame para detecção e gerencia o cooldown para garantir 
        um disparo único de OCR por final de corrida.
        Usa detecção estrutural de fontes/colunas via Template Matching em escala de cinza.
        Retorna (True, anchor_coords) se disparado, onde anchor_coords é (x, y, w, h).
        """
        current_time = time.time()
        
        detected, score, max_loc, t_shape = self.detect_by_template(frame)
        
        if self.is_active:
            if not detected:
                if current_time - self.last_trigger_time > self.cooldown_period:
                    self.is_active = False
            return False, None

        if detected:
            if current_time - self.last_trigger_time < self.min_retry_interval:
                return False, None
            self.is_active = True
            self.last_trigger_time = current_time
            print(f"\n[GATILHO] Tela de classificação final detectada!")
            print(f"  - Score de template matching: {score:.4f} (mínimo configurado: {self._threshold})")
            return True, (max_loc[0], max_loc[1], t_shape[1], t_shape[0])

        return False, None

    def report_ocr_status(self, success):
        """
        Informa o detector se os tempos e dados da corrida foram extraídos com sucesso.
        Se falhar (dados vazios ou prematuros), redefine o estado ativo para permitir nova tentativa.
        """
        if not success:
            print("[Detector] Telemetria vazia ou incompleta detectada. Permitindo nova captura em breve...")
            self.is_active = False
