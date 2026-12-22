# 11 — VLM Multimodal como Professor (Auto-Rotulagem 12× para PyTorch)

## 1. Objetivo
Utilizar um **Vision-Language Model (VLM)** multimodal (ex.: Gemini Vision via API ou Qwen2-VL local) no papel de *"Professor"* (*Teacher-Student / Knowledge Distillation*) para extrair e rotular automaticamente **todas as 12 linhas** da tabela de classificação de cada screenshot salvo em `dataset/imagens/` e `images/captures/live/`.

---

## 2. Oportunidade nos Dados Atuais
Hoje, cada captura da tela final tem **12 pilotos**, mas o parser extrai apenas **1 linha** (a do jogador `CarlinCarlinhus`).
- Aproveitando as ~50 capturas que já existem, a auto-rotulagem das 12 linhas multiplica instantaneamente o volume de dados rotulados para **~600 registros completos** (posição, piloto, carro, classe, PI, progresso e tempo), além de ~600 exemplos visuais de badges e troféus para treinar modelos leves em PyTorch ([05 — Mini-CNN](05_dl_cnn_badges_e_trofeus.md))!

---

## 3. Pipeline Teacher-Student

```mermaid
flowchart LR
    A["Screenshots em dataset/imagens/"] --> B["VLM Multimodal (Structured JSON Output)"]
    B --> C["Validador Automático (12 posições, formato de tempo, PI numérico)"]
    C -->|"Válido"| D["Tabela dataset_samples / leaderboard_labels (SQLite)"]
    C -->|"Inconsistente"| E["Fila de Revisão Humana"]
    D --> F["Treino de Modelos Pequenos e Rápidos em PyTorch / OpenCV"]
```

---

## 4. Schema de Saída Estruturada do VLM
Para cada screenshot, o VLM retorna um JSON estrito validado por schema:
```json
{
  "track_name": "Investida de Shimanoyama",
  "rows": [
    {"position": 1, "player": "CarlinCarlinhus", "car": "Ford GT 2017", "car_class": "S1", "pi": 757, "progress": "100%", "final_time": "02:16.303"}
  ]
}
```

---

## 5. Onde encaixar na arquitetura
- **Experimento:** `src/experiments/vlm_autolabeler/` (`prompt.py`, `validator.py`, `batch_labeler.py`).
- **Métricas:** taxa de validação estrutural, concordância entre VLM e EasyOCR na linha do jogador alvo, e ganho de acurácia nos modelos PyTorch treinados com o dataset expandido.
