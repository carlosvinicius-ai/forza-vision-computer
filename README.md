# Computer Vision Lab — Forza Horizon Telemetry & Experimentation

Laboratório modular de **Visão Computacional** em Python utilizando **OpenCV**, **PyTorch**, **RapidOCR / EasyOCR**, **FastAPI** e **SQLite** (`sqlite3`), estruturado para estudar, testar e comparar técnicas de processamento de imagens, OCR, Deep Learning e fluxos em grafo de IA com rastreabilidade completa de execuções.

---

## Estrutura do Projeto

```text
├── configs/
│   ├── forza_telemetry.json          # Configurações centralizadas (live, simulation, rapidocr, grafo)
│   └── tracks_catalog.json           # Catálogo versionado de pistas e aliases OCR
├── images/
│   ├── final_race/                   # Templates e amostras de validação offline
│   ├── tracks/                       # Traçados recortados de cada circuito
│   └── captures/
│       ├── live/                     # Capturas reais de corrida (gitignored)
│       └── simulation/               # Capturas de simulações (gitignored)
├── dataset/                          # Imagens e ROIs do dataset real (gitignored)
├── artifacts/                        # Saídas geradas em tempo de execução (gitignored)
│   ├── db/
│   │   ├── cv_lab.sqlite             # Banco SQLite principal (execuções reais + pistas + dataset)
│   │   └── cv_lab_simulation.sqlite  # Banco SQLite isolado para simulações/testes
│   ├── debug/                        # Imagens temporárias de calibração
│   └── legacy_csv/                   # Backup preservado dos CSVs antigos migrados
├── docs/
│   ├── features.md                   # Especificação visual da tela final
│   └── ideas/                        # Catálogo com 13 propostas de experimentos (CV, DL, Dados, GenAI, Web)
├── src/
│   ├── core/                         # Componentes reutilizáveis (config, capture c/ DPI fix, preprocessing, storage, reproducibility)
│   ├── persistence/                  # SQLite centralizado, schema v2, repositórios e analytics
│   ├── models/                       # Detectores (template + linha destacada) e OCR (RapidOCR, EasyOCR, Google Vision)
│   ├── experiments/
│   │   ├── forza_telemetry/          # Pipeline, parser, TrackMatcher, runners e CLI de pistas
│   │   ├── forza_agent_graph/        # Grafo de estados com loop de autocorreção (Ideia 08)
│   │   └── track_catalog_extractor/  # Extrator semi-automático de cards e traçados do menu
│   └── web/                          # Backend FastAPI + Front-end APEX TELEMETRY (Landing, Box / Pit Wall, Circuitos, Histórico, Análise de Captura)
├── tests/                            # Suíte automatizada de testes (unittest) e simulação offline
├── main.py                           # Entrypoint de monitoramento ao vivo
├── run_web.py                        # Entrypoint do Dashboard Web & Inspetor Visual
└── requirements.txt                  # Dependências Python para a .venv
```

---

## Ambiente Virtual (`.venv`) e Instalação

```powershell
# Criar a venv (caso ainda não exista)
python -m venv .venv

# Instalar dependências
.\.venv\Scripts\pip.exe install -r requirements.txt
```

---

## Como Executar

### 1. APEX TELEMETRY — Dashboard Web, Box / Pit Wall, Garagem & Análise de Captura (FastAPI)
Sobe a aplicação **APEX TELEMETRY** com **Tela Inicial editorial**, **Menu Hambúrguer deslizante** e **6 seções** (Visão Geral, **Box / Pit Wall** com detector multi-estágio + pontuação de acerto/erro e hard negative mining, Circuitos, **Garagem** com fotos/estatísticas/rank/unificação de duplicatas, Histórico com edição completa e velocidade real por voltas em circuitos, e Análise de Captura):
```powershell
.\.venv\Scripts\python.exe run_web.py
```
- Interface: `http://127.0.0.1:8000`
- Documentação OpenAPI: `http://127.0.0.1:8000/docs`
- Design System modular (`img-to-html` + estética automotiva escura): `docs/design/wireframe.txt`, `src/web/static/components.js` e `src/web/static/assets/`.

### 2. Monitoramento em Tempo Real (Base Real)
Usa por padrão **DPI Awareness** (captura 1080p sem cortar a 12ª posição), **RapidOCR** e o **Grafo de Autocorreção (Ideia 08)**:
```powershell
.\.venv\Scripts\python.exe main.py
```

### 3. Simulação Offline em Lote (Base Isolada)
```powershell
.\.venv\Scripts\python.exe tests/test_simulation.py
```

### 4. CLI do Catálogo de Pistas
```powershell
.\.venv\Scripts\python.exe -m src.experiments.forza_telemetry.tracks_cli list
.\.venv\Scripts\python.exe -m src.experiments.forza_telemetry.tracks_cli pending
.\.venv\Scripts\python.exe -m src.experiments.forza_telemetry.tracks_cli link --record-id <ID> --slug <SLUG>
.\.venv\Scripts\python.exe -m src.experiments.forza_telemetry.tracks_cli sync
```

### 5. Testes Automatizados
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Destaques da Arquitetura Atual

- **Grafo de Autocorreção (`src/experiments/forza_agent_graph/`):** localiza a linha destacada do jogador com OpenCV (`PlayerRowDetector`, 12/12 acertos nas amostras de `images/final_race/`), roda **RapidOCR** apenas nessa faixa (~5× mais rápido em CPU do que EasyOCR na tabela inteira), valida campos/pista e só aciona o loop de fallback (`CLAHE` + tabela completa 12 linhas) se algum campo essencial faltar.
- **Schema SQLite `v2` (`src/persistence/`):** tabelas `schema_migrations`, `experiment_runs`, `telemetry_records`, `dataset_samples`, `run_metrics`, `tracks` e `track_aliases`, além da camada de agregações somente-leitura em `src/persistence/analytics.py`.
- **Correção de captura DPI no Windows (`src/core/capture.py`):** ativa *Per-Monitor DPI Awareness* antes de capturar a janela, evitando o corte da 12ª posição em escalas 125%/150%.
- **Base real consolidada (`artifacts/db/cv_lab.sqlite`):** 30 corridas válidas (20 vitórias / 66,7%, 22 pódios, 0 pendências), 52 circuitos/eventos em 6 categorias (31 com imagem de traçado) e 19 carros distintos.
