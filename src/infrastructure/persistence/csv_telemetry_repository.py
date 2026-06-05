import csv
import os
import re
import cv2
import difflib
from datetime import datetime
from src.interfaces.telemetry_repo import TelemetryRepository

class CSVTelemetryRepository(TelemetryRepository):
    def __init__(self, csv_path="telemetria_forza.csv", screenshot_dir="capturas_fim"):
        self.csv_path = csv_path
        self.screenshot_dir = screenshot_dir
        
        if not os.path.exists(self.screenshot_dir):
            os.makedirs(self.screenshot_dir)
            print(f"[Info] Diretório criado para salvar capturas finais: {self.screenshot_dir}")
            
        # Executa migração transparente se necessário
        self._migrate_csv_if_needed()
            
        if not os.path.exists(self.csv_path):
            with open(self.csv_path, mode='w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["Data_Hora", "Pista", "Posicao", "Jogador", "Carro", "Classe", "PI", "Tempo_Final", "Imagem_Arquivo"])
            print(f"[Info] Arquivo CSV inicializado em: {self.csv_path}")

    @staticmethod
    def infer_class_from_pi(pi_val):
        """Infere a classe da letra com base no valor numérico do PI conforme features.md"""
        try:
            val = int(pi_val)
            if 100 <= val <= 500:
                return "D"
            elif 501 <= val <= 600:
                return "C"
            elif 601 <= val <= 700:
                return "B"
            elif 701 <= val <= 800:
                return "A"
            elif 801 <= val <= 900:
                return "S1"
            elif 901 <= val <= 999:
                return "S2"
            elif val > 999:
                return "X"
        except Exception:
            pass
        return "N/A"

    def _migrate_csv_if_needed(self):
        """Migra de forma transparente o CSV se ele estiver no formato antigo."""
        if os.path.exists(self.csv_path):
            try:
                with open(self.csv_path, mode='r', encoding='utf-8') as f:
                    reader = csv.reader(f)
                    header = next(reader, None)
                    
                if header and "PI" not in header:
                    print(f"[Migração] Detectado CSV com layout antigo. Iniciando migração para separar Classe/PI...")
                    backup_path = self.csv_path + ".bak"
                    if os.path.exists(backup_path):
                        os.remove(backup_path)
                    os.rename(self.csv_path, backup_path)
                    
                    with open(backup_path, mode='r', encoding='utf-8') as f_in, \
                         open(self.csv_path, mode='w', newline='', encoding='utf-8') as f_out:
                        reader = csv.reader(f_in)
                        writer = csv.writer(f_out)
                        
                        writer.writerow(["Data_Hora", "Pista", "Posicao", "Jogador", "Carro", "Classe", "PI", "Tempo_Final", "Imagem_Arquivo"])
                        
                        next(reader, None)
                        
                        count = 0
                        for row in reader:
                            if len(row) >= 8:
                                timestamp, pista, posicao, jogador, carro, classe_antiga, tempo_final, imagem_arquivo = row[:8]
                                
                                class_letter = "N/A"
                                class_pi = "N/A"
                                if classe_antiga and classe_antiga != "N/A":
                                    parts = classe_antiga.strip().split()
                                    if len(parts) >= 2:
                                        class_letter = parts[0].upper()
                                        class_pi = parts[1]
                                    elif len(parts) == 1:
                                        val = parts[0]
                                        if val.isdigit():
                                            class_pi = val
                                            class_letter = self.infer_class_from_pi(val)
                                        else:
                                            class_letter = val.upper()
                                            
                                writer.writerow([timestamp, pista, posicao, jogador, carro, class_letter, class_pi, tempo_final, imagem_arquivo])
                                count += 1
                        print(f"[Migração] Sucesso! {count} registros antigos migrados. Backup original salvo em '{backup_path}'.")
            except Exception as e:
                print(f"[Erro] Falha ao migrar arquivo CSV existente: {e}")

    def save_screenshot(self, frame):
        """Salva o frame de classificação final em disco com data/hora no nome."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"race_{timestamp}.jpg"
        filepath = os.path.join(self.screenshot_dir, filename)
        cv2.imwrite(filepath, frame)
        print(f"[Info] Frame da tela final salvo em: {filepath}")
        return filepath

    def parse_telemetry(self, track_lines, leaderboard_lines, target_player="CarlinCarlinhus"):
        """Analisa as linhas de texto cruas para extrair a telemetria do jogador."""
        track_name = "Desconhecido"
        if track_lines:
            clean_lines = [l.strip() for l in track_lines if len(l.strip()) > 3]
            noise_words = ["classificação", "resultados", "evento", "corrida", "tempo"]
            filtered = []
            for line in clean_lines:
                if not any(word in line.lower() for word in noise_words):
                    filtered.append(line)
            if filtered:
                track_name = filtered[0]
            elif clean_lines:
                track_name = clean_lines[0]

        position = "N/A"
        player_found = target_player
        car = "Desconhecido"
        car_class = "N/A"
        final_time = "--:--.---"

        time_pattern = re.compile(r'(\d{1,2}[:\.]\d{2}[\.,]\d{3}|\d{1,2}[:\.]\d{2}[\.,]\d{2})')
        class_pattern = re.compile(r'\b([SADBCXE]\s*\d{3}|[SADBCXE]\b|\b\d{3}\b)', re.IGNORECASE)

        target_idx = -1
        best_ratio = 0.0
        
        for i, line in enumerate(leaderboard_lines):
            clean_line = line.replace('[', '').replace(']', '').replace('(', '').replace(')', '').strip()
            clean_line_lower = clean_line.lower()
            if target_player.lower() in clean_line_lower or any(part in clean_line_lower for part in ["carlin", "carlinhus"]):
                target_idx = i
                player_found = clean_line
                best_ratio = 1.0
                break
                
        if target_idx == -1:
            for i, line in enumerate(leaderboard_lines):
                clean_line = line.replace('[', '').replace(']', '').replace('(', '').replace(')', '').strip()
                clean_line_lower = clean_line.lower()
                if len(clean_line_lower) < 5:
                    continue
                ratio_full = difflib.SequenceMatcher(None, target_player.lower(), clean_line_lower).ratio()
                ratio_part1 = difflib.SequenceMatcher(None, "carlinhus", clean_line_lower).ratio()
                ratio_part2 = difflib.SequenceMatcher(None, "carlin", clean_line_lower).ratio()
                
                max_ratio = max(ratio_full, ratio_part1, ratio_part2)
                if max_ratio > best_ratio and max_ratio >= 0.60:
                    best_ratio = max_ratio
                    target_idx = i
                    player_found = clean_line

        if target_idx != -1:
            print(f"[Parser] Jogador '{target_player}' encontrado na linha {target_idx}: '{leaderboard_lines[target_idx]}'")
            target_line = leaderboard_lines[target_idx]
            times = time_pattern.findall(target_line)
            classes = class_pattern.findall(target_line)
            
            if times or len(target_line) > 25:
                if times:
                    final_time = times[-1].replace(',', '.')
                if classes:
                    car_class = classes[0].upper()

                pos_match = re.match(r'^(\d+)\b', target_line.strip())
                if pos_match:
                    position = pos_match.group(1)
                elif target_idx - 1 >= 0:
                    prev_line = leaderboard_lines[target_idx - 1].strip()
                    if prev_line.isdigit():
                        position = prev_line

                car_part = target_line
                car_part = re.sub(r'^\d+\s*', '', car_part)
                car_part = re.sub(re.escape(target_player), '', car_part, flags=re.IGNORECASE)
                if times:
                    car_part = car_part.replace(times[0], '')
                if classes:
                    car_part = re.sub(re.escape(classes[0]), '', car_part)
                car_clean = re.sub(r'[\s\-:|]+', ' ', car_part).strip()
                if len(car_clean) > 2:
                    car = car_clean
            else:
                # Estratégia B
                candidates = []
                for offset in [-1, -2]:
                    idx = target_idx + offset
                    if 0 <= idx < len(leaderboard_lines):
                        candidate = leaderboard_lines[idx].strip()
                        if candidate.isdigit() and 1 <= int(candidate) <= 12:
                            candidates.append(candidate)
                
                if candidates:
                    candidates.sort(key=lambda x: len(x), reverse=True)
                    position = candidates[0]

                if target_idx + 1 < len(leaderboard_lines):
                    candidate = leaderboard_lines[target_idx + 1].strip()
                    if not time_pattern.search(candidate) and not class_pattern.search(candidate) and "%" not in candidate:
                        car = candidate

                for offset in range(1, 6):
                    idx = target_idx + offset
                    if 0 <= idx < len(leaderboard_lines):
                        line_text = leaderboard_lines[idx].strip()
                        t_match = time_pattern.findall(line_text)
                        if t_match:
                            final_time = t_match[-1].replace(',', '.')
                        c_match = class_pattern.findall(line_text)
                        if c_match:
                            val = c_match[0].upper()
                            if car_class == "N/A":
                                car_class = val
                            else:
                                current = car_class.strip()
                                new_val = val.strip()
                                if current.isalpha() and new_val.isdigit():
                                    car_class = f"{current} {new_val}"
                                elif current.isdigit() and new_val.isalpha():
                                    car_class = f"{new_val} {current}"
        else:
            print(f"[Parser] Jogador '{target_player}' não foi encontrado nas linhas da tabela.")

        class_letter = "N/A"
        class_pi = "N/A"
        
        if car_class and car_class != "N/A":
            match = re.match(r'^([SADBCXE]+)\s*(\d+)$', car_class.strip())
            if match:
                class_letter = match.group(1).upper()
                class_pi = match.group(2)
            else:
                if car_class.strip().isalpha():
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
            "tempo": final_time
        }

    def save(self, record):
        """Salva a entidade TelemetryRecord no arquivo CSV."""
        try:
            with open(self.csv_path, mode='a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow([
                    record.data_hora,
                    record.pista,
                    record.posicao,
                    record.jogador,
                    record.carro,
                    record.classe,
                    record.pi,
                    record.tempo,
                    os.path.basename(record.screenshot_path)
                ])
            print(f"[CSV] Telemetria registrada com sucesso no CSV!")
            print(f"  Pista: {record.pista}")
            print(f"  Posição: {record.posicao} | Jogador: {record.jogador}")
            print(f"  Carro: {record.carro} | Classe: {record.classe} | PI: {record.pi}")
            print(f"  Tempo: {record.tempo}")
        except Exception as e:
            print(f"[Erro CSV] Falha ao gravar no CSV: {e}")
