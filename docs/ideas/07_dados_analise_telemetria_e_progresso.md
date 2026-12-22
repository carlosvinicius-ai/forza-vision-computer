# 07 — Análise de Telemetria, Ritmo e Progresso do Festival (SQLite)

## 1. Objetivo
Explorar os dados relacionais já consolidados em `artifacts/db/cv_lab.sqlite` (`telemetry_records` + `tracks`) para gerar relatórios automatizados de desempenho de pilotagem, estatísticas por carro/classe e progresso de desbloqueio/vitórias do Festival.

---

## 2. Dados e Cruzamentos Disponíveis Hoje
- **22 corridas válidas** 100% vinculadas a `tracks.id`.
- **49 pistas** com `race_type`, `wristband` (pulseira/região), `distance_km`, `is_unlocked`, `completed` e `won`.
- **16 carros distintos** com `car_class` e `pi`.

---

## 3. Análises e Indicadores Propostos
1. **Ritmo e Velocidade Média Estimada:**
   - Conversão de `final_time` (`MM.SS.ms` / `MM:SS.ms`) para segundos.
   - Em corridas ponto-a-ponto (sprints), cálculo direto de velocidade média (`distance_km / horas`).
   - Evolução de tempo pessoal (*Personal Best*) quando a mesma pista é corrida mais de uma vez.
2. **Desempenho por Categoria e Garagem:**
   - Taxa de vitórias (`position_int = 1`), pódios (`<= 3`) e posição média por `race_type` (*Estrada*, *Terra*, *Cross Country*, *Touge e Rua*).
   - Ranking de carros mais utilizados e mais vitoriosos por classe (`D`, `C`, `B`, `A`, `S1`, `S2`).
3. **Painel de Progresso do Festival:**
   - Percentual de conclusão e vitórias agrupado por `race_type` e por `wristband`/região.
   - Lista de prioridades: pistas já desbloqueadas que ainda faltam vencer (`completed = 1 AND won = 0`) e pistas ainda sem imagem de traçado (`layout_image_path IS NULL`).

---

## 4. Onde encaixar na arquitetura
- **Módulo de consultas analíticas:** `src/experiments/telemetry_analytics/queries.py` (consultas SQL somente-leitura parametrizadas).
- **Relatório CLI / Exportação Markdown:** `src/experiments/telemetry_analytics/report.py` gerando resumo no terminal ou relatório em `artifacts/reports/`.

---

## 5. Conexão com IA Generativa
Essas mesmas funções analíticas servem diretamente como **ferramentas (Tools)** para o [09 — Agente Analista ReAct + Text-to-SQL](09_genai_agente_analista_react_sql.md).
