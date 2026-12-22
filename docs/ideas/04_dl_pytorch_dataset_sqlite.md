# 04 — Dataset e DataLoader PyTorch Integrado ao SQLite

## 1. Objetivo
Criar um componente reutilizável de `torch.utils.data.Dataset` e `DataLoader` que consome diretamente as tabelas `dataset_samples` e `tracks` do SQLite (`artifacts/db/cv_lab.sqlite`), servindo de fundação limpa para qualquer experimento futuro de Deep Learning no laboratório.

---

## 2. Por que isso é importante para o laboratório?
Hoje `dataset_samples` já possui a coluna `split` (`unassigned`, `train`, `val`, `test`) e caminhos relativos portáveis para imagens e ROIs. Conectar o PyTorch diretamente ao SQLite evita duplicar arquivos em pastas separadas por split e garante reprodutibilidade total entre dados e experimentos.

---

## 3. Desenho Técnico

```mermaid
flowchart LR
    A["SQLite (dataset_samples / tracks)"] --> B["Gerador de Split Estratificado (seed fixa)"]
    B --> C["ForzaSQLiteDataset (torch.utils.data.Dataset)"]
    C --> D["OpenCV imread + BGR->RGB"]
    D --> E["Data Augmentation (Cloud Gaming Noise / Blur / JPEG)"]
    E --> F["torch.utils.data.DataLoader (batches)"]
```

- **Leitura padronizada:** OpenCV lê em `BGR` → conversão explícita para `RGB` → normalização para `torch.float32` em `[0, 1]` no formato `CHW` (`(3, H, W)`).
- **Split reprodutível:** utilitário que preenche `dataset_samples.split` (`train`/`val`/`test`) usando `seed` fixa registrada em `experiment_runs`.
- **Data Augmentation realista para Xbox Cloud Gaming:**
  - Compressão JPEG aleatória (qualidade `50–90`);
  - Leve desfoque gaussiano / variação de brilho e contraste;
  - Pequenas translações/escalas (para modelos de classificação de badges ou traçados).

---

## 4. Onde encaixar na arquitetura
- **Módulo reutilizável:** `src/core/datasets.py` (contendo `TrackLayoutDataset` e `TelemetryROIDataset`).
- **Testes:** `tests/test_datasets.py` verificando shapes dos tensores, tipos `float32`, splits sem vazamento (*data leakage*) e reprodutibilidade com `set_global_seed`.

---

## 5. Benefício Direto
Habilita imediatamente os experimentos [05 — Mini-CNN de Badges e Troféus](05_dl_cnn_badges_e_trofeus.md) e [06 — Rede Siamesa de Traçados](06_dl_rede_siamesa_tracados.md) sem reescrever código de carregamento de imagens.
