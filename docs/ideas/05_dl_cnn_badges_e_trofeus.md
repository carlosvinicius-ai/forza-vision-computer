# 05 — Mini-CNN para Classificação de Badges e Troféus (PyTorch)

## 1. Objetivo
Treinar uma rede neural convolucional leve (CNN) em **PyTorch** do zero para classificar dois elementos visuais recorrentes da tela final de corrida:
1. **Ícone de Posição:** Troféu Ouro (1º), Prata (2º), Bronze (3º) ou Bandeira Quadriculada (4º–12º).
2. **Badge de Classe do Carro:** `D`, `C`, `B`, `A`, `S1`, `S2`, `X`.

---

## 2. Por que já temos dados suficientes?
Cada screenshot completo em `dataset/imagens/` e `images/captures/live/` contém **12 linhas de pilotos**.
- Com ~45 screenshots já salvos, é possível recortar automaticamente **~500+ badges de classe** e **~500+ ícones de troféu/bandeira** usando a geometria proporcional da tabela!
- Por serem imagens pequenas (ex.: `32×32` ou `48×24 px`), uma mini-CNN em PyTorch (3 blocos `Conv2d + BatchNorm + ReLU + MaxPool`) treina em **poucos minutos mesmo em CPU** (`torch 2.16.0+cpu`).

---

## 3. Arquitetura do Experimento

```mermaid
flowchart LR
    A["dataset/imagens/*.png"] --> B["Recortador de 12 linhas (Badge + Ícone)"]
    B --> C["Rotulagem Semi-Automática (Cor HSV + Posição 1..12)"]
    C --> D["ForzaDataset + DataLoader (PyTorch)"]
    D --> E["MiniCNN (Conv -> BN -> ReLU -> Pool -> Linear)"]
    E --> F["Checkpoint (.pt) em artifacts/checkpoints/"]
    E --> G["Métricas por época em run_metrics (SQLite)"]
```

- **Treinamento:** `CrossEntropyLoss` + `Adam`, early stopping simples, seed fixa via `src/core/reproducibility.py`.
- **Rastreabilidade:** registrar `train_loss`, `val_loss` e `val_accuracy` por época (`step = epoch`) na tabela `run_metrics` vinculada a `experiment_runs`.
- **Artefatos:** salvar melhor peso (`best_model.pt`) em `artifacts/checkpoints/<experiment_run_id>/`.

---

## 4. Onde encaixar na arquitetura
- **Modelo:** `src/models/classifiers/badge_cnn.py` (`nn.Module` puro, sem dependência de persistência).
- **Experimento:** `src/experiments/badge_cnn_classifier/` (extrator de crops, loop de treino/validação e inferência).

---

## 5. Valor Didático e Prático
- Excelente projeto prático para estudar treino completo em PyTorch (overfitting, data augmentation, matriz de confusão, salvamento/carregamento de checkpoints).
- Na prática, oferece uma alternativa neural ao classificador HSV ([02](02_cv_classificador_cor_badge_classe.md)) para comparar Visão Clássica vs. Deep Learning no mesmo problema!
