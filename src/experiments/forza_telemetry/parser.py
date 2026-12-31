"""Heuristic OCR text parser for Forza Horizon end-of-race leaderboards."""

from __future__ import annotations

import difflib
import math
import re
from typing import Sequence


def parse_time_str_to_seconds(time_str: str | None) -> float | None:
    """Convert Forza time strings like '02:42.496', '01:43,036', or '02.16.30' to seconds."""
    if not time_str:
        return None
    m = re.match(r"^(\d{1,2})[:\.](\d{2})[:\.,](\d{2,3})$", str(time_str).strip())
    if not m:
        return None
    minutes = int(m.group(1))
    seconds = int(m.group(2))
    frac_str = m.group(3)
    frac = int(frac_str) / (100.0 if len(frac_str) == 2 else 1000.0)
    total = minutes * 60 + seconds + frac
    return round(total, 3) if total > 0 else None


def is_circuit_track_name(track_name: str | None) -> bool:
    """Heuristic check for lap-based events (circuit/mixed) vs point-to-point sprints."""
    low = (track_name or "").lower()
    return "circuito" in low or "corrida mista" in low


def estimate_laps_count(
    final_time: str | None,
    best_lap_time: str | None,
    track_name: str | None = None,
) -> int | None:
    """Estimate number of laps using floor(final_time / best_lap_time) when best lap exists."""
    final_s = parse_time_str_to_seconds(final_time)
    best_s = parse_time_str_to_seconds(best_lap_time)
    if final_s and best_s and final_s >= best_s * 1.75:
        return max(2, int(math.floor(final_s / best_s)))
    if not best_lap_time and track_name and not is_circuit_track_name(track_name):
        return 1
    return None


