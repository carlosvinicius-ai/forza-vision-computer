import cv2
import os
import json
from datetime import datetime
from src.interfaces.dataset_repo import DatasetRepository

class JSONDatasetRepository(DatasetRepository):
    def save_to_dataset(self, frame, track_roi, table_roi, telemetry_data):
        """
        Salva o frame, as ROIs cortadas e os metadados para retreinamento de modelo.
        """
        dataset_dir = "dataset"
        img_dir = os.path.join(dataset_dir, "imagens")
        roi_track_dir = os.path.join(dataset_dir, "rois_pista")
        roi_table_dir = os.path.join(dataset_dir, "rois_tabela")
        
        for d in [img_dir, roi_track_dir, roi_table_dir]:
            if not os.path.exists(d):
                os.makedirs(d)
                
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        img_filename = f"race_{timestamp}.png"
        track_filename = f"track_{timestamp}.png"
        table_filename = f"table_{timestamp}.png"
        
        img_path = os.path.join(img_dir, img_filename)
        track_path = os.path.join(roi_track_dir, track_filename)
        table_path = os.path.join(roi_table_dir, table_filename)
        
        cv2.imwrite(img_path, frame)
        cv2.imwrite(track_path, track_roi)
        cv2.imwrite(table_path, table_roi)
        
        labels_json_path = os.path.join(dataset_dir, "labels.json")
        labels_data = []
        if os.path.exists(labels_json_path):
            try:
                with open(labels_json_path, 'r', encoding='utf-8') as f:
                    labels_data = json.load(f)
            except Exception as e:
                print(f"[Aviso] Falha ao carregar labels.json: {e}")
                labels_data = []
                
        entry = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "imagem_completa": img_path.replace("\\", "/"),
            "roi_pista": track_path.replace("\\", "/"),
            "roi_tabela": table_path.replace("\\", "/"),
            "telemetria": telemetry_data
        }
        labels_data.append(entry)
        
        try:
            with open(labels_json_path, 'w', encoding='utf-8') as f:
                json.dump(labels_data, f, indent=4, ensure_ascii=False)
            print(f"[Dataset] Sucesso! Entrada registrada para retreinamento em '{labels_json_path}'.")
        except Exception as e:
            print(f"[Erro Dataset] Falha ao gravar metadados de dataset: {e}")
