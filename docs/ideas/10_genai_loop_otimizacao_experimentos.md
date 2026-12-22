# 10 — Loop Autônomo de Otimização de Experimentos em CV (Agentic Optimization)

## 1. Objetivo
Criar um **loop fechado de pesquisa autônoma** onde um agente analisa os erros das execuções anteriores em `artifacts/db/cv_lab_simulation.sqlite`, propõe ajustes de parâmetros do pipeline de visão (pré-processamento, limiares, regras de parser), executa a simulação, avalia `run_metrics` e decide se mantém ou descarta a hipótese.

---

## 2. Por que este projeto é ideal para esse experimento?
Já temos toda a infraestrutura necessária pronta:
- **Banco de simulação isolado:** `artifacts/db/cv_lab_simulation.sqlite` (nunca altera dados reais).
- **Registro estruturado de runs e métricas:** `experiment_runs` (`config_json`, `duration_seconds`) + `run_metrics`.
- **Dataset fixo de validação:** `images/final_race/` e `dataset_samples` com rótulos conhecidos.

---

## 3. Fluxo do Loop Autônomo

```mermaid
flowchart TD
    A["Ler melhor run_id atual em cv_lab_simulation.sqlite"] --> B["Inspecionar registros com erro / needs_track_review"]
    B --> C["Agente propõe 1 hipótese de parâmetro (JSON)"]
    C --> D["Executar simulação offline (novo run_id)"]
    D --> E["Calcular métricas (acurácia de campos + latência)"]
    E --> F{"Melhorou métrica alvo?"}
    F -->|"Sim"| G["Promover nova config como baseline candidata"]
    F -->|"Não"| H["Registrar motivo do descarte em experiment_runs.notes"]
    G --> I{"Atingiu max_iterations?"}
    H --> I
    I -->|"Não"| B
    I -->|"Sim"| J["Relatório final de experimentos comparados"]
```

---

## 4. Espaço de Busca Controlado (Seguro)
O agente **não** edita código livremente; ele altera apenas um espaço de configuração validado:
- `detection_threshold` (`0.45`–`0.75`)
- `scale_factor` do pré-processamento (`1.5`, `2.0`, `2.5`, `3.0`)
- `preprocess_mode` (`gray`, `clahe`, `sharpen`, `otsu`)
- `track_match_threshold` (`0.70`–`0.88`)

---

## 5. Onde encaixar na arquitetura
- **Experimento:** `src/experiments/autonomous_cv_optimizer/` (`evaluator.py`, `optimizer_loop.py`).
- **Valor de estudo:** demonstra na prática *Agentic AutoML / Self-Improving Experiment Loops* com rastreabilidade completa em SQLite.
