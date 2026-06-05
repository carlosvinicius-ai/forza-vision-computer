from datetime import datetime

class TelemetryRecord:
    def __init__(self, pista, posicao, jogador, carro, classe, pi, tempo, screenshot_path, data_hora=None):
        self.data_hora = data_hora or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.pista = pista
        self.posicao = posicao
        self.jogador = jogador
        self.carro = carro
        self.classe = classe
        self.pi = pi
        self.tempo = tempo
        self.screenshot_path = screenshot_path

    def to_dict(self):
        return {
            "timestamp": self.data_hora,
            "pista": self.pista,
            "posicao": self.posicao,
            "jogador": self.jogador,
            "carro": self.carro,
            "classe": self.classe,
            "pi": self.pi,
            "tempo": self.tempo,
            "screenshot_path": self.screenshot_path
        }
