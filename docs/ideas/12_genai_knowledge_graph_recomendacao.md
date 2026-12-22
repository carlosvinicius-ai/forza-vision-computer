# 12 — Grafo de Conhecimento (Knowledge Graph) e Recomendação de Carros

## 1. Objetivo
Modelar os dados do laboratório como um **Grafo de Conhecimento (Knowledge Graph)** conectando Carros, Classes/PI, Pistas, Categorias de Terreno, Regiões/Pulseiras e Características Geométricas dos Traçados — permitindo consultas relacionais ricas e recomendações de qual carro usar em cada pista (incluindo *GraphRAG* combinado com um LLM).

---

## 2. Modelagem do Grafo

```mermaid
graph LR
    Car["Carro (ex.: Ford GT 2017)"] -->|"PERTENCE_A"| Cls["Classe / PI (S1 · 757)"]
    Car -->|"CORREU_EM (pos=1, tempo=02:16)"| Track["Pista (Investida de Shimanoyama)"]
    Track -->|"CATEGORIA"| Cat["Touge e Corrida de Rua"]
    Track -->|"REGIAO_PULSEIRA"| Reg["Região de Shimanoyama"]
    Track -->|"PERFIL_TRACADO"| Shape["Sprint · 8.4 km · Alta Sinuosidade"]
```

### Entidades (Nós) e Relações (Arestas)
- **Nós:** `Car`, `ClassTier`, `Track`, `RaceCategory`, `WristbandOrRegion`, `TrackProfile` (extraído do experimento [01](01_cv_reconhecimento_tracados_opencv.md)).
- **Arestas com pesos/atributos:**
  - `(Car)-[:RACED_ON {position, final_time, avg_speed_kmh, date}]->(Track)`
  - `(Track)-[:HAS_CATEGORY]->(RaceCategory)`
  - `(Track)-[:HAS_PROFILE {sinuosity, is_circuit, distance_km}]->(TrackProfile)`

---

## 3. O que o Grafo Habilita
1. **Recomendação baseada em vizinhança (sem precisar de banco externo):** usando `networkx` (já instalado na `.venv` como dependência do PyTorch!) construído diretamente a partir do `artifacts/db/cv_lab.sqlite`, encontrar pistas semelhantes pelo perfil de traçado/categoria e sugerir carros que performaram bem em pistas parecidas.
2. **GraphRAG com LLM:** injetar o subgrafo relevante (ex.: vizinhança de 2 saltos da pista alvo) no prompt de um agente para justificar a recomendação em linguagem natural.

---

## 4. Onde encaixar na arquitetura
- **Experimento:** `src/experiments/knowledge_graph/` (`builder.py` usando `networkx` + SQLite, `recommender.py`).
- **Zero dependências novas obrigatórias:** `networkx` já está presente na `.venv`.
