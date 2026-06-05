from abc import ABC, abstractmethod

class TelemetryRepository(ABC):
    @abstractmethod
    def save(self, telemetry_record):
        """Salva a entidade TelemetryRecord no repositório de persistência."""
        pass

    @abstractmethod
    def parse_telemetry(self, track_lines, leaderboard_lines, target_player):
        """Traduz as linhas de OCR cruas em um dicionário estruturado compatível."""
        pass

    @abstractmethod
    def save_screenshot(self, frame):
        """Salva a imagem do frame em disco para fins de histórico e auditoria."""
        pass
