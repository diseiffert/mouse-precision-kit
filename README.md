# Alexa UI Kit

**Automação de mouse de alta precisão para Windows**, combinando **Windows UI Automation (pywinauto)**, uma **grade de coordenadas em dois passos**, **AutoHotkey v2** (portátil) e **PyAutoGUI**.

O kit foi pensado para agentes de IA e scripts que precisam clicar, arrastar e desenhar com precisão de pixel em qualquer programa do Windows, inclusive em aplicativos visuais que não expõem botões na árvore de acessibilidade (editores de vídeo, editores de imagem, apps gráficos, jogos).

## Download em 1 clique (Windows)

**[Baixar o instalador Windows (`alexa-ui-kit-windows-v1.0.0.zip`)](https://github.com/diseiffert/mouse-precision-kit/raw/main/releases/alexa-ui-kit-windows-v1.0.0.zip)**

Repositório: [https://github.com/diseiffert/mouse-precision-kit](https://github.com/diseiffert/mouse-precision-kit)

```bat
git clone https://github.com/diseiffert/mouse-precision-kit.git
```

## Como funciona

1. **UI Automation primeiro.** Quando o botão, menu ou campo existe na árvore de acessibilidade do Windows, o kit encontra o elemento pelo nome ou pelo *Automation ID* e clica no centro exato dele.
2. **Grade em dois passos para o que é visual.**
   - **Passo 1 – cálculo invisível:** converte uma referência de grade (por exemplo `G4`, `G4.55` ou `786,426`) em pixels exatos, sem desenhar nada.
   - **Passo 2 – grade visual:** gera um print da tela com a grade **A1–P9** (16 colunas × 9 linhas) e réguas de pixels. Com `--zoom G4`, recorta uma célula, amplia e desenha uma sub-grade **10×10** (`G4.00` … `G4.99`) para mira fina.
   - **Modo combinado (`grid-uia`):** desenha a grade e, por cima, caixas numeradas (`#1`, `#2`…) nos elementos reais da UI Automation, com um JSON ligando cada número ao elemento.
3. **Ação precisa.** Cliques, arrastos e trajetos são executados pelo AutoHotkey v2 (ou PyAutoGUI), com consciência de DPI por monitor (Per-Monitor V2), então as coordenadas batem mesmo com a escala do Windows em 125% ou 150%.

> A grade é desenhada **somente sobre a imagem capturada**, em memória. Nada é desenhado na tela real.

### Referências aceitas

| Formato | Exemplo | Significado |
| --- | --- | --- |
| Célula | `G4` | Centro da célula G4 da grade 16×9 |
| Sub-célula | `G4.55` ou `G4:5,5` | Centro da sub-célula (coluna 5, linha 5) dentro de G4 |
| Pixels diretos | `786,426` | Coordenada exata em pixels |

## Benchmarks reais (medidos em 23/12/2026)

Windows 11, tela Full HD 1920×1080, escala 125%, média de 3 repetições, janela de teste.

### Comandos originais: antes × depois da grade

| Comando | Antes (ms) | Depois (ms) | Erro |
| --- | ---: | ---: | :---: |
| `screenshot` | 378,4 | 384,1 | – |
| `tree` (árvore UIA) | 513,5 | 499,6 | – |
| `windows` | 489,2 | 503,8 | – |
| `click` | 527,2 | **498,9** | **0 px** |
| `drag` | 2.540,4 | **2.540,8** | **0 px** |
| `self-test` | 1.442,9 | 1.472,3 | – |

### Comandos da grade

| Comando | Tempo médio (ms) | Precisão |
| --- | ---: | :---: |
| Cálculo invisível (1.000 conversões em memória) | **4,70** (menos de 5 ms; ~4,7 µs por conversão) | Exata |
| `grid-shot` (tela inteira A1–P9 + réguas + JSON) | **399,1** | – |
| `grid-shot --zoom G5` (recorte ampliado, sub-grade 10×10) | **308,4** | – |
| `grid-uia` (grade + elementos UIA numerados + JSON) | **699,2** | – |
| `grid-click` (sub-célula `G5.01`) | 522,4 | **0 px** |
| `grid-click --uia-id 5` (botão real via UIA) | 813,9 | 0,5 px (arredondamento do centro) |
| `grid-drag` (`E4.85` → `K7.22`) | 2.486,8 | **0 px** no início e no fim |
| `grid-path` / `grid-path --drag` (4 pontos) | 9.389,3 / 9.530,0 | **0 px** nos 4 pontos |

**Resumo:** a camada de grade não deixou os comandos antigos mais lentos (variações dentro do ruído de medição) e todos os comandos novos acertaram o alvo com 0 px de erro.

## Instalação em 1 clique (Windows)

1. Baixe o pacote **`alexa-ui-kit-windows-v1.0.0.zip`** em [https://github.com/diseiffert/mouse-precision-kit/raw/main/releases/alexa-ui-kit-windows-v1.0.0.zip](https://github.com/diseiffert/mouse-precision-kit/raw/main/releases/alexa-ui-kit-windows-v1.0.0.zip) (ou clone `git clone https://github.com/diseiffert/mouse-precision-kit.git`) e extraia em uma pasta (por exemplo, `C:\AlexaUIKit`).
2. Dê **dois cliques em `instalar.bat`**.

O instalador faz tudo sozinho:

- verifica se o **Python 3.10+** está instalado e, se faltar, instala automaticamente pelo **winget**;
- cria o ambiente virtual `.venv` e instala as dependências do `requirements.txt`;
- baixa o **AutoHotkey v2 portátil oficial** (não precisa instalar nada no sistema) e confere a integridade (SHA256 e assinatura digital);
- confere o atalho `ui-kit.bat`;
- roda o `self-test` no final e mostra **“TUDO CERTO!”** se estiver tudo funcionando.

É preciso estar conectado à internet durante a instalação.

### Instalação manual (opcional)

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Depois extraia o pacote portátil do AutoHotkey v2 (https://www.autohotkey.com/download/ahk-v2.zip) dentro da pasta `ahk\`, de modo que exista `ahk\AutoHotkey64.exe`.

## Uso

Todos os comandos imprimem o resultado em **JSON**. Use o atalho `ui-kit` (ou `.venv\Scripts\python.exe ui_kit.py`).

```bat
ui-kit self-test
```

### Ver a grade

```bat
rem Print da tela com a grade A1-P9, réguas e mapa das células em JSON
ui-kit grid-shot --json

rem Zoom em uma célula, com sub-grade 10x10 para mira fina
ui-kit grid-shot --zoom G5

rem Grade + elementos da UI Automation numerados (#1, #2...) da janela ativa
ui-kit grid-uia

rem O mesmo, para uma janela específica
ui-kit grid-uia --title "Bloco de Notas"

rem Só converter referências em pixels (cálculo invisível)
ui-kit grid-resolve G4 G4.55 786,426
```

### Clicar

```bat
rem Clica no centro da sub-célula G5.55
ui-kit grid-click G5.55

rem Clica em uma coordenada direta em pixels
ui-kit grid-click 786,426

rem Clica no elemento #5 listado pelo grid-uia
ui-kit grid-click --uia-id 5

rem Clica em um botão pelo nome, via UI Automation
ui-kit uia-click --title "Calculadora" --name "Sete"

rem Clique clássico por coordenada
ui-kit click --x 786 --y 426
```

### Arrastar e desenhar trajetos

```bat
rem Arrasta de uma referência até outra
ui-kit grid-drag E4.85 K7.22

rem Arrasto mais lento e controlado (segundos)
ui-kit grid-drag E4.85 K7.22 --duration 0.6

rem Trajeto por vários pontos, com o botão pressionado (desenhar)
ui-kit grid-path E4.85 G3.55 K4.85 E4.85 --drag --duration 0.35

rem Trajeto só movendo o cursor
ui-kit grid-path A1 P9
```

### Verificar o resultado

```bat
rem Salva prints "antes" e "depois" e calcula a diferença
ui-kit grid-click G5.55 --verify-dir verify
```

### Todos os comandos

| Grupo | Comandos |
| --- | --- |
| UI Automation | `windows`, `tree`, `find`, `uia-click` |
| Mouse e tela | `screenshot`, `cursor`, `click`, `drag` |
| Grade | `grid-resolve`, `grid-shot`, `grid-uia`, `grid-click`, `grid-drag`, `grid-path` |
| AutoHotkey | `ahk` (executa um script .ahk) |
| Diagnóstico | `self-test` |

Use `ui-kit <comando> --help` para ver todas as opções (`--cols`, `--rows`, `--bounds`, `--button`, `--double`, `--engine` etc.).

## Dicas

- No **Paint**, não use `Ctrl+A` para limpar a tela: isso troca a ferramenta para *Seleção* e os arrastos viram caixas de seleção. Selecione o **Lápis** (por exemplo com `uia-click`) antes de desenhar e limpe com `Ctrl+Z`.
- Os prints gerados ficam em `screenshots\` dentro da pasta do kit.

## Estrutura

```
mouse-precision-kit/
├── ui_kit.py          # comandos principais + integração da grade
├── grid.py            # camada da grade de coordenadas
├── requirements.txt   # dependências Python
├── instalar.bat       # instalador de 1 clique (chama instalar.ps1)
├── instalar.ps1       # lógica da instalação
├── ui-kit.bat         # atalho para rodar comandos
├── README.md
├── LICENSE
└── releases/
    └── alexa-ui-kit-windows-v1.0.0.zip
```

## Privacidade e segurança

O kit roda localmente e não envia nada para a internet (apenas o instalador baixa o Python e o AutoHotkey). Capturas de tela podem conter informações pessoais: revise-as antes de compartilhar.

## Licença

[MIT](LICENSE) © 2026 Diego Seiffert.
