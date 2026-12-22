# Computer Vision Lab — Forza Horizon Telemetry & Experimentation

Laboratório modular de **Visão Computacional** em Python utilizando **OpenCV**, **PyTorch** e **SQLite** (`sqlite3`), estruturado para estudar, testar e comparar técnicas de processamento de imagens, OCR e modelos de Machine Learning / Deep Learning com rastreabilidade de execuções.

O primeiro experimento ativo do laboratório (`forza_telemetry`) monitora telas de classificação final do **Forza Horizon 5** (Xbox Cloud Gaming), realiza detecção estrutural por Template Matching em OpenCV, extrai telemetria via OCR (EasyOCR/PyTorch ou Google Vision API) e persiste resultados e metadados de dataset em SQLite.

---

## Estrutura do Projeto

```text
├── configs/
│   └── forza_telemetry.json          # Configurações centralizadas (live e simulation)
├── images/
│   ├── final_race/                   # Templates e amostras de validação offline
│   └── captures/
│       ├── live/                     # Capturas reais de corrida (gitignored)
│       └── simulation/               # Capturas de simulações (gitignored)
├── dataset/                          # Imagens e ROIs do dataset real (gitignored)
├── artifacts/                        # Saídas geradas em tempo de execução (gitignored)
│   ├── db/
│   │   ├── cv_lab.sqlite             # Banco SQLite principal (execuções reais + dataset)
│   │   └── cv_lab_simulation.sqlite  # Banco SQLite isolado para simulações/testes
│   ├── debug/                        # Imagens temporárias de calibração
│   └── legacy_csv/                   # Backup preservado dos CSVs antigos migrados
├── docs/                             # Documentação de domínio (ex.: features.md)
├── src/
│   ├── core/                         # Componentes reutilizáveis (config, capture, preprocessing, storage, reproducibility)
│   ├── persistence/                  # Acesso centralizado ao SQLite, schema versionado e migrações
│   ├── models/                       # Detectores, provedores OCR e futuros modelos PyTorch/ML
│   └── experiments/                  # Experimentos autocontidos (ex.: forza_telemetry)
├── tests/                            # Suíte automatizada de testes e simulação offline (test_simulation.py)
├── main.py                           # Entrypoint de monitoramento ao vivo
└── requirements.txt                  # Dependências Python para a .venv
```

---

## Ambiente Virtual (`.venv`) e Instalação

O projeto utiliza um ambiente virtual Python local (`.venv`):

```powershell
# Criar a venv (caso ainda não exista)
python -m venv .venv

# Instalar dependências
.\.venv\Scripts\pip.exe install -r requirements.txt
```

---

## Como Executar

### 1. Monitoramento em Tempo Real (Base Real)
Registra corridas em `artifacts/db/cv_lab.sqlite` e capturas em `images/captures/live/`:
```powershell
.\.venv\Scripts\python.exe main.py
```

### 2. Simulação Offline em Lote (Base Isolada)
Processa as imagens em `images/final_race/` e grava exclusivamente em `artifacts/db/cv_lab_simulation.sqlite` (sem misturar com os dados reais):
```powershell
.\.venv\Scripts\python.exe tests/test_simulation.py
```

### 3. Executar Testes Automatizados
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Persistência SQLite e Reprodutibilidade

Todas as consultas SQL estão centralizadas em `src/persistence/` com `PRAGMA foreign_keys = ON`, modo `WAL`, transações explícitas e controle de versão em `schema_migrations`:

- **`experiment_runs`**: registra cada execução (`experiment_name`, `mode`, `model_name`, snapshot JSON de configuração, `device`, `seed`, `git_commit`, status e duração).
- **`telemetry_records`**: telemetria estruturada das corridas vinculada a `run_id`, com caminhos relativos portáveis para os screenshots.
- **`dataset_samples`**: índice relacional das amostras rotuladas (imagem completa, ROIs, rótulos JSON e coluna `split` para uso futuro em `torch.utils.data.Dataset`).
- **`run_metrics`**: métricas escalares por execução (ex.: `images_total`, `valid_records_saved`, `avg_match_score`, `loss`, `accuracy`).

---

## Como Adicionar Novos Experimentos ou Modelos (OpenCV / PyTorch)

1. **Novo modelo** (ex.: classificador PyTorch `nn.Module` ou detector alternativo): crie em `src/models/<categoria>/`, mantendo-o independente de persistência.
2. **Novo experimento**: crie uma pasta em `src/experiments/<nome_experimento>/` com sua configuração em `configs/<nome_experimento>.json`, reutilizando `src/core/` (pré-processamento, storage, reprodutibilidade) e `src/persistence/` (`ExperimentRunRepository`, `DatasetRepository`).
