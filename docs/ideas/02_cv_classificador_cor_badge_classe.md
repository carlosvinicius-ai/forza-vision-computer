# 02 — Classificador de Classe do Carro pela Cor do Badge (HSV)

## 1. Objetivo
Eliminar erros de OCR na coluna **Classe** (`D`, `C`, `B`, `A`, `S1`, `S2`, `X`) — como confundir `S1` com `A` ou `B` — utilizando **Visão Computacional baseada em cor (HSV)** sobre o retângulo colorido do badge da classe na tela de classificação final.

---

## 2. Motivação Real
No Forza Horizon, cada classe de desempenho possui uma **cor de destaque fixa** atrás da letra (ex.: roxo para `S1`, vermelho para `A`, laranja para `B`, amarelo para `C`, azul claro para `D`). Além disso, as faixas de PI mudaram entre versões do jogo (ex.: `S1 757` observado em `images/captures/live/race_20261221_210355_85.jpg`), tornando a inferência apenas pelo PI menos confiável do que combinar **cor do badge + OCR**.

---

## 3. Abordagem Técnica

```mermaid
flowchart LR
    A["ROI da Tabela (BGR)"] --> B["Recorte da coluna Classe na linha do jogador"]
    B --> C["Conversão BGR -> HSV"]
    C --> D["Histograma de Matiz (Hue) + Saturação"]
    D --> E["Classificação por Distância / KNN de Cor"]
    E --> F["Validação Cruzada com OCR"]
```

1. **Localização da coluna Classe:** usar coordenadas proporcionais relativas à âncora do cabeçalho (onde está escrito `"Classe"`).
2. **Extração da cor dominante:** converter a sub-ROI do badge para HSV, descartar pixels de texto branco/preto (baixa saturação ou brilho extremo) e calcular a mediana do canal `H` (Hue) e `S` (Saturation).
3. **Classificação:** comparar o vetor `(H, S, V)` com centróides calibrados para cada classe (`D`, `C`, `B`, `A`, `S1`, `S2`, `X`).
4. **Fusão com o Parser:** se o OCR falhar ou ler apenas o PI, o classificador de cor fornece a classe com alta confiança; se OCR e cor divergirem, anotar em `raw_metadata_json` para revisão.

---

## 4. Onde encaixar na arquitetura
- **Modelo:** `src/models/classifiers/class_badge_color.py`
- **Experimento / Calibração:** `src/experiments/class_badge_calibration/`
- **Integração futura:** plugável como validador opcional em `ForzaTelemetryPipeline`.

---

## 5. Métricas de Avaliação
- **Acurácia por classe** e **Matriz de Confusão** sobre as imagens de `dataset/imagens/` e `images/captures/live/`.
- **Redução de erros de classe** comparado ao OCR isolado.