class ForzaTelemetryParser:
    """Parses raw OCR text lines from track and leaderboard ROIs into structured fields."""

    TIME_PATTERN = re.compile(r"(\d{1,2}[:\.]\d{2}[\.,]\d{3}|\d{1,2}[:\.]\d{2}[\.,]\d{2})")
    CLASS_PATTERN = re.compile(r"\b((?:S[12]|[DABCRXE])\s*\d{3}|(?:S[12]|[DABCRXE])\b|\b\d{3}\b)", re.IGNORECASE)
    CLASS_TOKEN_PATTERN = re.compile(r"^(?:S[12]|[DABCRXE])$", re.IGNORECASE)
    TRACK_NOISE_WORDS = ("classificação", "resultados", "evento", "corrida", "tempo")

    def __init__(
        self,
        target_player: str = "CarlinCarlinhus",
        aliases: Sequence[str] = ("carlin", "carlinhus"),
    ) -> None:
        self.target_player = target_player
        self.aliases = [a.lower() for a in aliases if a]

    @staticmethod
    def infer_class_from_pi(pi_val: str | int) -> str:
        """Infer Forza car class letter from numeric Performance Index (PI)."""
        try:
            val = int(pi_val)
            if 100 <= val <= 500:
                return "D"
            if 501 <= val <= 600:
                return "C"
            if 601 <= val <= 700:
                return "B"
            if 701 <= val <= 800:
                return "A"
            if 801 <= val <= 900:
                return "S1"
            if 901 <= val <= 999:
                return "S2"
            if val > 999:
                return "X"
        except Exception:
            pass
        return "N/A"

    def parse(
        self,
        track_lines: Sequence[str],
        leaderboard_lines: Sequence[str],
        target_player: str | None = None,
    ) -> dict[str, str]:
        """Extract track, position, player, car, class, PI, and final time from OCR lines."""
        player_query = target_player or self.target_player
        player_query_lower = player_query.lower()

        track_name = "Desconhecido"
        if track_lines:
            clean_lines = [line.strip() for line in track_lines if len(line.strip()) > 3]
            filtered = [
                line
                for line in clean_lines
                if not any(word in line.lower() for word in self.TRACK_NOISE_WORDS)
            ]
            if filtered:
                track_name = filtered[0]
            elif clean_lines:
                track_name = clean_lines[0]

        position = "N/A"
        player_found = player_query
        car = "Desconhecido"
        car_class = "N/A"
        best_lap_time = ""
        final_time = "--:--.---"

        target_idx = -1
        best_ratio = 0.0

        for i, line in enumerate(leaderboard_lines):
            clean_line = line.replace("[", "").replace("]", "").replace("(", "").replace(")", "").strip()
            clean_line_lower = clean_line.lower()
            if player_query_lower in clean_line_lower or any(alias in clean_line_lower for alias in self.aliases):
                target_idx = i
                player_found = clean_line
                best_ratio = 1.0
                break

        if target_idx == -1:
            fuzzy_targets = [player_query_lower, *self.aliases]
            for i, line in enumerate(leaderboard_lines):
                clean_line = line.replace("[", "").replace("]", "").replace("(", "").replace(")", "").strip()
                clean_line_lower = clean_line.lower()
                if len(clean_line_lower) < 5:
                    continue
                max_ratio = max(
                    difflib.SequenceMatcher(None, target, clean_line_lower).ratio()
                    for target in fuzzy_targets
                )
                if max_ratio > best_ratio and max_ratio >= 0.60:
                    best_ratio = max_ratio
                    target_idx = i
                    player_found = clean_line

        if target_idx != -1:
            print(f"[Parser] Jogador '{player_query}' encontrado na linha {target_idx}: '{leaderboard_lines[target_idx]}'")
            target_line = leaderboard_lines[target_idx]
            times = self.TIME_PATTERN.findall(target_line)
            classes = self.CLASS_PATTERN.findall(target_line)

            if times or len(target_line) > 25:
                if len(times) >= 2:
                    t_prev = times[-2].replace(",", ".")
                    t_last = times[-1].replace(",", ".")
                    s_prev = parse_time_str_to_seconds(t_prev)
                    s_last = parse_time_str_to_seconds(t_last)
                    if s_prev and s_last and s_last >= s_prev * 1.75:
                        best_lap_time = t_prev
                        final_time = t_last
                    else:
                        final_time = t_last
                elif times:
                    final_time = times[-1].replace(",", ".")
                if classes:
                    car_class = classes[0].upper()

                pos_match = re.match(r"^(\d+)\b", target_line.strip())
                if pos_match:
                    position = pos_match.group(1)
                elif target_idx - 1 >= 0:
                    prev_line = leaderboard_lines[target_idx - 1].strip()
                    if prev_line.isdigit():
                        position = prev_line

                car_part = target_line
                car_part = re.sub(r"^\d+\s*", "", car_part)
                car_part = re.sub(re.escape(player_query), "", car_part, flags=re.IGNORECASE)
                for t_val in times:
                    car_part = car_part.replace(t_val, "")
                if classes:
                    car_part = re.sub(re.escape(classes[0]), "", car_part)
                car_clean = re.sub(r"[\s\-:|]+", " ", car_part).strip()
                if len(car_clean) > 2:
                    car = car_clean
            else:
                # Strategy B: values split across consecutive OCR lines
                candidates = []
                for offset in (-1, -2):
                    idx = target_idx + offset
                    if 0 <= idx < len(leaderboard_lines):
                        candidate = leaderboard_lines[idx].strip()
                        if candidate.isdigit() and 1 <= int(candidate) <= 12:
                            candidates.append(candidate)

                if candidates:
                    candidates.sort(key=len, reverse=True)
                    position = candidates[0]

                if target_idx + 1 < len(leaderboard_lines):
                    candidate = leaderboard_lines[target_idx + 1].strip()
                    if (
                        not self.TIME_PATTERN.search(candidate)
                        and not self.CLASS_PATTERN.search(candidate)
                        and "%" not in candidate
                    ):
                        car = candidate

                found_times: list[str] = []
                for offset in range(1, 7):
                    idx = target_idx + offset
                    if 0 <= idx < len(leaderboard_lines):
                        line_text = leaderboard_lines[idx].strip()
                        # Stop before spilling into the next driver row (position token after time found)
                        if found_times and line_text.isdigit() and 1 <= int(line_text) <= 12:
                            break
                        t_match = self.TIME_PATTERN.findall(line_text)
                        for t_raw in t_match:
                            t_norm = t_raw.replace(",", ".")
                            found_times.append(t_norm)
                            if len(found_times) >= 2:
                                break
                        c_match = self.CLASS_PATTERN.findall(line_text)
                        if c_match and not found_times:
                            val = c_match[0].upper()
                            if car_class == "N/A":
                                car_class = val
                            else:
                                current = car_class.strip()
                                new_val = val.strip()
                                if self.CLASS_TOKEN_PATTERN.match(current) and new_val.isdigit():
                                    car_class = f"{current} {new_val}"
                                elif current.isdigit() and self.CLASS_TOKEN_PATTERN.match(new_val):
                                    car_class = f"{new_val} {current}"
                        if len(found_times) >= 2:
                            break

                if len(found_times) >= 2:
                    s_first = parse_time_str_to_seconds(found_times[0])
                    s_second = parse_time_str_to_seconds(found_times[1])
                    if s_first and s_second and s_second >= s_first * 1.75:
                        best_lap_time = found_times[0]
                        final_time = found_times[1]
                    else:
                        final_time = found_times[0]
                elif len(found_times) == 1:
                    final_time = found_times[0]
        else:
            print(f"[Parser] Jogador '{player_query}' não foi encontrado nas linhas da tabela.")

        class_letter = "N/A"
        class_pi = "N/A"

        if car_class and car_class != "N/A":
            match = re.match(r"^(S[12]|[DABCRXE]+)\s*(\d+)$", car_class.strip(), re.IGNORECASE)
            if match:
                class_letter = match.group(1).upper()
                class_pi = match.group(2)
            elif self.CLASS_TOKEN_PATTERN.match(car_class.strip()):
                class_letter = car_class.strip().upper()
            elif car_class.strip().isdigit():
                class_pi = car_class.strip()
                class_letter = self.infer_class_from_pi(class_pi)

        return {
            "pista": track_name,
            "posicao": position,
            "jogador": player_found,
            "carro": car,
            "classe": class_letter,
            "pi": class_pi,
            "tempo": final_time,
            "melhor_volta": best_lap_time,
        }
