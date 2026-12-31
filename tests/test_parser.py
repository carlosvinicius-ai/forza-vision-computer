"""Regression tests for ForzaTelemetryParser (Stage 4)."""

import unittest

from src.experiments.forza_telemetry.parser import (
    ForzaTelemetryParser,
    estimate_laps_count,
)


class TestForzaTelemetryParser(unittest.TestCase):
    def setUp(self) -> None:
        self.parser = ForzaTelemetryParser(
            target_player="CarlinCarlinhus",
            aliases=("carlin", "carlinhus"),
        )

    def test_parses_multiline_leaderboard_strategy_b(self) -> None:
        track_lines = ["Resultados da Corrida", "Circuito de Daikoku"]
        table_lines = [
            "01",
            "CarlinCarlinhus",
            "Mazda MX-5 RF",
            "B",
            "509",
            "02:42,496",
        ]
        result = self.parser.parse(track_lines, table_lines)
        self.assertEqual(result["pista"], "Circuito de Daikoku")
        self.assertEqual(result["posicao"], "01")
        self.assertEqual(result["jogador"], "CarlinCarlinhus")
        self.assertEqual(result["carro"], "Mazda MX-5 RF")
        self.assertEqual(result["classe"], "B")
        self.assertEqual(result["pi"], "509")
        self.assertEqual(result["tempo"], "02:42.496")

    def test_fuzzy_matches_ocr_distorted_player_name(self) -> None:
        track_lines = ["Circuito de Shirakawa"]
        table_lines = [
            "12",
            "CarllnCarllnhus",
            "Nissan Silvia 1989",
            "500",
            "03:01.648",
        ]
        result = self.parser.parse(track_lines, table_lines)
        self.assertEqual(result["posicao"], "12")
        self.assertEqual(result["jogador"], "CarllnCarllnhus")
        self.assertEqual(result["carro"], "Nissan Silvia 1989")
        # Only numeric PI present -> class inferred as D (100..500)
        self.assertEqual(result["classe"], "D")
        self.assertEqual(result["pi"], "500")
        self.assertEqual(result["tempo"], "03:01.648")

    def test_parses_single_line_strategy_a(self) -> None:
        track_lines = ["Classificação", "Investida do Girassol"]
        table_lines = ["01 CarlinCarlinhus Ferrari Roma A 735 01:45,606"]
        result = self.parser.parse(track_lines, table_lines)
        self.assertEqual(result["pista"], "Investida do Girassol")
        self.assertEqual(result["posicao"], "01")
        self.assertEqual(result["classe"], "A")
        self.assertEqual(result["pi"], "735")
        self.assertEqual(result["tempo"], "01:45.606")

    def test_returns_invalid_time_when_player_missing(self) -> None:
        result = self.parser.parse(["Kita Ine"], ["01", "OutroJogador", "Supra", "02:10.000"])
        self.assertEqual(result["pista"], "Kita Ine")
        self.assertEqual(result["tempo"], "--:--.---")

    def test_parses_s1_and_s2_classes_without_overwriting_by_pi(self) -> None:
        track_lines = ["Investida de Shimanoyama"]
        table_lines = [
            "01",
            "CarlinCarlinhus",
            "Ford GT 2017",
            "S1",
            "757",
            "100%",
            "02:16,303",
        ]
        result = self.parser.parse(track_lines, table_lines)
        self.assertEqual(result["pista"], "Investida de Shimanoyama")
        self.assertEqual(result["carro"], "Ford GT 2017")
        self.assertEqual(result["classe"], "S1")
        self.assertEqual(result["pi"], "757")
        self.assertEqual(result["tempo"], "02:16.303")

    def test_infer_class_from_pi_boundaries(self) -> None:
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(500), "D")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(501), "C")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(650), "B")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(750), "A")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(884), "S1")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(950), "S2")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi(1000), "X")
        self.assertEqual(ForzaTelemetryParser.infer_class_from_pi("N/A"), "N/A")

    def test_parses_best_lap_time_in_circuit_strategy_b(self) -> None:
        track_lines = ["Circuito de Edo"]
        table_lines = [
            "01",
            "CarlinCarlinhus",
            "Toyota GR86 2022",
            "B",
            "556",
            "01:43,036",
            "05:19,052",
            "02",
            "RivalBot",
            "01:43,411",
            "05:19,494",
        ]
        result = self.parser.parse(track_lines, table_lines)
        self.assertEqual(result["melhor_volta"], "01:43.036")
        self.assertEqual(result["tempo"], "05:19.052")
        self.assertEqual(estimate_laps_count(result["tempo"], result["melhor_volta"], "Circuito de Edo"), 3)

    def test_estimate_laps_count_rules(self) -> None:
        # 4m (240s) with 50s best lap -> floor(240/50) = 4 laps
        self.assertEqual(estimate_laps_count("04:00.000", "00:50.000", "Circuito de Teste"), 4)
        # Sprint without best lap -> 1
        self.assertEqual(estimate_laps_count("02:42.496", None, "Investida de Shuto"), 1)
        # Circuit without best lap -> None (avoid misleading 1-lap speed)
        self.assertIsNone(estimate_laps_count("05:19.052", None, "Circuito de Edo"))


if __name__ == "__main__":
    unittest.main()
