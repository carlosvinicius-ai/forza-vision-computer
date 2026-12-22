# 08 — Pipeline em Grafo com Loop de Autocorreção (LangGraph)

## 1. Objetivo
Evoluir o pipeline linear atual (`Detectar → Recortar → OCR → Parser → Salvar`) para um **Grafo de Estados com Loop Condicional** (ex.: usando LangGraph ou máquina de estados explícita), combinando processamento local rápido (OpenCV + EasyOCR) com recuperação automática e fallback multimodal (VLM) apenas quando houver baixa confiança ou inconsistência.

---

## 2. Arquitetura do Grafo (State Graph + Loop)

```mermaid
flowchart TD
    S["Estado Inicial (frame + anchor)"] --> N1["Nó 1: Crop ROIs + OpenCV Preprocess"]
    N1 --> N2["Nó 2: EasyOCR + Parser + TrackMatcher"]
    N2 --> N3["Nó 3: Validador / Crítico"]
    N3 -->|"Confiança alta e campos consistentes"| N6["Nó 6: Persistir no SQLite"]
    N3 -->|"Erro leve e tentativas < 2"| N4["Nó 4: Loop — Reprocessar com CLAHE / Scale 3x"]
    N4 --> N2
    N3 -->|"Falha persistente (ex.: PI/Classe/Pista)"| N5["Nó 5: Fallback VLM Multimodal (Crop focado)"]
    N5 --> N3
    N3 -->|"Pista inédita mesmo após VLM"| N7["Nó 7: Human-in-the-Loop (Flag Pending / Checkpoint)"]
    N7 --> N6
```

---

## 3. Componentes do Estado (`TelemetryGraphState`)
- `frame_path`, `track_roi`, `table_roi`
- `attempt_count` (limite máximo para evitar loop infinito, ex.: `max_retries = 2`)
- `preprocess_variant` (`baseline_2x` → `clahe_2x` → `sharpen_2x`)
- `extracted_data` (`pista`, `posicao`, `carro`, `classe`, `pi`, `tempo`)
- `validation_errors` (lista de anomalias: tempo inválido, `PI` ausente, `needs_track_review`, divergência classe/cor)
- `used_vlm_fallback` (`bool`) e `trace_log` (rastreabilidade de cada nó percorrido)

---

## 4. Benefícios Reais
- **Custo quase zero:** 90%+ das corridas resolvem no caminho rápido local (OpenCV + EasyOCR).
- **Alta confiabilidade:** o VLM só é acionado quando o nó validador detecta erro real, corrigindo exatamente o campo problemático.
- **Estudo prático de padrões modernos de agentes:** *Conditional Edges*, *Retry Loops com orçamento*, *Fallback Híbrido Local + LLM* e *Human-in-the-Loop (Interrupt/Checkpoint)*.

---

## 5. Onde encaixar na arquitetura
- **Experimento:** `src/experiments/forza_agent_graph/` (`state.py`, `nodes.py`, `graph.py`).
- **Métricas em `run_metrics`:** `local_resolution_rate`, `loop_retry_rate`, `vlm_fallback_rate`, `final_accuracy`.
