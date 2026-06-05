import os
import glob
import cv2
import json
import unittest.mock as mock

# Imports de Interfaces
from src.interfaces.capture_service import CaptureService

# Imports do Domínio e Casos de Uso
from src.domain.use_cases import CaptureTelemetryUseCase

# Imports de Infraestrutura
from src.infrastructure.vision.race_detector import OpenCVRaceDetector
from src.infrastructure.ocr.ocr_providers import EasyOCRProvider, GoogleVisionOCRProvider
from src.infrastructure.preprocessing.image_preprocessor import OpenCVImagePreprocessor
from src.infrastructure.persistence.csv_telemetry_repository import CSVTelemetryRepository
from src.infrastructure.persistence.json_dataset_repository import JSONDatasetRepository

class MockCaptureService(CaptureService):
    def __init__(self):
        self.current_frame = None

    def set_frame(self, frame):
        self.current_frame = frame

    def capture(self):
        return self.current_frame

def load_config(config_path="config.json"):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def run_simulation():
    print("=" * 60)
    print("      SIMULAÇÃO E TESTE LOCAL DE VISÃO E TELEMETRIA (CLEAN)")
    print("=" * 60)
    
    config = load_config()
    
    template_path = config.get("template_path")
    threshold = config.get("detection_threshold", 0.55)
    
    # 1. Inicializa o Mock de Captura e os Adapters de Infraestrutura
    mock_capture = MockCaptureService()
    detector_service = OpenCVRaceDetector(template_path=template_path, threshold=threshold)
    
    ocr_choice = config.get("ocr_provider", "easyocr").lower()
    if ocr_choice == "google":
        ocr_service = GoogleVisionOCRProvider(credentials_path=config.get("google_credentials_path", "credentials.json"))
    else:
        ocr_service = EasyOCRProvider()
        
    image_preprocessor_service = OpenCVImagePreprocessor()
    
    # Repositório simulado para não misturar com o CSV e capturas principais
    telemetry_repo = CSVTelemetryRepository(csv_path="telemetria_simulada.csv", screenshot_dir="capturas_simuladas")
    dataset_repo = JSONDatasetRepository()
    
    # 2. Inicializa o Caso de Uso
    use_case = CaptureTelemetryUseCase(
        capture_service=mock_capture,
        detector_service=detector_service,
        ocr_service=ocr_service,
        telemetry_repo=telemetry_repo,
        dataset_repo=dataset_repo,
        target_player="CarlinCarlinhus"
    )
    
    # 3. Obtém todas as capturas de tela locais na pasta imagens/
    image_paths = sorted(glob.glob(os.path.join("imagens", "**", "*.png"), recursive=True))
    
    if not image_paths:
        print("[Erro] Nenhuma imagem de teste encontrada em 'imagens/'!")
        return

    print(f"\n[Info] Encontradas {len(image_paths)} imagens para simulação.")
    print("-" * 60)
    
    # Mock de time.sleep para que a simulação corra instantaneamente sem esperas de estabilização
    with mock.patch("time.sleep", return_value=None):
        for img_path in image_paths:
            print(f"\n[*] Analisando imagem: {img_path}")
            frame = cv2.imread(img_path)
            if frame is None:
                print(f"  [Erro] Não foi possível ler a imagem: {img_path}")
                continue
                
            h, w, c = frame.shape
            print(f"  Dimensões da imagem: {w}x{h} px")
            
            # Configura o frame atual no Mock
            mock_capture.set_frame(frame)
            
            # Executa o passo do caso de uso
            # (internamente ele fará a detecção estrutural e processará se houver match)
            is_triggered = use_case.execute_step(frame, image_preprocessor_service)
            
            if not is_triggered:
                # Se não disparou, fazemos uma leitura diagnóstico para log visual da simulação
                _, score, _, _ = detector_service.detect_by_template(frame)
                print(f"  [Ignorado] Tela normal ou menu (Match: {score:.4f} | Limiar: {threshold})")
            else:
                print(f"  [Sucesso] Processado OCR e telemetria gravada para a imagem.")
            
            # Reseta o estado ativo do detector para permitir testes sequenciais em lote na simulação
            detector_service.is_active = False
                
    print("\n" + "=" * 60)
    print("          SIMULAÇÃO CONCLUÍDA")
    print("  Verifique o arquivo 'telemetria_simulada.csv' e a pasta 'capturas_simuladas/'")
    print("=" * 60)

if __name__ == "__main__":
    run_simulation()
