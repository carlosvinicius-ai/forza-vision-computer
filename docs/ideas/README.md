# Catálogo de Ideias e Experimentos — CV & IA Lab

Índice dos documentos de especificação para os próximos experimentos do laboratório, organizados por frente técnica. Todos foram desenhados para se conectar diretamente à arquitetura atual (`src/core/`, `src/models/`, `src/persistence/`, `src/experiments/`) e ao banco SQLite (`artifacts/db/cv_lab.sqlite`).

---

## Frente 1 — Visão Computacional Clássica (OpenCV)
1. [01 — Reconhecimento e Análise Geométrica de Traçados (OpenCV)](01_cv_reconhecimento_tracados_opencv.md)
2. [02 — Classificador de Classe do Carro pela Cor do Badge (HSV)](02_cv_classificador_cor_badge_classe.md)
3. [03 — Benchmark Científico de Pré-processamento OpenCV para OCR](03_cv_benchmark_preprocessamento_ocr.md)

## Frente 2 — Deep Learning (PyTorch)
4. [04 — Dataset e DataLoader PyTorch Integrado ao SQLite](04_dl_pytorch_dataset_sqlite.md)
5. [05 — Mini-CNN para Classificação de Badges e Troféus](05_dl_cnn_badges_e_trofeus.md)
6. [06 — Rede Siamesa / Metric Learning para Reconhecimento de Traçados](06_dl_rede_siamesa_tracados.md)

## Frente 3 — Dados e Telemetria (SQLite)
7. [07 — Análise de Telemetria, Ritmo e Progresso do Festival](07_dados_analise_telemetria_e_progresso.md) *(analytics implementado no painel web)*

## Frente 4 — IA Generativa e Agentes (Loops, Graphs, VLMs)
8. [08 — Pipeline em Grafo com Loop de Autocorreção (LangGraph)](08_genai_grafo_autocorrecao_langgraph.md) *(implementado v1 local)*
9. [09 — Agente Analista em Loop (ReAct + Tool Calling + Text-to-SQL)](09_genai_agente_analista_react_sql.md)
10. [10 — Loop Autônomo de Otimização de Experimentos em CV](10_genai_loop_otimizacao_experimentos.md)
11. [11 — VLM Multimodal como Professor (Auto-Rotulagem 12× para PyTorch)](11_genai_vlm_teacher_autorotulagem.md)
12. [12 — Grafo de Conhecimento (Knowledge Graph) e Recomendação de Carros](12_genai_knowledge_graph_recomendacao.md)

## Frente 5 — Visualização e Interface do Laboratório (Web)
13. [13 — APEX TELEMETRY: Dashboard Web, Box / Pit Wall & Análise de Captura (FastAPI)](13_web_dashboard_e_inspetor_visual.md) *(implementado)*
