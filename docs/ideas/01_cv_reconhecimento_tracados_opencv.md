# 01 — Reconhecimento e Análise Geométrica de Traçados (OpenCV)

## 1. Objetivo
Utilizar os traçados já recortados em `images/tracks/` (atualmente 31 circuitos/eventos com imagem) para:
1. **Identificar uma pista apenas pela forma do desenho** (sem depender de OCR de texto).
2. **Extrair características geométricas automáticas** de cada pista: tipo de percurso (circuito fechado vs. sprint ponto-a-ponto), sinuosidade, quantidade aproximada de curvas e razão de aspecto.

---

## 2. Dados já disponíveis no projeto
- **Imagens:** `images/tracks/*.png` (traçados coloridos sobre grade cinza clara: azul = Estrada, laranja = Terra, verde = Cross Country, ciano/roxo = Touge/Rua, vermelho = Arrancada).
- **Metadados:** tabela `tracks` em `artifacts/db/cv_lab.sqlite` (`slug`, `name`, `race_type`, `distance_km`, `layout_image_path`).

---

## 3. Abordagem Técnica (OpenCV Clássico)

```mermaid
flowchart LR
    A["images/tracks/*.png"] --> B["Máscara HSV (Isolar traçado colorido)"]
    B --> C["Morfologia (Close / Skeleton)"]
    C --> D["cv2.findContours"]
    D --> E["Momentos de Hu + cv2.matchShapes"]
    D --> F["Features Geométricas (Curvas, Sinuosidade, Fechado/Aberto)"]
    E --> G["Ranking Top-K de Pistas"]
    F --> H["Tabela tracks / run_metrics"]
```

1. **Segmentação por cor (HSV):** filtrar pixels com alta saturação (`S >= 95`) removendo a grade cinza de fundo e a seta branca de início.
2. **Extração de contorno principal:** aplicar fechamento morfológico (`cv2.morphologyEx`) e `cv2.findContours` selecionando o contorno de maior perímetro.
3. **Descritores de forma:**
   - **Momentos de Hu** (`cv2.HuMoments`) + comparação via `cv2.matchShapes(c1, c2, cv2.CONTOURS_MATCH_I1, 0)`.
   - **Aproximação poligonal** (`cv2.approxPolyDP`) para contar vértices/curvas acentuadas.
   - **Sinuosidade:** razão entre perímetro do contorno e distância do eixo principal (ou área da bounding box).
   - **Circuito vs. Sprint:** verificar presença de área interna fechada (hierarquia de contornos `RETR_CCOMP` / buraco interno).

---

## 4. Onde encaixar na arquitetura
- **Modelo/Extrator:** `src/models/features/track_shape_extractor.py`
- **Experimento:** `src/experiments/track_shape_matching/`
- **Registro no SQLite:** salvar métricas de acurácia Top-1 / Top-3 (testando com rotações, escalas e ruído simulado) em `experiment_runs` e `run_metrics`.

---

## 5. Métricas de Avaliação
- **Top-1 / Top-3 Accuracy** sob perturbações (escala `0.5x–1.5x`, ruído gaussiano, compressão JPEG).
- **Tempo médio de inferência por imagem (ms)** em CPU.

---

## 6. Próximos Passos
1. Criar protótipo de segmentação HSV e inspecionar máscaras geradas em `artifacts/debug/`.
2. Gerar tabela de descritores de Hu para os 31 traçados atuais e rodar benchmark sintético com transformações afins.
3. Comparar resultados com a futura abordagem em PyTorch ([06 — Rede Siamesa](06_dl_rede_siamesa_tracados.md)).
