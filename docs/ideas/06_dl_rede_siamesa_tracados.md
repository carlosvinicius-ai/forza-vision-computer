# 06 — Rede Siamesa / Metric Learning para Reconhecimento de Traçados (PyTorch)

## 1. Objetivo
Construir um modelo de **embeddings visuais** em PyTorch (usando *Transfer Learning* com backbone leve ou **Rede Siamesa / Triplet Loss**) capaz de reconhecer qualquer pista do catálogo a partir da imagem do traçado — inclusive em cenários de **Few-Shot Learning** (1 única imagem limpa de referência por pista).

---

## 2. Por que Few-Shot / Metric Learning?
No catálogo atual (`images/tracks/`), temos **1 imagem limpa por pista** (31 traçados cadastrados e crescendo). Um classificador softmax tradicional sofre com apenas 1 exemplo por classe, mas **Metric Learning** resolve exatamente esse cenário:
- Gera pares positivos (mesma pista com data augmentation: rotação, crop parcial, ruído, espessura de traço) e pares negativos (pistas diferentes).
- Treina um codificador (`ResNet18` / `MobileNetV3-Small` congelado + cabeça de projeção) com `ContrastiveLoss` ou `TripletMarginLoss` para aproximar embeddings da mesma pista e afastar pistas distintas.
- Na inferência, basta calcular a **similaridade de cosseno** contra o banco de embeddings das pistas conhecidas!

---

## 3. Fluxo do Experimento

```mermaid
flowchart LR
    A["images/tracks/*.png (31+ pistas)"] --> B["Gerador de Pares / Triplets com Augmentation"]
    B --> C["Backbone PyTorch (MobileNetV3 / ResNet18)"]
    C --> D["Embedding Vetorial (128-d normalizado)"]
    D --> E["TripletMarginLoss / Cosine Similarity"]
    E --> F["Busca Nearest-Neighbor (Top-1 / Top-3)"]
```

---

## 4. Onde encaixar na arquitetura
- **Modelo:** `src/models/embeddings/track_siamese_net.py`
- **Experimento:** `src/experiments/track_metric_learning/`
- **Comparação direta:** comparar acurácia e tempo de inferência contra os Momentos de Hu do OpenCV ([01 — Reconhecimento OpenCV](01_cv_reconhecimento_tracados_opencv.md)) usando `experiment_runs` e `run_metrics`.

---

## 5. Evolução Futura
Com o encoder de traçados treinado, abre-se caminho para detectar a pista **em tempo real pelo minimapa durante a corrida**, antes mesmo da tela final aparecer.
