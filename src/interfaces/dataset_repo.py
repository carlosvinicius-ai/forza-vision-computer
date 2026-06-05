from abc import ABC, abstractmethod

class DatasetRepository(ABC):
    @abstractmethod
    def save_to_dataset(self, frame, track_roi, table_roi, telemetry_data):
        """Salva o frame, as ROIs cortadas e os metadados para retreinamento de modelo."""
        pass
