# 09 — Agente Analista em Loop (ReAct + Tool Calling + Text-to-SQL)

## 1. Objetivo
Construir um **Agente Analista conversacional** em padrão **ReAct (Reason + Act)** conectado em modo somente-leitura ao banco `artifacts/db/cv_lab.sqlite`, capaz de responder perguntas em linguagem natural sobre corridas, pistas, garagem e evolução dos experimentos de Visão Computacional.

---

## 2. Exemplos de Perguntas que o Agente Resolve
- *"Em qual categoria de corrida tenho a menor taxa de vitórias?"*
- *"Quais pistas da Pulseira Azul já desbloqueei mas ainda não venci?"*
- *"Compare meus tempos nas pistas onde corri mais de uma vez."*
- *"Qual execução de simulação (`experiment_runs`) teve o melhor `avg_match_score`?"*

---

## 3. Arquitetura do Loop ReAct

```mermaid
flowchart LR
    U["Pergunta do Usuário"] --> LLM["LLM (Raciocínio + Escolha de Tool)"]
    LLM -->|"Tool Call"| T["Tools Controladas (SQL Read-Only / Schema / Track Info)"]
    T -->|"Observação (linhas ou erro SQL)"| LLM
    LLM -->|"Erro de SQL -> Autocorreção no Loop"| T
    LLM -->|"Resposta Consolidada"| R["Diagnóstico + Tabela/Resumo"]
```

### Ferramentas (Tools) com Segurança
1. `get_database_schema()`: devolve a estrutura das tabelas (`tracks`, `telemetry_records`, `experiment_runs`, `run_metrics`) para o LLM nunca inventar colunas.
2. `run_readonly_sql(query)`: executa apenas `SELECT` em conexão SQLite aberta em modo `uri=True` com `?mode=ro` (proteção real contra `UPDATE`/`DELETE`/`DROP`).
3. `get_track_summary(slug)`: retorna metadados da pista + histórico de tempos nela.
4. `compare_experiment_runs(limit)`: compara métricas entre execuções do laboratório.

---

## 4. Onde encaixar na arquitetura
- **Experimento:** `src/experiments/analyst_agent/` (`tools.py`, `agent_loop.py`, `cli.py`).
- **Logs de execução:** registrar número de iterações do loop, queries executadas e taxa de erro/autocorreção em `experiment_runs` / `run_metrics`.

---

## 5. Conceitos de IA Generativa Praticados
- *Tool Calling / Function Calling* estruturado;
- *ReAct Loop* com limite de passos (`max_steps`) e autocorreção de SQL;
- *Guardrails* de segurança em acesso a banco de dados (somente leitura + validação de query).
