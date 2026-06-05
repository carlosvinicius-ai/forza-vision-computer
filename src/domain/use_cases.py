import time
from src.domain.entities import TelemetryRecord

class CaptureTelemetryUseCase:
    def __init__(self, capture_service, detector_service, ocr_service, telemetry_repo, dataset_repo, target_player="CarlinCarlinhus"):
        self.capture_service = capture_service
        self.detector_service = detector_service
        self.ocr_service = ocr_service
        self.telemetry_repo = telemetry_repo
        self.dataset_repo = dataset_repo
        self.target_player = target_player

    def execute_step(self, frame, image_preprocessor_service):
        """
        Executa um único passo de monitoramento.
        Se a tela de fim de corrida for detectada, executa o fluxo completo do OCR e grava os dados.
        Retorna True se disparou o fluxo de gravação, False caso contrário.
        """
        should_trigger_ocr, anchor = self.detector_service.process_frame(frame)
        if not should_trigger_ocr:
            return False

        # 1. Aguarda estabilização da tela para carregamento dos tempos
        print("\n[Estabilização] Aguardando 2.0 segundos para estabilização da tela...")
        time.sleep(2.0)

        # 2. Captura um frame atualizado e limpo
        fresh_frame = self.capture_service.capture()
        if fresh_frame is None:
            print("[Aviso] Não foi possível capturar frame limpo após estabilização.")
            self.detector_service.report_ocr_status(success=False)
            return False

        # 3. Recalcula a âncora no frame limpo para precisão geométrica
        _, _, max_loc, t_shape = self.detector_service.detect_by_template(fresh_frame)
        if max_loc:
            x, y, w, h = max_loc[0], max_loc[1], t_shape[1], t_shape[0]
        else:
            x, y, w, h = anchor

        # 4. Define as coordenadas geométricas dinâmicas das ROIs
        h_frame, w_frame, _ = fresh_frame.shape
        
        # Pista: acima da tabela, estendido
        x_track = max(0, int(x - w * 0.08))
        y_track = max(0, int(y - h * 2.2))
        w_track = int(w * 0.85)
        h_track = int(h * 2.0)
        
        x_track = min(x_track, w_frame - 1)
        y_track = min(y_track, h_frame - 1)
        w_track = min(w_track, w_frame - x_track)
        h_track = min(h_track, h_frame - y_track)
        
        track_roi = fresh_frame[y_track:y_track+h_track, x_track:x_track+w_track]

        # Tabela: abaixo do cabeçalho
        x_table = max(0, int(x - w * 0.12))
        y_table = int(y + h * 0.9)
        w_table = int(w * 1.25)
        h_table = int(h * 13.0)
        
        x_table = min(x_table, w_frame - 1)
        y_table = min(y_table, h_frame - 1)
        w_table = min(w_table, w_frame - x_table)
        h_table = min(h_table, h_frame - y_table)
        
        table_roi = fresh_frame[y_table:y_table+h_table, x_table:x_table+w_table]

        # 5. Pré-processa as imagens usando o serviço de pré-processamento
        track_bin = image_preprocessor_service.preprocess(track_roi)
        table_bin = image_preprocessor_service.preprocess(table_roi)

        # Salva as ROIs temporárias para fins de calibração/depuração rápida local
        image_preprocessor_service.save_temp_images(track_bin, table_bin)

        # 6. Executa OCR
        print("[OCR] Extraindo texto da Pista...")
        track_texts = self.ocr_service.extract_text(track_bin)
        
        print("[OCR] Extraindo texto da Tabela de Classificação...")
        table_texts = self.ocr_service.extract_text(table_bin)
        print(f"[OCR] Sucesso! Linhas lidas: {len(track_texts) + len(table_texts)}")

        # 7. Traduz para dados estruturados
        telemetry_data = self.telemetry_repo.parse_telemetry(track_texts, table_texts, self.target_player)
        
        # Validação do tempo para evitar registros inválidos ou incompletos
        tempo_valido = telemetry_data.get("tempo") not in [None, "N/A", "--:--.---", ""]
        if not tempo_valido:
            print(f"[Aviso] Telemetria sem tempo válido (Tempo lido: {telemetry_data.get('tempo')}). Recusando registro.")
            self.detector_service.report_ocr_status(success=False)
            return False

        # 8. Salva o frame completo final de auditoria
        screenshot_path = self.telemetry_repo.save_screenshot(fresh_frame)

        # 9. Converte em Entidade de Domínio e persiste
        record = TelemetryRecord(
            pista=telemetry_data["pista"],
            posicao=telemetry_data["posicao"],
            jogador=telemetry_data["jogador"],
            carro=telemetry_data["carro"],
            classe=telemetry_data["classe"],
            pi=telemetry_data["pi"],
            tempo=telemetry_data["tempo"],
            screenshot_path=screenshot_path
        )
        self.telemetry_repo.save(record)

        # 10. Grava no Dataset de retreinamento
        self.dataset_repo.save_to_dataset(fresh_frame, track_roi, table_roi, record.to_dict())
        
        self.detector_service.report_ocr_status(success=True)
        return True
