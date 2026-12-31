"""Domain entity for Forza end-of-race telemetry records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class TelemetryRecord:
    pista: str
    posicao: str
    jogador: str
    carro: str
    classe: str
    pi: str
    tempo: str
    screenshot_path: str
    melhor_volta: str | None = None
    voltas: int | None = None
    data_hora: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def position_int(self) -> int | None:
        cleaned = (self.posicao or "").strip()
        if cleaned.isdigit():
            val = int(cleaned)
            if 1 <= val <= 12:
                return val
        return None

    def pi_int(self) -> int | None:
        cleaned = (self.pi or "").strip()
        return int(cleaned) if cleaned.isdigit() else None

    def normalized_class(self) -> str | None:
        cleaned = (self.classe or "").strip().upper()
        if not cleaned or cleaned == "N/A":
            return None
        return cleaned

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.data_hora,
            "pista": self.pista,
            "posicao": self.posicao,
            "jogador": self.jogador,
            "carro": self.carro,
            "classe": self.classe,
            "pi": self.pi,
            "tempo": self.tempo,
            "melhor_volta": self.melhor_volta or "",
            "voltas": self.voltas,
            "screenshot_path": self.screenshot_path,
        }
