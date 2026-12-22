# 03 — Benchmark Científico de Pré-processamento OpenCV para OCR

## 1. Objetivo
Comparar de forma controlada e reprodutível diferentes pipelines de pré-processamento de imagem em OpenCV antes do EasyOCR, medindo objetivamente qual gera a maior taxa de acerto em pista, posição, carro, classe, PI e tempo final — registrando tudo em `experiment_runs` e `run_metrics`.

---

## 2. Problema Atual
Hoje utilizamos um único pré-processamento fixo em `src/core/preprocessing.py` (`BGR → Gray + Resize 2x Cúbico`). Porém, capturas vindas do Xbox Cloud Gaming sofrem compressão de vídeo variável, causando erros esporádicos de OCR (`CarllnCarllnhus`, `Arashivama`, `PI = N/A`, `02.16.30` cortando o último dígito).

---

## 3. Pipelines Candidatos para Comparação

| Variante | Transformações OpenCV | Hipótese |
| :--- | :--- | :--- |
| `baseline_2x` | Gray + Resize 2x (`INTER_CUBIC`) | Referência atual |
| `clahe_2x` | Gray + CLAHE (`clipLimit=2.0`) + Resize 2x | Melhora contraste sob compressão de vídeo |
| `sharpen_2x` | Gray + Resize 2x + Unsharp Mask (nitidez) | Define melhor bordas de números pequenos (PI e tempo) |
| `adaptive_thresh` | Gray + Resize 2x + Binarização Adaptativa / Otsu | Remove fundo translúcido da tabela |
| `scale_3x` | Gray + Resize 3x (`INTER_CUBIC`) | Testa trade-off precisão vs. latência |

---

## 4. Fluxo do Experimento

```mermaid
flowchart TD
    A["Amostras validadas (dataset_samples + cv_lab.sqlite)"] --> B["Loop sobre variantes de pré-processamento"]
    B --> C["OpenCV Preprocessor Variante i"]
    C --> D["EasyOCR + ForzaTelemetryParser + TrackMatcher"]
    D --> E["Comparar campo a campo vs. Ground Truth"]
    E --> F["Gravar experiment_runs + run_metrics no cv_lab_simulation.sqlite"]
    F --> G["Relatório comparativo (Acurácia x Latência)"]
```

---

## 5. Onde encaixar na arquitetura
- **Pré-processadores:** extensões em `src/core/preprocessing.py` seguindo o protocolo `ImagePreprocessor`.
- **Experimento:** `src/experiments/ocr_preprocessing_benchmark/`
- **Banco alvo:** `artifacts/db/cv_lab_simulation.sqlite` (isolado da base real).

---

## 6. Métricas Registradas em `run_metrics`
- `track_exact_accuracy` e `track_matched_accuracy` (com `TrackMatcher`)
- `car_accuracy`, `class_accuracy`, `pi_accuracy`, `time_accuracy`
- `avg_latency_ms` por frame
