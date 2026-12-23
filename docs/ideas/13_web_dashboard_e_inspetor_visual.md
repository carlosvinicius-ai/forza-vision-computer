# 13 — APEX TELEMETRY: Dashboard Web, Box / Pit Wall & Análise de Captura

## 1. Objetivo
Entregar uma interface web de produto automotivo (**APEX TELEMETRY**) em **FastAPI + HTML/CSS/ES Modules** seguindo a metodologia em camadas `rtadewald/skills/img-to-html` (wireframe → tokens → tipografia → componentes → interatividade), sem build step Node.js e sem jargão de desenvolvimento/IA na superfície:

1. **Tela Inicial Editorial (`#view-landing`):** inspirada no ritmo editorial do template Kora 3D — apresenta o produto, métricas reais vindas de `/api/dashboard`, traçado isométrico animado em Canvas e acessos diretos para o painel e o **Box / Pit Wall**.
2. **Menu Hambúrguer Deslizante (`#nav-drawer`):** barra superior de `60px` com botão hambúrguer, liberando 100% da largura horizontal para evitar rolagem lateral.
3. **Visão Geral:** KPIs claros, progresso por categoria e pulseira, garagem e sessões recentes com formatação humana (`1h 32m`, `Ao Vivo`, `Leitura Rápida`, `Concluída`).
4. **Box / Pit Wall:** controle segmentado (`Leitura Rápida` / `Alta Precisão`), botões claros de captura, painel recolhível *Ajustes avançados*, visualização ao vivo, barra de detecção e timeline de atividades em português natural.
5. **Circuitos & Modal Nova/Editar Pista:** dropdowns customizados (`CustomSelect`), categoria selecionável com opção `+ Nova categoria...` e upload de traçado via arrastar-e-soltar (`FileDropzone`) com prévia da imagem atual.
6. **Histórico & Análise de Captura:** auto-prévia instantânea ao selecionar qualquer imagem da lista ou soltar um arquivo (no dropzone ou direto no palco do Canvas), overlays de áreas detectadas e etapas de análise recolhíveis (estilo ChainOfThought).

---

## 2. Arquitetura Modular do Front-end
- `docs/design/wireframe.txt` — Camada 1: Wireframe ASCII da Landing, App Shell e 5 telas.
- `src/web/static/assets/tokens.css` — Camada 2: Paleta automotiva escura (`#08090c`, `#101319`, acento Racing Crimson `#e11d48`).
- `src/web/static/assets/background.css` — Camada 2: Fundo grafite sutil e scrollbars escuras ultrafinas.
- `src/web/static/assets/typography.css` — Camada 3: `Space Grotesk` + `Inter` + `JetBrains Mono` (apenas tempos, PI e IDs).
- `src/web/static/assets/components.css` — Camada 3: Landing, Drawer, `CustomSelect`, `FileDropzone`, Segmented Control, Activity Feed, ChainOfThought e tabelas fixas sem scroll horizontal.
- `src/web/static/components.js` — Componentes reutilizáveis (`CustomSelect`, `FileDropzone`) e formatadores humanos de produto.
- `src/web/static/app.js` — Interatividade ES module, Canvas isométrico com auto-pause, navegação e integração com a API FastAPI.

---

## 3. Como Executar
```powershell
.\.venv\Scripts\python.exe run_web.py
```
Acesse `http://127.0.0.1:8000` (OpenAPI em `http://127.0.0.1:8000/docs`).
