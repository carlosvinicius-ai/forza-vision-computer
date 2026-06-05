# Forza Horizon Telemetry Capture System

Este projeto é um sistema automatizado de monitoramento e extração de telemetria final para o **Forza Horizon 5** (focado no Xbox Cloud Gaming). Ele utiliza técnicas de processamento de imagens e Visão Computacional leve com OpenCV para detectar o encerramento de corridas e extrair dados detalhados das tabelas de classificação através de OCR (Optical Character Recognition) com EasyOCR ou Google Vision API.

Projetado sob os conceitos de **Clean Architecture** (Arquitetura Limpa), o sistema desacopla totalmente a lógica de negócio (domínio) de dependências externas (como bibliotecas gráficas ou motores de OCR específicos), tornando-o modular, extensível e fácil de testar.

---

## 🛠️ Como o Sistema Funciona (Pipeline)

O sistema opera através de um pipeline contínuo de processamento de imagem dividido em 5 etapas principais:

```mermaid
graph TD
    A[1. Captura de Janela] --> B[2. Detecção de Layout - Template Matching]
    B -->|Match >= Limiar| C[3. Estabilização e Recorte Dinâmico - ROIs]
    C --> D[4. Pré-processamento e OCR]
    D --> E[5. Parsing de Dados e Salvamento]
    E --> F[6. Geração de Dataset Rotulado]
```

### 1. Captura Inteligente de Tela (`WindowCapture`)
* O capturador localiza o processo do jogo (seja o aplicativo nativo ou a aba do navegador executando o Xbox Cloud Gaming).
* **Tratamento de Cloaking (Windows UWP):** Aplicativos modernos do Windows (UWP) são suspensos/ocultados quando perdem o foco. O capturador detecta automaticamente a janela em foco ativa e, se ela corresponder ao jogo, inicia a captura instantaneamente, evitando capturas vazias ou pretas.

### 2. Detecção de Layout (`OpenCVRaceDetector`)
* Ao invés de usar filtros de cores rígidos (que falham sob compressão de vídeo e mudanças climáticas da pista), o sistema usa **Template Matching** em escala de cinza.
* Ele busca na tela a forma estrutural do cabeçalho da tabela de classificação (`Piloto | Carro | Classe | Tempo`).
* O template do cabeçalho é **redimensionado proporcionalmente** de acordo com a resolução ativa da janela de captura, tornando o detector 100% compatível com qualquer resolução ou redimensionamento de tela.

### 3. Estabilização e Recorte Dinâmico (`ROIs`)
* Quando a tela de classificação final é detectada, o sistema aguarda **2.0 segundos** para que as animações do jogo terminem e as informações de tempo/posições estejam totalmente carregadas.
* O template matching nos dá uma coordenada central rígida (a "âncora"). Com base nessa âncora, o sistema calcula as regiões de interesse (ROIs) usando deslocamentos geométricos proporcionais:
  * **ROI da Pista:** Bounding box localizado acima da âncora.
  * **ROI da Tabela:** Bounding box localizado abaixo da âncora, cobrindo as 12 posições.

### 4. Pré-processamento e OCR (`ImagePreprocessor` & `OCRService`)
* Antes de enviar para o OCR, as imagens cortadas passam por tratamento no OpenCV:
  * Conversão para escala de cinza.
  * Redimensionamento por interpolação cúbica de **2x** (upscaling), que suaviza as bordas das fontes e melhora drasticamente a legibilidade dos caracteres pequenos.
* As imagens tratadas são processadas pelo motor de OCR configurado para extrair as linhas de texto bruto.

### 5. Parsing e Extração (`TelemetryRepository`)
* O parser limpa ruídos do OCR e utiliza **busca difusa (fuzzy matching)** com algoritmo de distância de texto para localizar o nome do jogador alvo, mesmo com distorções de caracteres comuns (ex: ler `l` como `i`).
* Uma vez localizada a linha do jogador, expressões regulares (Regex) filtram e separam:
  * A **Classe** do veículo (Letras: D, C, B, A, S1, S2, X).
  * O **PI** (Performance Index: números entre 100 e 999+).
  * O **Tempo Final** ou melhor volta.
