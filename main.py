import time
import json
import os
import cv2

# Imports do Domínio e Casos de Uso
from src.domain.use_cases import CaptureTelemetryUseCase

# Imports de Infraestrutura (Adapters)
from src.infrastructure.capture.window_capture import WindowCapture
from src.infrastructure.vision.race_detector import OpenCVRaceDetector
from src.infrastructure.ocr.ocr_providers import EasyOCRProvider, GoogleVisionOCRProvider
from src.infrastructure.preprocessing.image_preprocessor import OpenCVImagePreprocessor
from src.infrastructure.persistence.csv_telemetry_repository import CSVTelemetryRepository
from src.infrastructure.persistence.json_dataset_repository import JSONDatasetRepository

def load_config(config_path="config.json"):
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[Erro] Falha ao carregar {config_path}: {e}")
        return {
            "window_title": "Xbox",
            "detection_threshold": 0.55,
            "template_path": "imagens/Final Corrida/Captura de tela 2026-05-25 205555.png",
            "ocr_provider": "easyocr",
            "csv_path": "telemetria_forza.csv"
        }

def main():
    print("=" * 60)
    print("  FORZA TELEMETRY CAPTURE SYSTEM (CLEAN ARCHITECTURE)")
    print("=" * 60)

    # 1. Carrega configurações
    config = load_config()
    
    # 2. Inicializa os componentes de Infraestrutura
    capture_service = WindowCapture(window_title=config.get("window_title", "Xbox"))
    
    template_path = config.get("template_path")
    threshold = config.get("detection_threshold", 0.55)
    detector_service = OpenCVRaceDetector(template_path=template_path, threshold=threshold)
    
    ocr_choice = config.get("ocr_provider", "easyocr").lower()
    if ocr_choice == "google":
        ocr_service = GoogleVisionOCRProvider(credentials_path=config.get("google_credentials_path", "credentials.json"))
    else:
        ocr_service = EasyOCRProvider()
        
    image_preprocessor_service = OpenCVImagePreprocessor()
    
    telemetry_repo = CSVTelemetryRepository(csv_path=config.get("csv_path", "telemetria_forza.csv"))
    dataset_repo = JSONDatasetRepository()
    
    # 3. Inicializa o Caso de Uso com Injeção de Dependências
    use_case = CaptureTelemetryUseCase(
        capture_service=capture_service,
        detector_service=detector_service,
        ocr_service=ocr_service,
        telemetry_repo=telemetry_repo,
        dataset_repo=dataset_repo,
        target_player="CarlinCarlinhus"
    )
    
    print("\n[Inicialização] Todos os módulos carregados com sucesso!")
    print(f"[*] Janela a monitorar: '{capture_service.window_title}'")
    print(f"[*] Limiar do Detector: {threshold}")
    print(f"[*] Motor OCR ativo: {ocr_choice.upper()}")
    print("\nIniciando o loop de monitoramento leve (Pressione Ctrl+C para encerrar)...")
    
    loop_interval = 0.2
    last_diag_time = 0.0
    diag_interval = 5.0
    
    try:
        while True:
            frame = capture_service.capture()
            
            if frame is None:
                print("[Aviso] Janela do Xbox não encontrada ou minimizada. Tentando novamente...", end="\r")
                time.sleep(2.0)
                continue
                
            current_time = time.time()
            if current_time - last_diag_time >= diag_interval:
                _, score, _, _ = detector_service.detect_by_template(frame)
                print(f"[Diag] Monitorando... Match do Cabeçalho: {score:.4f} (limiar: {detector_service.threshold}) | Estado: {'GATILHAR OCR' if (score >= detector_service.threshold) else 'Aguardando fim de corrida'}   ", end="\r")
                last_diag_time = current_time

            # Executa o passo de verificação e gravação do caso de uso
            use_case.execute_step(frame, image_preprocessor_service)
            
            time.sleep(loop_interval)
            
    except KeyboardInterrupt:
        print("\n[Encerrado] Sistema de Telemetria finalizado pelo usuário.")
    except Exception as e:
        print(f"\n[Fatal] Erro crítico no loop principal: {e}")

if __name__ == "__main__":
    main()