* Caso falte alguma informação crucial (como o tempo final do jogador), o registro é descartado temporariamente para evitar dados corrompidos no banco.

### 6. Autolabeling Dataset
* A cada corrida bem-sucedida, o sistema salva o screenshot completo do jogo e as ROIs isoladas de pista/tabela, vinculando-as a um arquivo `labels.json` com os dados textuais validados. Isso gera automaticamente um **dataset rotulado de alta qualidade**, pronto para ser utilizado no retreinamento e refinamento dos modelos de OCR.

---

## 📂 Organização da Arquitetura (Clean Architecture)

O projeto está estruturado em camadas para garantir o desacoplamento:

```
├── dataset/                     # Imagens e labels JSON do dataset auto-rotulado
├── docs/                        # Documentações e capturas de features do Forza
├── imagens/                     # Imagens de templates para o matching
│
├── main.py                      # Composition Root (Entrada do sistema vivo)
├── test_simulation.py           # Script de teste e validação offline
├── config.json                  # Arquivo de configurações e parâmetros de limiares
│
└── src/
    ├── domain/                  # LÓGICA DE NEGÓCIO PURA (Sem frameworks)
    │   ├── entities.py          # Entidade TelemetryRecord
    │   └── use_cases.py         # CaptureTelemetryUseCase (Orquestrador do Fluxo)
    │
    ├── interfaces/              # PORTS (Contratos Abstratos dos Serviços)
    │   ├── capture_service.py   # Contrato para captura gráfica
    │   ├── detector_service.py  # Contrato para detecção de tela
    │   ├── ocr_service.py       # Contrato para motores de OCR
    │   ├── telemetry_repo.py    # Contrato para banco de dados CSV
    │   └── dataset_repo.py      # Contrato para banco de dados do Dataset
    │
    └── infrastructure/          # ADAPTERS (Tecnologias e Bibliotecas Concretas)
        ├── capture/             # Capturador Windows/UWP (pygetwindow + PIL)
        ├── vision/              # Detector OpenCV (template matching)
        ├── ocr/                 # Provedores EasyOCR e Google Vision API
        ├── persistence/         # Repositórios CSV e JSON Dataset local
        └── preprocessing/       # Binarizador e scaler OpenCV
```

---

## ⚙️ Configuração e Instalação

### Pré-requisitos
Certifique-se de utilizar um ambiente Python (ou ambiente Anaconda) com as seguintes dependências instaladas:
* Python 3.9 ou superior
* OpenCV (`opencv-python`)
* EasyOCR
* PyGetWindow (para Windows)
* Pillow
* PyTorch (necessário para rodar o EasyOCR localmente)

### Instalação
Clone o repositório e instale as dependências:
```bash
pip install opencv-python easyocr pygetwindow pillow torch
```

---

## 🎮 Como Executar

### 1. Configuração Inicial (`config.json`)
Configure o nome do processo/janela do seu jogo e a rota do seu arquivo de dados.
```json
{
  "window_title": "Xbox",
  "detection_threshold": 0.55,
  "template_path": "imagens/Final Corrida/Captura de tela 2026-05-25 205555.png",
  "ocr_provider": "easyocr",
  "csv_path": "telemetria_forza.csv"
}
```

### 2. Executando o Monitoramento em Tempo Real
1. Inicie o jogo Forza Horizon 5 no Xbox Cloud Gaming.
2. Abra o terminal na pasta do projeto e execute o script:
   ```bash
   python main.py
   ```
3. Foque/clique na janela do jogo para deixá-la ativa. O sistema mudará o estado de diagnóstico para `Monitorando...` no console.
4. Ao final da corrida, a telemetria será automaticamente registrada no CSV e o dataset de imagens será gerado na pasta `dataset/`.

### 3. Executando a Simulação Offline (Lote)
Se você deseja testar melhorias no OCR ou alterar o detector sem precisar rodar o jogo:
1. Adicione capturas de tela das telas de classificação na pasta `imagens/Final Corrida/`.
2. Rode o script de simulação local:
   ```bash
   python test_simulation.py
   ```
3. O simulador processará instantaneamente (sem esperas) as imagens de teste e gerará os resultados no arquivo `telemetria_simulada.csv`.
